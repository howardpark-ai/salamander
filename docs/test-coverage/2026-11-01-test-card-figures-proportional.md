### `web/tests/test_card_figures_proportional.py` (new, 5; a lone figure on a card has proportional digits, Sun Nov 1st 2026)

What it is: the Overview's lone figures (the spend and usage cards' `.c-v`, the phone strip's chips, the tabs' counts) were set in tabular digits, which gives a narrow "1" a full-width slot: a card's "$1.11" read as spaced out. They are now proportional; tabular digits stay where numbers line up in a column (the quota rows' percents, the models' and sessions' amounts and shares).

Kept (headless Chromium, else skipped; cards drawn from stubbed answers): the computed `font-variant-numeric` of each class at 1280 and 390 px wide and on the bedrock lane's details page (proportional for the lone ones, tabular for the columns); and the bedrock figure measured against itself, "1111" narrower than "0000" when the page's font has narrower digits (it says nothing on a runner whose font has none).

Not checked: how the tabular columns look beyond their computed style.
