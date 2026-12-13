"""The urgent mark, shared by the chat's causal rule (chatcausal.py): `urgent_mark(text, owner)`.

THE URGENT MARK: the line opens with `[for <owner>] urgent: <reason>` (the hooks' convention) with a reason of three or more characters. A reply that carries it is
delivered at once whatever the answer gate says. The gate itself, and the rule that holds or releases a reply, are deliveryqueue.py's (`decide`): this module only
reads the mark.
"""

from __future__ import annotations

import re


def _urgent_re(owner: str) -> re.Pattern:
    """`[for <owner>] urgent: <reason>`, the owner's mark spelled as the chat view spells it (chatturns._mark_re: the name, "owner", "the owner")."""
    names = sorted((n for n in {owner.strip(), "owner", "the owner"} if n), key=len, reverse=True)
    return re.compile(r"\s*\[for (?:%s)\][ \t]*urgent[ \t]*:(.*)" % "|".join(re.escape(n) for n in names), re.I)


def urgent_mark(text: object, owner: str) -> bool:
    """Whether the first non-empty line opens `[for <owner>] urgent: <reason>` (the owner's own mark, no other name) with a reason of 3 or more non-space characters (the hooks' rule)."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    m = _urgent_re(owner).match(first)
    return bool(m) and len(re.sub(r"\s", "", m.group(1))) >= 3
