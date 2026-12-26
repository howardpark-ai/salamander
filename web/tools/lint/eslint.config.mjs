// ESLint for the page scripts as they are (check.py runs it). The scripts are classic scripts that share one global scope, so the
// names one file may take from another are read from the files themselves: every top-level declaration and every `window.X = …`.
// A misspelt name is then still undefined, and a new shared name needs no line here. Each file gets the other files' names, not
// its own declarations, so that no-implicit-globals still sees what the file itself adds to the global scope.
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import js from "@eslint/js";
import * as espree from "espree";
import globals from "globals";

const STATIC = new URL("../../src/sala_web/static/", import.meta.url);
const PINNED = "colortool.js"; // a copy of another repository's file: its names are shared, its faults are not ours to fix

function walk(node, visit) {
  if (!node || typeof node.type !== "string") return;
  visit(node);
  for (const value of Object.values(node)) {
    if (Array.isArray(value)) value.forEach((child) => walk(child, visit));
    else if (value && typeof value === "object") walk(value, visit);
  }
}

// { file: the names it declares at its top level }, and every `window.X = …` of any file
function readScripts() {
  const declared = {};
  const published = [];
  for (const file of readdirSync(STATIC)) {
    if (!file.endsWith(".js")) continue;
    let tree;
    try {
      tree = espree.parse(readFileSync(fileURLToPath(new URL(file, STATIC)), "utf8"), { ecmaVersion: "latest" });
    } catch {
      declared[file] = []; // ESLint reports the parse error on the file itself
      continue;
    }
    declared[file] = tree.body.flatMap((statement) => {
      if (statement.type === "FunctionDeclaration" || statement.type === "ClassDeclaration") return [statement.id.name];
      if (statement.type !== "VariableDeclaration") return [];
      return statement.declarations.filter(({ id }) => id.type === "Identifier").map(({ id }) => id.name);
    });
    walk(tree, (node) => {
      const left = node.type === "AssignmentExpression" ? node.left : null;
      if (left?.type === "MemberExpression" && !left.computed && ["window", "self"].includes(left.object.name)) {
        published.push(left.property.name);
      }
    });
  }
  return { declared, published };
}

const { declared, published } = readScripts();

function namesFor(file) {
  const others = Object.entries(declared).filter(([other]) => other !== file).flatMap(([, names]) => names);
  return Object.fromEntries([...others, ...published].map((name) => [name, "writable"]));
}

const VENDORED = Object.fromEntries(["cm6Composer", "DOMPurify", "marked", "markedCjkFriendly"].map((name) => [name, "readonly"]));
// set by an inline script in index.html, which is not read here (globals.d.ts lists them for the type check)
const FROM_PAGE = { SalaEarly: "readonly", SalaFont: "readonly" };

export default [
  { ignores: [`src/sala_web/static/${PINNED}`, "src/sala_web/static/vendor/**"] },
  {
    ...js.configs.recommended,
    files: ["src/sala_web/static/*.js"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "script",
      globals: { ...globals.browser, ...VENDORED, ...FROM_PAGE },
    },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    rules: {
      ...js.configs.recommended.rules,
      "no-implicit-globals": "error",
      "no-redeclare": ["error", { builtinGlobals: false }],
      "no-unused-vars": ["error", { vars: "local" }],
    },
  },
  ...Object.keys(declared).map((file) => ({
    files: [`src/sala_web/static/${file}`],
    languageOptions: { globals: namesFor(file) },
  })),
  {
    files: ["src/sala_web/static/sw.js"],
    languageOptions: { globals: globals.serviceworker },
  },
];
