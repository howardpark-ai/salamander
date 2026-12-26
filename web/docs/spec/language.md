## The language

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_i18n.py`, `test_i18n_browser.py`

The page is in English by default and has a Korean version, chosen with the **EN / KO** control in the **Language** row at the foot of the sidebar
(`v3-menu.js` moves `.side-lang` there): a small two-part switch, EN then KO, each part with a 44 px high touch target, the one in use filled,
each with a tooltip naming its language in the page's own (`side.lang.en`, `side.lang.ko`). Only the page's own words are translated: the buttons, labels, hints, headings,
tooltips, the status and error lines the page itself words, relative ages ("5 min ago") and the dates in tooltips. Never
translated: the chat (messages, tool names and output, the thinking and terminal text), session, project and machine names, paths and
commands, and any text the server sends through (a queue note, an error reason from sala or stackshot, the Usage digest's
sentences, the plan and lane names); those show as sent. The Jobs page's times, schedules and job descriptions are the exception
([*Schedules*](schedules.md)). The text of board items is another exception, and sala translates none of it: with Korean saved, the reads of stackshot's
client API (the items of each session, the filed requests, the Your move list and one item's card) carry `locale=ko`, and the
subjects, work lines, outcomes and card texts shown are the Korean stackshot stores (English where it has none yet). English asks
with no `locale`. Each language keeps its own cached answer (the Korean one in `<name>-ko.json` beside the English file), so a switch
never shows one language's text in the other; push notifications keep reading the English list.

**Where the choice lives.** On the server, as the pref **`lang`** (`en` or `ko`, [*Preferences*](../api.md)), like the other settings, so the
phone and the desktop agree. The page is served already in it: `index.html` and `terminal.html` carry `<html lang="{{lang}}">`, which the
server fills from the saved pref, so a reload paints the right language from the first frame and nothing is kept in `localStorage`. A
tap on a language switches the page at once, without a reload and without losing anything typed, and saves the pref; the page also
reads the pref when it loads, so a change made on another device is taken up.

**The pieces** (all under `static/`):

- `i18n-en.js` sets `window.SALA_I18N_EN`, the English table: dotted key to text, the source of truth for every key. A text with a
  count has two entries, `<key>.one` and `<key>.other`; a value is filled in from `{name}` placeholders.
- `i18n-ko.js` sets `window.SALA_I18N_KO`, the Korean table, with the same keys and placeholders. It is the only file with Korean in it,
  and every Korean character in it is written as a `\uXXXX` escape (no other committed file holds a Hangul character; a test
  checks that, read as bytes). A text with a count needs only `<key>.other`, since Korean has the one plural form. A key it lacks
  shows in English.
- `i18n.js` is the lookup, loaded before every other script: `tl(key, vars)` returns the text in the active language (the active
  language's table, else English, else the key itself), `SalaI18n.apply(root)` words the `data-i18n*` attributes of the markup,
  `tx(key, vars, kind)` returns the attributes of a node a script builds (so the node can be reworded in place), `SalaI18n.setLang`,
  `SalaI18n.onChange(fn)` for a script that keeps text of its own, and `SalaI18n.locale()` for dates and numbers (`en-US` or `ko-KR`).
  Dates keep the configured zone (`SALA_TZ`, `shared.js` `zoneFormat`); only the wording of weekday, month and the zone label follows
  the language.
- The markup says its words in English and names the key: `data-i18n="key"` for the text, `data-i18n-title`, `-placeholder`
  and `-aria-label` for those attributes (`data-i18n-arg` for the one `{arg}` a few texts take). A word a style rule draws
  (`content: attr(data-word)`, the Status and Reload rows of the header menu) is set with `data-i18n-word`, which fills `data-word`.

**Changing the language redraws, it does not reload.** Text the page stored for later (a status line, a note under a form) is stored
as a function that words itself when it is drawn, and each part of the page that builds text from held data (the sidebar, the
Overview, Jobs, Machines, Search, Usage, the forms, the composer's hint, the chips, the header pills) registers with
`SalaI18n.onChange` and draws again from what it holds. The chat's text is not touched.

**Adding a string.** Add the key to `i18n-en.js` (and `<key>.one`/`<key>.other` if it has a count), the Korean text to `i18n-ko.js`
as `\u` escapes, and use it as `tl("key", {name: ...})` in a script or `data-i18n="key"` in the markup, with the English words
between the tags. `tests/test_i18n.py` fails for a key used and not in the English table, a key in the English table that nothing uses,
a Korean key missing, empty or left in English, different placeholders, or markup whose words differ from the table. A text a script
builds once and keeps in the page (an element made by a script) uses `...tx("key")` for its attributes, so a switch can reword it.
An element whose text or attribute script paints from data that arrives later (the header's name, the shell button's tooltip) carries
no `data-i18n*` in the markup: the markup is applied once when the document has loaded, and that apply would otherwise write the
generic words over the script's. Such a text is worded in script at start and again from `SalaI18n.onChange`; a test applies the markup
afresh on every view and fails if anything changes.

**Adding a language.** Another table file (`i18n-xx.js`, with a plural rule in `PLURAL` in `i18n.js` and a `LOCALE` entry), the code in
the `PREFS_LANGS` list in `appconst.py`, a button in the `.side-lang` group, and the same coverage test over the new table.

