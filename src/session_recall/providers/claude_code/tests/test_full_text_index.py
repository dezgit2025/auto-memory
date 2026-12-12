"""Full-text mode in the index: read-back, search depth, file mode 600, output tiers.

Contract: plans/cc-full-text.md, sections "Index", "File mode" and "Output tiers".
"""
from __future__ import annotations

import json
import os
import stat

import pytest

from session_recall.providers.claude_code import index
from session_recall.providers.claude_code.provider import ClaudeCodeProvider
from session_recall.providers.claude_code.reader import parse_session
from session_recall.providers.claude_code.tests import _full_text_helpers as h


def _refresh():
    from session_recall.providers.claude_code.refresh import refresh_index

    return refresh_index()


def _build():
    return index.build_index()


@pytest.fixture()
def full(tmp_path, monkeypatch):
    env = h.setup_env(tmp_path, monkeypatch, full=True)
    h.install_logs(env["proj"])
    return env


@pytest.mark.parametrize("runner", [_build, _refresh], ids=["index", "refresh"])
def test_stored_turns_read_back_equal_to_the_parsed_log(full, runner):
    runner()
    stored = h.read_turns(full["db"])
    for name in h.LOG_NAMES:
        parsed = parse_session(full["proj"] / f"{name}.jsonl", root=full["projects"])
        assert stored[name] == [
            {"session_id": name, "turn_index": i, "user_msg": t["user"],
             "assistant_msg": t["assistant"], "timestamp": t["timestamp"],
             "assistant_summary": t["assistant_summary"]}
            for i, t in enumerate(parsed["turns"])
        ]
    assert any(t["user_msg"].startswith(h.QA_MARKER + "\n") for t in stored["ft_question"])
    assert len(stored["ft_basic"][0]["user_msg"]) == 1200


def test_words_past_500_characters_are_searchable(full, tmp_path, monkeypatch):
    _build()
    assert [r["session_id"] for r in index.query_search("zebraword", days=36500)] == ["ft_basic"]
    off = h.setup_env(tmp_path / "off", monkeypatch, full=False)
    h.install_logs(off["proj"])
    _build()
    assert index.query_search("zebraword", days=36500) == []


def _modes(db):
    out = {}
    for suffix in ("", "-wal", "-shm"):
        p = db.parent / (db.name + suffix)
        if p.exists():
            out[p.name] = stat.S_IMODE(os.stat(p).st_mode)
    return out


@pytest.mark.parametrize("full_text", [True, False], ids=["full", "off"])
@pytest.mark.parametrize("runner", [_build, _refresh], ids=["index", "refresh"])
@pytest.mark.parametrize("existing", [False, True], ids=["create", "existing"])
def test_index_file_is_mode_600(tmp_path, monkeypatch, full_text, runner, existing):
    env = h.setup_env(tmp_path, monkeypatch, full=full_text)
    h.install_logs(env["proj"])
    if existing:
        index._open(env["db"]).close()
        os.chmod(env["db"], 0o644)
    runner()
    modes = _modes(env["db"])
    assert modes[env["db"].name] == 0o600
    assert set(modes.values()) == {0o600}


def test_search_and_show_keep_their_cheap_tiers_by_default(full):
    _build()
    long_a = h.records("ft_basic")[0]["message"]["content"]
    p = ClaudeCodeProvider()
    hits = p.search(query="zebraword", repo=None, limit=10, days=36500)
    assert [r["user_msg"] for r in hits] == [long_a[:500]]
    shown = p.get_session(session_id="ft_basic", turns=None, full=False)["turns"][0]
    whole = p.get_session(session_id="ft_basic", turns=None, full=True)["turns"][0]
    assert shown["user_msg"] == long_a[:500]
    assert shown["assistant_msg"] == whole["assistant_msg"][:500]
    assert len(whole["assistant_msg"]) > 500
    assert whole["user_msg"] == long_a
    assert shown["assistant_summary"] == whole["assistant_summary"]


def test_cli_show_full_flag_prints_whole_text(full, capsys):
    _build()
    long_a = h.records("ft_basic")[0]["message"]["content"]
    code, out = h.run_cli(["show", "ft_basic"], capsys)
    assert code == 0 and json.loads(out)["turns"][0]["user_msg"] == long_a[:500]
    code, out = h.run_cli(["show", "ft_basic", "--full"], capsys)
    assert code == 0 and json.loads(out)["turns"][0]["user_msg"] == long_a
    code, out = h.run_cli(["search", "zebraword", "--days", "36500"], capsys)
    assert code == 0
    assert [len(r["user_msg"]) for r in json.loads(out)["results"]] == [500]
