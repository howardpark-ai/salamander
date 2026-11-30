### Page addresses without "#": `web/tests/test_addresses.py`, `test_addresses_ui.py` (browser), new (Fri Nov 27th 2026)

Each view of the page has a path of its own (`web/README.md`, *Addresses*), and an address of before (`/#s=<name>`) is rewritten to it in the browser. A wrong answer is a reload or a shared link that opens a 404 or another view, a view served with fewer checks than `/`, a page whose scripts and API calls resolve under the view's folder or outside a proxy's path prefix, a saved link that stops working, or a Back that skips or repeats a view.

Kept (`test_addresses.py`, no browser; the address script runs in node): every view's path answers as `/` does (the same page and headers apart from `<base>`, the same methods, the same `?arg=` redirect with its query whole, the same record of the visit); the base leads back to the root under a path prefix; paths that are no view are a 404, `/s/` included; `/chat` and `/sessions` redirect relatively to a view's path; the help link and every other page link in the served page are paths the server answers; each view form and its path turn into each other at the host's root and under a prefix, and a link of before is rewritten at the load with the history state kept.

Kept (`test_addresses_ui.py`, a headless Chromium, else skipped; GitHub CI runs it): a reload on `/s/<name>` at both widths shows the session with nothing asked for under the view's folder; links of before for a session, the Overview, a tab, the New session page, a lane and a search open the view at its path in place; Back and Forward walk the paths before and after a reload; under a path prefix nothing is asked for outside it.

Changed with it: the web tests that read the old addresses (they read the view through `SalaAddress.here()`, and links and `/chat`'s `Location` are the paths), and `test_signin.py` (the proxy sends the browser back to the page asked for; the script no longer notes and restores the part after `#`).

Not covered, and why: a real proxy's sign-in return to a path with a query; a session named `.` or `..`, whose path a browser collapses.
