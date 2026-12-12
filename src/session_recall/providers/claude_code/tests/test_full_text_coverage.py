"""The coverage rule shared by `index --refresh` and work-brain's index_check.

Contract: plans/cc-full-text.md, section "Coverage rule". msg_covers(old, new)
says the new user_msg keeps every character of the old one, allowing exactly
the old reader's cuts (each text block cut at 300, blocks joined by " ", the
whole cut at 500). first_uncovered matches old turns to new turns in order.
"""
from __future__ import annotations

import json
import random

import pytest

from session_recall.providers.claude_code.tests import _full_text_helpers as h


def _cov():
    from session_recall.providers.claude_code import coverage

    return coverage


def _legacy(blocks: list[str]) -> str:
    """What the reader at main 17b0ed0 stored for a list prompt of text blocks."""
    return " ".join(b[:300] for b in blocks)[:500]


def _w(seed: str, n: int) -> str:
    return ((seed + " abc def ghij kl mnopq ") * (n // 10 + 2))[:n]


B = {n: _w(f"b{n}", n) for n in (50, 120, 299, 300, 301, 350, 400, 450)}


@pytest.mark.parametrize("old, new", [
    ("", "anything"),
    ("same text", "same text"),
    ("grew", "grew and more"),
    (_w("s", 1200)[:500], _w("s", 1200)),
    (_legacy([B[350], B[120]]), " ".join([B[350], B[120]])),
    (_legacy([B[50], B[400], B[300]]), " ".join([B[50], B[400], B[300]])),
    (_legacy([B[301]]), B[301]),
    (_legacy([B[120], B[350]]), " ".join([B[120], B[350]])),
    (_legacy([B[350], B[50], B[50]]), " ".join([B[350], B[50], B[50]])),
    (_legacy([B[450], ""]), B[450] + " "),
])
def test_covered(old, new):
    assert _cov().msg_covers(old, new) is True


@pytest.mark.parametrize("old, new", [
    ("yes", "no"),
    ("yes", "a long unrelated message with y e s in it"),
    ("hello world", "hello"),
    (_w("s", 500), _w("s", 499)),
    (_w("s", 500), "X" + _w("s", 500)[1:]),
    (_legacy([B[350], B[120]]), B[350]),
    (_legacy([B[350], B[120]]), B[350] + " " + B[120][:-5]),
    (_legacy([B[350], B[120]]), B[350][:299] + "Z" + B[350][300:] + " " + B[120]),
    (B[299] + " " + B[120], B[299] + "extra " + B[120]),
    (B[350] + " " + B[400], B[350] + " middle " + B[400]),
])
def test_not_covered(old, new):
    assert _cov().msg_covers(old, new) is False


def test_old_reader_outputs_are_covered_by_full_text():
    old = json.loads(h.golden("parse_ft_multiblock.json"))["turns"]
    recs = h.records("ft_multiblock")
    for turn, i in zip(old, (0, 2, 4)):
        blocks = [b["text"] for b in recs[i]["message"]["content"] if b.get("type") == "text"]
        assert turn["user"] == _legacy(blocks)
        assert _cov().msg_covers(turn["user"], " ".join(blocks)) is True


def test_random_block_lists():
    rng = random.Random(13)
    for _ in range(300):
        blocks = [_w(f"r{rng.randrange(99)}", rng.randrange(0, 700)) for _ in range(rng.randrange(1, 5))]
        old, new = _legacy(blocks), " ".join(blocks)
        assert _cov().msg_covers(old, new) is True, blocks
        if old:
            assert _cov().msg_covers(old, new[: len(old) - 1]) is False
            p = rng.randrange(min(len(old), 300))
            flipped = new[:p] + ("#" if new[p] != "#" else "%") + new[p + 1:]
            assert _cov().msg_covers(old, flipped) is False


@pytest.mark.parametrize("old, new, expected", [
    (["a", "b", "c"], ["a", "b", "c"], None),
    (["a", "b", "c"], ["a", "[question-answer]\nQ", "b", "c"], None),
    ([], [], None),
    ([], ["a"], None),
    (["a", "b", "c"], ["a", "c"], 1),
    (["a", "b"], ["b", "a"], 1),
    (["a", "a"], ["a"], 1),
    (["a"], [], 0),
    (["x"], ["a", "b"], 0),
    (["grew", "b"], ["grew more", "b and more"], None),
])
def test_first_uncovered_matches_in_order(old, new, expected):
    assert _cov().first_uncovered(old, new) == expected


def test_first_uncovered_uses_msg_covers_per_turn():
    blocks = [B[350], B[120]]
    old = ["intro", _legacy(blocks)]
    assert _cov().first_uncovered(old, ["intro", "qa", " ".join(blocks)]) is None
    assert _cov().first_uncovered(old, ["intro", "qa", B[350]]) == 1
