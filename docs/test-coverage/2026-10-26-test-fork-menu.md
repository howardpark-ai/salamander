### `web/tests/test_fork_menu.py`: new, 6 (Mon Oct 26th 2026)

Fork moved from a header button to a **⋯** at the end of each sidebar row, because the header's fold is measured
to the pixel. A wrong answer is a fork of another session than the row's, a fork offered where it cannot work (a session with no tmux pane
to take a conversation from: the sdk lane's), a menu that stays open over the page or opens the session under it, a session started by
the menu itself, or an element added to the header. Kept: the ⋯ only on the rows that can be forked (a quick session is forkable, as
`lib/spawn.sh` allows; the sdk lane's row has none); the menu offering Fork with `side?from:<name>` for that very row, whole on the screen,
the click not following the row's link; the link opening the Quick session form with the fork filled in and nothing spawned; a quick session's
own menu; Escape, a click elsewhere, a second click, and the keyboard (Enter opens it with the entry focused, Escape gives the focus back to the
button: that check found the button hidden once the menu closed, so it kept no focus, and the order in `closeRowMenu` was changed); a phone
showing the ⋯ on the open session only; the header unchanged. Not covered, and why: a real hover and a real touch. Headless Chromium reports
`hover: none` and a fine pointer in every mode, so the stylesheet's `(pointer: coarse) and (hover: none)` rule never applies there; the
hover is held by focus (`:focus-within` shows the ⋯ as hover does), and the rule itself by a check of the stylesheet's text. `sala spawn --side
--fork-of <agent> --dry-run` was run by hand after the change: unchanged, nothing made.
