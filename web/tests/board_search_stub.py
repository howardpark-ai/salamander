"""The board's GET /search.json as a fetch stub in the page (test_search_board_ui.py). MODE, replaced by the test: "ok", "401",
"404", "bad" (not the shape), "hang" (no answer until the page gives up), "wide" or "short" (the board did not search) or
"building" (a board still indexing)."""

import json

XSS = '<img src=x onerror="window.__pwned=1"> zebra <script>window.__pwned=2</script>'


def _row(kind: str, board: str, ident: str, title: str, href: str, updated: int, state: str = "") -> dict:
    return {"kind": kind, "board": board, "id": ident, "title": title, "line": f"a zebra line of {board} {ident}", "href": href,
            "state": state, "updated": updated}


def results() -> list[dict]:
    """Newest last on the wire for two of them, so the page's own order is what is read. The fourth and fifth newest carry a full
    https URL; from the sixth on, no href is one the page may follow."""
    return [
        _row("history", "beta", "2", "Send zebra reminders", "board-stub/items/2", 1_700_000_500, "closed"),
        _row("item", "alpha", "1", XSS, "/board-stub/items/1", 1_700_000_900, "open"),
        _row("project", "alpha", "3", "Zebra billing", "/board-stub/projects/3", 1_700_000_400),
        _row("session", "beta", "4", "A session", "https://elsewhere.example.test/x", 1_700_000_300),
        _row("item", "beta", "8", "Full address", "https://elsewhere.example.test/y", 1_700_000_250),
        _row("item", "beta", "5", "Script address", "javascript:window.__pwned=3", 1_700_000_200),
        _row("item", "beta", "9", "Plain http", "http://elsewhere.example.test/x", 1_700_000_180),
        _row("item", "beta", "10", "Data address", "data:text/html,x", 1_700_000_160),
        _row("item", "beta", "11", "No slashes", "https:elsewhere.example.test/x", 1_700_000_140),
        _row("item", "beta", "6", "Other host", "//elsewhere.example.test/x", 1_700_000_100),
        _row("item", "beta", "7", "Hidden slashes", "\t/\\elsewhere.example.test/x", 1_700_000_000),
    ]


BODY = json.dumps({"query": "zebra", "total": len(results()), "results": results(), "missing": ["gamma"]})
ANSWERS = {p: json.dumps({"query": "zebra", "total": 0, "results": [], "problem": p}) for p in ("wide", "short")}
ANSWERS["building"] = json.dumps({"query": "zebra", "total": 0, "results": [], "problem": "", "missing": [], "building": ["delta"]})

BOARD_STUB = """(() => {
  const mode = MODE, body = %s, answers = %s;
  window.__boardCalls = [];
  const real = window.fetch.bind(window);
  window.fetch = (url, opts) => {
    const u = String(url);
    if (!u.includes("/search.json")) return real(url, opts);
    window.__boardCalls.push(u);
    if (mode === "hang") return new Promise((res, rej) => opts.signal.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError"))));
    if (mode === "bad") return Promise.resolve(new Response("<html>sign in</html>", { status: 200 }));
    if (mode !== "ok" && !answers[mode]) return Promise.resolve(new Response("{}", { status: Number(mode) }));
    return Promise.resolve(new Response(answers[mode] || body, { headers: { "Content-Type": "application/json" } }));
  };
})();""" % (json.dumps(BODY), json.dumps(ANSWERS))
