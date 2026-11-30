### `web/tests/test_code_wrap.py`: new, 2 cases (Sun Oct 25th 2026)

A code block that scrolled sideways was hard to read: it now shows wrapped, while the copy button copies it without the wrap's line breaks. A fenced code block in the chat now wraps (`white-space: pre-wrap`, `overflow-wrap: anywhere`, CSS
only; `.md pre` in `style.css`). The test renders four blocks (a 300-character token, a long URL, a long curl line, three short
lines) at a desktop and a 390px phone width: each fits its box (`scrollWidth <= clientWidth`, no page scroll), the long ones take
several screen lines, the short block keeps exactly its three, the copy button stays inside the block, its click hands the
clipboard the raw source with no newline added, and a hand selection of the block gives the same text. The copy-text half guards
what a user pastes (a wrap that leaked into the copied text would break a pasted command). `test_code_copy.py` (the long block is
now a taller block, not a scrolling one-liner) and `test_chat_overflow.py` (a code block no longer scrolls sideways) follow.
Not checked: how the wrapped blocks look on a phone.
