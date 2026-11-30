### The page's palette moved to stackshot's: `web/tests/test_theme_contrast.py` new, 126; four files changed (Wed Nov 4th 2026)

The page's colours were a warm grey with an orange accent; they are stackshot's now (a blue accent, `#fafaf8` and `#161617` pages), with the front badge and the
metered lane kept on stackshot's orange. A wrong answer is text a reader cannot make out (a muted or faint grey, a link on a user's bubble, a state word on its own tint, the
red unread chips in the dark theme, a badge's words on its fill), a status bar or splash that does not match the page, an orange that is the accent again (the front badge
turned blue), or a stale colour of the old palette left in a file. Kept: 120 measured pairs (60 a theme, pure Python over the tokens parsed from `style.css`, each at least
4.5:1: every text token on every surface it sits on, text on a solid fill, a state colour on its own 12% tint, the role badges on their 20% fills, the search highlight);
the dark theme's two declarations (system scheme and `data-theme`) agreeing, with every token a plain hex in both themes; the selected row reading `--faint` as `--muted`;
the stackshot values spot-checked; the front badge, its search twin and the metered lane on `--call` and never the accent; the two `theme-color` metas and the manifest
equal to the `--bg` tokens; no hex of the old palette left in any static file (the sala icon's orange is checked to be the one that stays). Changed: the unread count's
tests now hold `--accent-text` on `--accent` at 4.5:1 (they held white and 3:1), the header test the badge on `--call`, the machines test the two tile classes the
Machines tab got. Not covered, and why: a physical phone's status bar, the installed app's splash screen and the page behind the access proxy's login (none can be driven from this
box; the metas and the manifest are held to the tokens, and the render is measured in the existing browser tests). The screenshots are judged by eye.
