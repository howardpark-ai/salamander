### The feeds and the item-closed notice read every board of the boards file: `web/tests/test_boards_feed.py` (new, 15 cases) and `tests/motion.sh` (5 cases added) (Dec 4th 2026)

The loss it guards: the board feed, the Your move list and the item-closed notice read one board (this machine's own), so an item of a second board in the boards file was missing from the strip, and a notice for it asked the wrong board. Now each board is read with its own token and address and fails alone; an item names its board; a board that cannot be read is said, never dropped.

New (`test_boards_feed.py`, stand-in boards on loopback sockets, a boards file, invented names and tokens, every server shut down at the end):
  - both feeds list the items of both boards, each with its `board` and an id that names it (a bare `4` of each board is `main#4` and `pier#4`), and the listed board's items are linked under its own web address;
  - a silent board (nothing listens), a board that sends 401, one that sends 403, a missing token file (nothing asked of that board), the home board down while the listed one answers, and both down: each is `reached: false` with its class (no answer, refused sign-in, no token file), the other board's items stand, and a round of failures is an answer, not an error;
  - a board that stops answering keeps its last items under its status; with one board the answer has no `board`, no `boards` and no prefix;
  - the Your move list: every board's items, a silent or refusing board named while the other is listed, and no board answering giving None (the feed's statuses then carry the words);
  - `not_reached` lists a board once from both feeds, and the chat answer carries `notReached`; no token or address is in an answer, a state file or a log.

Changed (`tests/motion.sh`): with a boards file, an item is read on its own board (the client's environment carries that board's address and token; the stub logs only a word and the id), the notice names it `main#7` or `pier#3`, a board that does not answer is one log line with its class while the other board's item is still told, a missing token file is not asked, an item of an unlisted board sends nothing and says so, and no log line or notice holds the token or the address.

Not covered, and why: the strip's "not reached" line is drawn by `app.js` (`paintChatStrip`) and has no test here, a browser check goes to CI; the old tests of the item-record read with no boards file are unchanged and still pass. The token file's mode is not checked: no reader of the boards file did before this change either.
