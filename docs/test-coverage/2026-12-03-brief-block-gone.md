### The item view has no brief block, and its heading word is gone from both tables: `web/tests/test_v3_item_ui.py` +1 test (4 cases, browser), +2 assert statements in a kept test; `web/tests/test_v3_item.py` +2 assert statements, 0 new tests (Thu Dec 3rd 2026)

The change: `v3-item.js` no longer draws the board item's `brief` as a block (its section, its heading and its shaping are gone), and `v3.item.brief` is gone from `i18n-en.js` and `i18n-ko.js`. The Description, the Canvas cards, the Ask (with its links and the answer frame), the Step and the open-on-board link are as before. The item route still returns the `brief` field unchanged (`itempanel.py` and its tests are not touched).

Rewritten (each assertion that held the brief block now holds that it is gone, none removed without a replacement):
  - `test_the_sheet_shows_every_field_present_and_hides_the_empty_ones_headings_and_all` (`test_v3_item_ui.py`): the item with a brief shows the sections description, canvas, ask, step and the headings Description, Canvas, Ask, Step (no `brief` section, no Brief heading), and its sheet text holds no brief text and no `brief` word (+1 assert). The second item (a brief and a step) now shows the step only, with its heading, and none of its brief text (+1 assert, 1 changed).
  - `test_a_failed_read_over_a_copy_shows_the_copy_and_the_line`, `test_one_read_opens_the_sheet_a_second_open_within_15_s_asks_for_nothing_and_an_open_sheet_makes_no_request` and `wait_content` (`test_v3_item_ui.py`): they waited for the first words of the brief; they now wait for the ask's words, so each still shows the copy at once or the content within its time (0 asserts added or removed).
  - `test_links_a_canvas_on_this_site_is_the_link_card_another_is_a_plain_link_and_all_have_rel` (`test_v3_item_ui.py`): the one text link it checked came from the brief; the item's description now holds that link, so the check on a link in a board text, its new tab and `rel` is unchanged (0 asserts added or removed).
  - `test_the_parts_of_an_item_with_words_are_told_from_the_empty_ones` and `test_every_word_the_script_names_is_in_both_tables_and_the_korean_is_escaped` (`test_v3_item.py`, the first needs node): `shape()` no longer has a `brief` key (+1 assert that the key is absent, 2 changed), and no `v3.item.brief` is in either table or named by the script (+1 assert, 1 changed).

New:
  - `test_an_item_with_a_brief_shows_no_brief_block_and_no_brief_word_at_both_sizes_in_both_themes` (`test_v3_item_ui.py`, a headless Chromium, CI only; 4 cases: 390 x 844 and 1280 x 800, light and dark; 4 assert statements): the item with a brief is opened; no `[data-sec="brief"]` is in the sheet, neither its text nor its markup holds the word `brief` in any case, none of the brief's text is shown, and the rest of the item (the ask and the description) is.

Counts: `test_v3_item.py` 2 assert statements added, 0 removed; `test_v3_item_ui.py` 6 added, 0 removed (4 in the new test, 2 in the kept test), 4 new cases.

Not covered, and why: the canvas embed (it waits on the board's own route); what the item route returns for `brief` (still held by `test_v3_item_read.py`).
