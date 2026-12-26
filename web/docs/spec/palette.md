## The palette

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_theme_contrast.py`, `test_colortool_wiring.py`, `test_colors_combos.py`

The colours are stackshot's, under sala's own custom properties in `static/style.css` (a light block, a `prefers-color-scheme: dark` block and a
`:root[data-theme="dark"]` block that repeat each other): `--bg`/`--side-bg` `#fafaf8` and `#161617`, `--accent` the app's one orange (`#ad4608` light, `#f0a06a` dark, the dark one the same orange as the app icons'; the light one holds 4.7:1 or better on every light surface, the dark one 6.6:1 or better on every dark surface; the send button, the tabs' underline, focus rings, the unread counts,
the drop line, the effort tints, links), `--call` and `--role-front-text` the same orange and `--warn` stackshot's amber. Everything that was blue follows the accent. Orange now has several meanings, told apart by shape and place:
the accent (buttons, links, rings, counts), the **front badge** and the **metered lane** (`--call` and `--role-front-text`; the same `#ad4608` and `#f0a06a` as the accent, there is no second orange in the app, and `test_theme_contrast.py` fails on any other orange in a page file; the front badge's fill is the orange at 12% over the page, as at 20% the light text measured 4.10:1).
The lane colours (`--lane-*`), the model family colours, the black Terminal and Shell, and the sala icon (the PNGs and the tab icons, whose `#f0a06a` is the dark theme's orange too) are not part of the palette move and keep theirs.

Four tokens were added to the ones the page had: `--link` (the accent as the colour of text: the same orange as `--accent`, 4.7:1 or better on every surface,
so a link on a user's bubble holds 4.5:1), `--waiting-text` (the text on a red `--waiting` fill: white in the light theme, the dark panel colour in the dark one) and stackshot's `--call` and `--warn`
(the page had neither). A text token is held at WCAG AA (4.5:1) on every surface it sits on, in both themes, with `--faint` reading as `--muted` on a selected
row (`.sess.selected`, `.has-selected`). `--muted`, `--faint`, `--busy`, `--warn` and `--call` differ slightly from stackshot's own values for that reason
(comment at the top of `style.css`). The status bar and the strip behind the gesture bar are each theme's `--bg` (`<meta name="theme-color">` in `index.html`), the
launch splash is the dark one (`manifest.webmanifest`, see "Install as an app").

Tests: `tests/test_theme_contrast.py` (pure Python over the tokens in `style.css`: every text pair's ratio in both themes, the three token blocks agreeing, the front
badge and metered lane on `--call`, the accent and link pairs, the metas and the manifest equal to `--bg`, no colour of the old palette left in the static files); the browser tests that measure
computed colours (`test_unread_count.py`, `test_header_layout.py`, `test_lane_status_pill.py`, `test_quota.py` and others) hold the same 4.5:1 on the rendered page.

### The color tool

The page does not draw the color tool's **Colors** button (`#side-colors`; `v3-menu.css` hides it, and the sidebar's **Theme** button is what the page offers).
The tool still loads, and a look stored in the browser still applies on the **dark** theme; in the light theme (the system's, or `data-theme="light"` on `<html>`)
nothing is applied. What follows is the tool behind that button: its panel opens upward from the button, fits 360 px without a sideways scroll and scrolls inside the window. At the bottom of the panel, beside the button, one box holds the presets and the saved
combinations; above it a **Fields** button folds away the 14 fields (each with the browser's own color picker and a hex box; the contrast numbers) and the preview, closed at first and opened by a click, and
opening it grows the panel upward. The panel itself (**Reset**; the presets; the saved combinations; the fold; the fields) is **stackshot's shared color tool**, `static/colortool.js`, which sala pins as a verbatim copy
and never edits: its sha256 is in `static/colortool.js.sha256`, and `tests/test_colortool_wiring.py` fails when the two differ. To take a newer version, run `web/tools/pin-colortool`
(it copies `~/stackshot/shared/colortool.js`, or the path given as its argument, and rewrites the sha file), then run that test. Sala's own part is `static/colortool-sala.js`: the settings
the tool is given (which variables each field sets, how the shipped look is read, the preview of sala's buttons and labels, the panel's note and example hex) and the one call that applies the stored look in the head. A field that follows others (the three label fields and the disabled pair) shows sala's own shipped value while none of the fields it follows is set, and is worked out from the live ones once one is; the panel says "shipped" or "follows the others" beside it. The tool runs the wiring's `onApply` hook in the light theme too, with nothing to apply; the hook then only puts the dark `theme-color` meta back and returns.
Load order: `index.html` and `terminal.html` load `colortool.js` and then `colortool-sala.js` in the head (the stored look is applied before the first paint); only the end of
`index.html`'s body starts the button (`SalaColors.init()`); the terminal page applies the look and has no button. The owners are `colors.py`
and `routes_item.py` (the saved list's three routes), `colortool-sala.js` and the pinned `colortool.js`.

| Field (panel label) | Variables it sets |
|---|---|
| `bg` Page background | `--bg`, `--side-bg`, and the dark `theme-color` meta |
| `card` Cards | `--panel`, and `--code-bg`, `--hover`, `--selected`, `--user-bubble` each moved by the amount the card colour moved from its shipped value |
| `fg` Body text | `--text` |
| `mut` Muted text | `--muted` |
| `line` Lines | `--border` |
| `ibd` Button outlines | `--faint` |
| `link` Text and links | `--link`, `--call`, `--accent`, `--role-front-text`, `--acc` (the orange that is text or a stroke) |
| `solid` Solid fills | `--accent-solid` (the primary buttons, Reload on the update strip included; the tints that selected chips and the front badge mix from it) |
| `onsolid` Text on solid fills | `--accent-on-solid` |
| `labbg` Small label fill | `--label-bg`: the unread count, the "max" effort tag, the front badge |
| `labfg` Small label text | `--label-fg`: the same three |
| `labbd` Small label outline | `--label-bd`: the same three (an inner 1 px ring on the count and the tag, the border of the front badge); equal to the fill it is no visible outline |
| `disbg` Disabled fill, `disfg` Disabled text | `--dis-bg`, `--dis-fg`, and `--dis-op: 1` with them |

The stylesheets read every new name with a fallback (`var(--accent-solid, var(--accent))`, `var(--label-bd, transparent)`, `var(--dis-op, .45)`), so without the script nothing changes.
**Disabled buttons**: the idle Send button (`.send-btn:disabled`) was the solid fill faded to 45% opacity, which turns it brown. In the dark theme it now ships as `--dis-bg` and `--dis-fg` at opacity 1
(`--dis-op`), `#2a2a2c` and `#a3a29d` (*The shipped dark look*, below); in the light theme, where those tokens are not set, it is still the faded solid. With the script's variables set it is exactly the colors it was given. The two other solid buttons that fade by opacity, Create session and Start quick session
(`.ns-submit:disabled`, and `#ns-submit`, `#sd-submit` in the page's `look` style), take the same pair; the paperclip and the Stop button of a running `!` command are not solid buttons and are left alone.
Setting either disabled field sets both (the other from the shipped look).

**The shipped dark look.** The dark theme ships one saved combination as its default, because it keeps the one orange and gives the small labels and the disabled buttons a quiet pair of their own. Its 14 values:
`bg` `#161617`, `card` `#1f1f21`, `fg` `#ececea`, `mut` `#a3a29d`, `line` `#2c2c2e`, `ibd` `#929190`, `link` `#f0a06a`, `solid` `#f0a06a`, `onsolid` `#1f1f21`, `labbg` `#3a2619`, `labfg` `#f0a06a`, `labbd` `#3a2619`, `disbg` `#2a2a2c`, `disfg` `#a3a29d`.
The first nine are the dark theme's own tokens (the neutrals, and the one orange for links, accents and the solid fill, with its dark text); the other five are tokens of their own in `style.css`, in a block beside the dark theme's (`--label-bg`, `--label-fg`, `--label-bd`, `--dis-bg`, `--dis-fg`, and `--dis-op: 1`):
a small label (the unread count, the front badge in the title bar and a search hit, the "max" effort tag) is the orange on a deep brown, `#f0a06a` on `#3a2619` (6.76:1) with an outline of the fill's own color (none to see), and a disabled solid button (Send, Create session, Start quick session) is a flat grey, `#a3a29d` on `#2a2a2c` (5.60:1) at full opacity.
There is still one orange (`link`, `solid` and `labfg` are all `#f0a06a`). The light theme sets none of the six and keeps the stylesheets' fallbacks (the solid fill with its text, the faded button). The panel's `shipped()` (`colortool-sala.js`) reads the six tokens, so the **Original orange theme** preset and the boxes of the fields that follow others show exactly these 14 values;
with no token (the light theme) it works the labels and the disabled pair out from the solid fill as before, and the terminal page, which has no palette, answers from the wiring's fallback table. `tests/test_colortool_wiring.py` and `tests/test_theme_contrast.py` hold it.

**Presets** (all neutrals the same: `#161617`, `#1f1f21`, `#ececea`, `#a3a29d`, `#2c2c2e`, `#929190`; the label outline equals the label fill; disabled `#2a2a2c` / `#a3a29d`), by
text and links / solid / text on solid / label fill / label text: **Original orange theme** (id `live`) is what the app ships (the combination above) and clears every override, as Reset does (the boxes then show the shipped values); **Sky** `#7cb7ff` / `#2a6fd0` / `#ffffff` / `#14283f` / `#7cb7ff`; **Mint** `#5fd3a6` / `#18805d` / `#ffffff` / `#10302a` / `#5fd3a6`;
**Violet** `#b79cff` / `#7a52e0` / `#ffffff` / `#251c46` / `#b79cff`; **Rose** `#ff8fb0` / `#d6336c` / `#ffffff` / `#40182a` / `#ff8fb0`. The list is the pinned file's (version 3; the presets of version 2 are gone from it, and a look stored or saved from one of them keeps applying, because what is kept is the fields, never a preset's id).

**Contrast**: the gate is `warn`: nothing is refused or corrected; a ratio below its limit is a note beside the field.

**What the pinned version does for the fields that follow others**: while none of the fields a small-label or disabled field follows is set, the panel shows the value `shipped()` returns for it (the six tokens above) and says "shipped"; once one is set, the tool works it out from the live ones, and the page draws what the tool then sets.

**Saved combinations** are one list on the account that stackshot's page shares, held by stackshot; sala reaches it through its own server, which adds the token and the sender label
(`colors.py`; the browser sends and sees neither): `GET /api/colors/combos`, `POST /api/colors/combos` `{name, values}` (a name already in the list, case ignored, is replaced in place)
and `POST /api/colors/combos/delete` `{id}`. The name (1 to 40 characters, no control characters) and the 14 colors (`#rrggbb`) are checked before anything is forwarded; the list is not cached, so a
combination saved from the other page shows when the panel is next opened; a row that is not a whole combination of 14 colors is left out; a failure comes back as `{error, field}` (stackshot's own
sentence for a refusal, 502 when it cannot be reached or refused the token, 503 when this machine has no token or the list cannot be read). With the list unavailable the panel says so beside the
list and everything else works. Applying a saved combination fills the 14 fields and keeps them like a pick. The saved list is permanent. Needs `sala-web` in stackshot's `[project_agent] form_senders`
and this machine in `form_machines`.

What is applied stays in this browser: the 14 values as inline custom properties on `<html>`, kept in `localStorage` (key `sala-colortry`: the key keeps the name it had, so a look stored
before the tool was pinned keeps loading; a flat map of `#rrggbb`, only the fields that differ from what they would be unset; without storage the pick lasts until the page closes; whether the Fields fold is open is kept beside it, under `sala-colortry:fields`, and the fold is closed when storage is off or empty). The only request
the tool makes is to `api/colors/combos`. The cfg also restores the dark `theme-color` meta on Reset, the Original orange theme preset and the light theme. On the terminal page the page stays black and a pick reaches only the Copy
offer. Tests: `tests/test_colortool_wiring.py`, `tests/test_colors_combos.py`.

