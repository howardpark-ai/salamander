### The card under a reply takes the reply text's width and draws its id as its title: `web/tests/test_chat_answer_ui.py` (browser) +1 at two sizes (Mon Nov 30th 2026)

The card under a reply stopped at 560 px, narrower than the reply's text (68ch), and its item id was 12 px, regular weight, muted. The card is now 68ch at 15 px, the reply text's measure, and the id takes the title's size, weight and color.

Kept (a headless Chromium; GitHub CI runs it): at 390 x 844 and 1280 x 800 the card is as wide as the reply's text column (within 1 px), and the id's computed font-size, font-weight and color equal the title link's; the id text is what `SalaAnswerFrame.itemIdLabel` returns (the one place the card's id text is written), and the header holds the id and the title and no owner name. Each assertion was seen failing with its rule put back (the width at 1280 only, as at 390 the column is narrower than either cap).

Not covered, and why: stackshot's own card was not read (its pages need a sign-in); the id is drawn as this card's title is.
