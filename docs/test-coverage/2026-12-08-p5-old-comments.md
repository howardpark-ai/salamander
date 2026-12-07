### Stage P5 of the old-page removal: comments and docs say what is true now (Tue Dec 8th 2026)

After P4 the `/old` page, `{{pre}}`, the `v3link` row, `v3.entry.open` and the old branch of `static/address.js` are gone, and `/old` and `/v3` are a 302 to the same path without the prefix. P5 corrects the text that still described the old page or `/v3` as a separate address. Text only: no code line, no test and no behavior changed.

**What text changed**

1. Header comments of `static/v3*.js` and `static/v3*.css`: "The /v3 page's X ... at /v3 only ... the old page never loads it" now says the server puts the file in the page, and that every rule sits under `html[data-ui="v3"]`.
2. `static/address.js`, `static/shared.js`, `static/chatboot.js`, `static/app.js`: comments that contrasted "on /v3" with "on the old page" now say what the page does; the `v3` false branch of `chatViewShown` is described as one no page takes (the node tests do). The `/chat` comment in `app.js` no longer says the server redirects it to `/s/<name>`; it serves the page.
3. `static/index.html`, `static/v3-list.js`, `static/v3-rail.js`, `static/v3-menu.js`, `static/v3-advanced.js`, `static/sessions.js`, `static/dialogcard.js`, `static/chatanswer.js`, `static/chatlayer.js`, `static/search.js`: "on /v3" and "the old page's ..." comments reworded.
4. `app.py`, `routes_pages.py`, `routes_transcript.py`, `owner.py`: docstrings and comments name the `/v3` and `/old` routes as addresses of before.
5. `web/readme/030-sidebar.md`, `040-the-header.md`, `046-the-owner.md`, `060-addresses.md`, `180-the-chat-session.md`, `310-api.md`: "the /v3 shell", "the old page" and `/v3/chat` wording removed.
6. `web/readme/230-the-shell-drawer.md`: the button paragraph described the header cluster and its fold into the menu; it now says the button is in the bar beside Reload.
7. `docs/web-endpoints.md`: the `/old/` row (a served old page) is replaced by one row for the four redirecting addresses.

**Left alone:** the `/old` and `/v3` redirect routes and their tests, `test_v3_shell.py`, historical coverage notes, and the generated `web/README.md`. Comments about the sidebar's own list code in `app.js` ("the old sidebar's toggles") stay: that code still exists.

**Behavior:** none. The diff touches comments, docstrings and Markdown only.
