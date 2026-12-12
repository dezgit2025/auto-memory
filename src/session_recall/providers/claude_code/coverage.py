"""The coverage rule: does the new user text keep every character of the old one?

Shared with work-brain's index_check (same rule, same cases). See
plans/cc-full-text.md, section "Coverage rule".
"""
from __future__ import annotations

_PIECE = 300   # the old reader cut each text block at this many characters
_OLD_MAX = 500  # and cut the joined prompt at this many


def _gap_split_covers(old: str, new: str) -> bool:
    """Rule (b): old is A + " " + B, with one block's tail missing after A."""
    if len(old) <= _PIECE or len(old) > _OLD_MAX or not new.startswith(old[:_PIECE]):
        return False
    p = old.find(" ", _PIECE)
    while p != -1:
        start = p - _PIECE
        if (start == 0 or old[start - 1] == " ") and new.startswith(old[:p]):
            tail = old[p + 1:]
            j = new.find(" ", p)
            while j != -1:
                if new.startswith(tail, j + 1):
                    return True
                j = new.find(" ", j + 1)
        p = old.find(" ", p + 1)
    return False


def msg_covers(old: str, new: str) -> bool:
    """True when new is old, grown, or old with the old reader's one block gap."""
    return new.startswith(old) or _gap_split_covers(old, new)


def first_uncovered(old: list[str], new: list[str]) -> int | None:
    """Position of the first old turn with no in-order match in new, else None."""
    j = 0
    for i, text in enumerate(old):
        while j < len(new) and not msg_covers(text, new[j]):
            j += 1
        if j == len(new):
            return i
        j += 1
    return None
