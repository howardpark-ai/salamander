/**
 * marked-cjk-friendly 0.1.4 - CJK-friendly emphasis for marked
 * https://github.com/tats-u/markdown-cjk-friendly
 *
 * The package's dist/index.js (`npm pack marked-cjk-friendly@0.1.4`), unchanged but for two things, so that the page can
 * load it as a classic script: the closing `export` became `window.markedCjkFriendly = ...`, and the whole is in a function.
 * The page takes only its emStrong tokenizer (app.js). The package names marked >= 15; with the vendored 12.0.2 that
 * tokenizer is held by tests/test_cjk_emphasis_ui.py.
 *
 * Copyright (c) 2024 Tatsunori Uchino, and authors and contributors of original packages
 *
 * Permission is hereby granted, free of charge, to any person
 * obtaining a copy of this software and associated documentation
 * files (the "Software"), to deal in the Software without
 * restriction, including without limitation the rights to use,
 * copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the
 * Software is furnished to do so, subject to the following
 * conditions:
 *
 * The above copyright notice and this permission notice shall be
 * included in all copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
 * EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
 * OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
 * NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
 * HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
 * WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
 * FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
 * OTHER DEALINGS IN THE SOFTWARE.
 */
(() => {
// src/index.ts
const CJK = "\\u1100-\\u11ff\\u20a9\\u2329-\\u232a\\u2630-\\u2637\\u268a-\\u268f\\u2e80-\\u2e99\\u2e9b-\\u2ef3\\u2f00-\\u2fd5\\u2ff0-\\u303e\\u3041-\\u3096\\u3099-\\u30ff\\u3105-\\u312f\\u3131-\\u318e\\u3190-\\u31e5\\u31ef-\\u321e\\u3220-\\u3247\\u3250-\\ua48c\\ua490-\\ua4c6\\ua960-\\ua97c\\uac00-\\ud7a3\\ud7b0-\\ud7c6\\ud7cb-\\ud7fb\\uf900-\\ufaff\\ufe10-\\ufe19\\ufe30-\\ufe52\\ufe54-\\ufe66\\ufe68-\\ufe6b\\uff01-\\uffbe\\uffc2-\\uffc7\\uffca-\\uffcf\\uffd2-\\uffd7\\uffda-\\uffdc\\uffe0-\\uffe6\\uffe8-\\uffee\\u{16fe0}-\\u{16fe4}\\u{16ff0}-\\u{16ff6}\\u{17000}-\\u{18cda}\\u{18cff}-\\u{18d20}\\u{18d80}-\\u{18df2}\\u{18e00}-\\u{19191}\\u{191a0}-\\u{191d2}\\u{1aff0}-\\u{1aff3}\\u{1aff5}-\\u{1affb}\\u{1affd}-\\u{1affe}\\u{1b000}-\\u{1b128}\\u{1b132}\\u{1b150}-\\u{1b152}\\u{1b155}\\u{1b164}-\\u{1b168}\\u{1b170}-\\u{1b2fb}\\u{1d300}-\\u{1d356}\\u{1d360}-\\u{1d376}\\u{1f1ae}\\u{1f200}\\u{1f202}\\u{1f210}-\\u{1f219}\\u{1f21b}-\\u{1f22e}\\u{1f230}-\\u{1f231}\\u{1f237}\\u{1f23b}\\u{1f240}-\\u{1f248}\\u{1f260}-\\u{1f265}\\u{1f7da}\\u{20000}-\\u{3fffd}";
const cjkTest = new RegExp(`[${CJK}]`, "u");
const hasCjkFlank = new RegExp(`[${CJK}\\uFE00-\\uFE0E\\u{E0100}-\\u{E01EF}][*_]|\\*[${CJK}]`, "u");
const punctuationCjk = new RegExp(`^((?![*_])[\\s\\p{P}\\p{S}${CJK}])`, "u");
function cannotCloseAfterVariationSelector(source, start, end) {
	const selector = source.charCodeAt(start - 1);
	if (!(selector >= 65024 && selector <= 65038)) return false;
	const before = source.slice(Math.max(0, start - 3), start - 1).match(/.$/su)?.[0] ?? "";
	if (!/[\p{P}\p{S}]/u.test(before) || cjkTest.test(before) || selector === 65025 && /[‘’“”]/u.test(before)) return false;
	const afterCode = source.codePointAt(end);
	if (afterCode === void 0) return false;
	const after = String.fromCodePoint(afterCode);
	return !/[\s\p{P}\p{S}]/u.test(after) && !cjkTest.test(after);
}
var AsteriskFlanks = class extends RegExp {
	exec(source) {
		const match = super.exec(source);
		if (!match) return null;
		const oneSided = match[2] || match[3];
		if (oneSided) {
			const end = match.index + match[0].length;
			if (!/^\s/u.test(match[0]) && end < source.length && !/\s/u.test(source[end]) && (isCjkAdjacentToDelimiter(match, source) || isPrevCharCjk(source[match.index], source, end - oneSided.length))) {
				match[6] = oneSided;
				match[2] = match[3] = "";
			}
		} else if (match[6]) {
			const end = match.index + match[0].length;
			if (cannotCloseAfterVariationSelector(source, end - match[6].length, end)) {
				match[3] = match[6];
				match[6] = "";
			}
		}
		return match;
	}
};
function buildRDelimDel(punct, punctSpace, notPunctSpace) {
	return new RegExp(`^[^~]+(?=[^~])|(?!~)${punct}(~~?)(?=[\\s]|$)|${notPunctSpace}(~~?)(?!~)(?=${punctSpace}|$)|(?!~)${punctSpace}(~~?)(?=${notPunctSpace})|[\\s](~~?)(?!~)(?=${punct})|(?!~)${punct}(~~?)(?!~)(?=${punct})|${notPunctSpace}(~~?)(?=${notPunctSpace})`, "gu");
}
const delRDelimCjk = buildRDelimDel(`(?![*_])[\\p{P}\\p{S}${CJK}]`, `(?![*_])[\\s\\p{P}\\p{S}${CJK}]`, `(?:[^\\s\\p{P}\\p{S}${CJK}]|[*_])`);
/**
* Checks whether the character immediately before `src` should be treated as CJK.
*
* Marked passes `prevChar` as a single UTF-16 code unit, so supplementary-plane
* characters may arrive as a lone surrogate and variation sequences may point at
* the variation selector instead of the base character. Recover from `maskedSrc`
* when needed so CJK-aware flanking checks see the actual preceding code point.
*/
function isPrevCharCjk(prevChar, maskedSrc, prevIdx) {
	let prevIsCjk = cjkTest.test(prevChar);
	if (!prevIsCjk && prevChar) {
		if (prevIdx >= 1) {
			let idx = prevIdx - 1;
			let code = maskedSrc.charCodeAt(idx);
			if (code >= 65024 && code <= 65038 && idx >= 1) {
				idx--;
				code = maskedSrc.charCodeAt(idx);
			}
			if ((code & 64512) === 56320 && idx >= 1) {
				const cp = maskedSrc.codePointAt(idx - 1);
				if (cp !== void 0 && cp > 65535) {
					if (cp >= 917760 && cp <= 917999) prevIsCjk = true;
					else prevIsCjk = cjkTest.test(String.fromCodePoint(cp));
				}
			} else prevIsCjk = cjkTest.test(String.fromCharCode(code));
		}
	}
	return prevIsCjk;
}
/**
* Checks whether a matched right delimiter is immediately adjacent to CJK text.
*/
function isCjkAdjacentToDelimiter(rightMatch, clippedMaskedSrc) {
	const charBefore = String.fromCodePoint(rightMatch[0].codePointAt(0));
	const afterPos = rightMatch.index + rightMatch[0].length;
	const charAfter = afterPos < clippedMaskedSrc.length ? String.fromCodePoint(clippedMaskedSrc.codePointAt(afterPos)) : "";
	return cjkTest.test(charBefore) || cjkTest.test(charAfter);
}
function codePointCount(str) {
	let result = str.length;
	const end = result - 1;
	for (let i = 0; i < end;) {
		const bmpOrHigh = str.charCodeAt(i++);
		if (bmpOrHigh < 55296 || 56320 <= bmpOrHigh) continue;
		const low = str.charCodeAt(i);
		if (low < 56320 || 57344 <= low) continue;
		i++;
		result--;
	}
	return result;
}
/**
* Creates a marked extension that makes emphasis markers CJK-friendly.
*
* This extension modifies how `*` and `_` emphasis delimiters are detected
* so that they work correctly adjacent to CJK (Chinese, Japanese, Korean) characters.
*
* Marked retains control of emphasis pairing, including its version-specific
* treatment of partially consumed runs and the rule of three.
*/
function markedCjkFriendly() {
	const flankChecks = /* @__PURE__ */ new WeakMap();
	const scanners = /* @__PURE__ */ new WeakMap();
	const originalRules = /* @__PURE__ */ new WeakMap();
	return { tokenizer: {
		emStrong(src, maskedSrc, prevChar = "") {
			if (src[0] !== "*" && src[0] !== "_") return false;
			const rules = this.rules;
			const base = originalRules.get(rules) ?? rules;
			if (rules === base) {
				let check = flankChecks.get(this.lexer);
				if (check?.source !== maskedSrc) {
					check = {
						source: maskedSrc,
						needed: hasCjkFlank.test(maskedSrc)
					};
					flankChecks.set(this.lexer, check);
				}
				if (!check.needed) return false;
			}
			const inline = base.inline;
			const match = inline.emStrongLDelim.exec(src);
			if (!match || match.length >= 5 && !match[1] && !match[2] && !match[3] && !match[4]) return false;
			let punctuation = inline.punctuation;
			let emStrongLDelim = inline.emStrongLDelim;
			if (src[0] === "*") {
				const offset = maskedSrc.length - src.length;
				let start = offset;
				while (start > 0 && maskedSrc[start - 1] === "*") start--;
				if (isPrevCharCjk(maskedSrc.slice(Math.max(0, start - 2), start).match(/.$/su)?.[0] ?? "", maskedSrc, start) || cjkTest.test(match[0])) {
					emStrongLDelim = match.length >= 5 ? /^\*+()([^\s*])/u : /^\*+[^\s*]/u;
					punctuation = /^\s$/u;
				} else if (cannotCloseAfterVariationSelector(maskedSrc, start, offset + codePointCount(match[0]) - 1)) punctuation = /^[\uFE00-\uFE0E]$/u;
			} else {
				const end = maskedSrc.length - src.length - 1;
				if (/[\uFE00-\uFE0E]/u.test(prevChar) && /[\p{P}\p{S}]$/u.test(maskedSrc.slice(Math.max(0, end - 2), end))) punctuation = /^[\uFE00-\uFE0E]$/u;
				else if (rules === base) return false;
			}
			let scanner = scanners.get(inline.emStrongRDelimAst);
			if (!scanner) {
				scanner = new AsteriskFlanks(inline.emStrongRDelimAst);
				scanners.set(inline.emStrongRDelimAst, scanner);
			}
			const adjusted = {
				...base,
				inline: {
					...inline,
					emStrongLDelim,
					punctuation,
					emStrongRDelimAst: scanner
				}
			};
			const native = Object.getPrototypeOf(this);
			originalRules.set(adjusted, base);
			this.rules = adjusted;
			try {
				return native.emStrong.call(this, src, maskedSrc, prevChar);
			} finally {
				this.rules = rules;
			}
		},
		del(src, maskedSrc, prevChar = "") {
			const rules = originalRules.get(this.rules) ?? this.rules;
			if (src[0] !== "~") return false;
			const match = rules.inline.delLDelim?.exec(src);
			if (!match) return false;
			const nextChar = match[1] || "";
			let touchesCjk = isPrevCharCjk(prevChar, maskedSrc, maskedSrc.length - src.length) || cjkTest.test(match[0]);
			if (!nextChar || !prevChar || rules.inline.punctuation.exec(prevChar) || punctuationCjk.test(prevChar) || touchesCjk) {
				const lLength = codePointCount(match[0]) - 1;
				let rDelim;
				let rLength;
				let delimTotal = lLength;
				delRDelimCjk.lastIndex = 0;
				const clippedMaskedSrc = maskedSrc.slice(-1 * src.length + lLength);
				let rMatch;
				while ((rMatch = delRDelimCjk.exec(clippedMaskedSrc)) != null) {
					rDelim = rMatch[1] || rMatch[2] || rMatch[3] || rMatch[4] || rMatch[5] || rMatch[6];
					if (!rDelim) continue;
					rLength = codePointCount(rDelim);
					if (rLength !== lLength) continue;
					const isCjkAdjacent = isCjkAdjacentToDelimiter(rMatch, clippedMaskedSrc);
					touchesCjk ||= isCjkAdjacent;
					if (rMatch[4] || rMatch[3] && !isCjkAdjacent) {
						delimTotal += rLength;
						continue;
					}
					delimTotal -= rLength;
					if (delimTotal > 0) continue;
					if (!touchesCjk) return false;
					rLength = Math.min(rLength, rLength + delimTotal);
					const lastCharLength = rMatch[0].codePointAt(0) > 65535 ? 2 : 1;
					const raw = src.slice(0, lLength + rMatch.index + lastCharLength + rLength);
					const text = raw.slice(lLength, -lLength);
					return {
						type: "del",
						raw,
						text,
						tokens: this.lexer.inlineTokens(text)
					};
				}
			}
			return touchesCjk ? void 0 : false;
		}
	} };
}
window.markedCjkFriendly = markedCjkFriendly;
})();
