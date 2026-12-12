"""`session-recall-cc index --refresh`: re-parse every log on disk, upsert, never delete.

Contract: plans/cc-full-text.md, section "Refresh". refresh_index() returns
{"refreshed": int, "kept": [session ids left as they were], "missing_logs": int,
"errors": int}. A session is replaced only when its old turns are covered by
the new ones (the coverage rule); otherwise it is left exactly as it was.
"""
from __future__ import annotations

import json
import os

import pytest

from session_recall.providers.claude_code import index
from session_recall.providers.claude_code.reader import parse_session
from session_recall.providers.claude_code.tests import _full_text_helpers as h

OLD = 978_307_200  # 2001-01-01: older than any mtime cut-off


def _refresh():
    from session_recall.providers.claude_code.refresh import refresh_index

    return refresh_index()


@pytest.fixture()
def full(tmp_path, monkeypatch):
    env = h.setup_env(tmp_path, monkeypatch, full=True)
    env["logs"] = h.install_logs(env["proj"])
    return env


def _parsed_turns(env, name):
    turns = parse_session(env["proj"] / f"{name}.jsonl", root=env["projects"])["turns"]
    return [t["user"] for t in turns]


def _stored(env, name):
    return [t["user_msg"] for t in h.read_turns(env["db"])[name]]


def test_refresh_ignores_the_mtime_cut_offs(full, monkeypatch):
    for log in full["logs"]:
        os.utime(log, (OLD, OLD))
    monkeypatch.setenv("SESSION_RECALL_JSONL_DAYS", "1")
    assert index.build_index()["indexed"] == 0
    stats = _refresh()
    assert stats["refreshed"] == 4 and stats["kept"] == [] and stats["errors"] == 0
    for name in h.LOG_NAMES:
        assert _stored(full, name) == _parsed_turns(full, name)


def test_refresh_reads_logs_older_than_the_last_run(full):
    index.build_index()
    log = full["proj"] / "ft_dangling.jsonl"
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "assistant", "timestamp": "2026-11-23T07:02:00.000Z",
                            "message": {"content": [{"type": "text", "text": "late reply"}]}}) + "\n")
    os.utime(log, (OLD, OLD))
    assert index.build_index()["indexed"] == 0
    _refresh()
    assert h.read_turns(full["db"])["ft_dangling"][-1]["assistant_msg"] == "late reply"


@pytest.mark.parametrize("prune", [None, "1"])
def test_refresh_never_prunes(tmp_path, monkeypatch, prune):
    env = h.setup_env(tmp_path, monkeypatch, full=True)
    recs = [dict(r, timestamp="2020-01-01T00:00:00.000Z") for r in h.records("ft_basic")]
    h.write_log(env["proj"] / "old-session.jsonl", recs)
    index.build_index()
    assert h.session_ids(env["db"]) == {"old-session"}
    if prune is None:
        monkeypatch.delenv("SESSION_RECALL_CC_PRUNE_DAYS", raising=False)
    else:
        monkeypatch.setenv("SESSION_RECALL_CC_PRUNE_DAYS", prune)
    _refresh()
    assert h.session_ids(env["db"]) == {"old-session"}
    index.build_index()  # contrast: a normal run with this setting does prune
    assert h.session_ids(env["db"]) == set()


def test_refresh_keeps_sessions_whose_log_is_gone(full):
    index.build_index()
    before = h.read_turns(full["db"])
    (full["proj"] / "ft_basic.jsonl").unlink()
    stats = _refresh()
    assert h.read_turns(full["db"]) == before
    assert stats["missing_logs"] == 1


@pytest.mark.parametrize("cut", ["fewer turns", "shorter message"])
def test_refresh_never_replaces_with_less(full, cut):
    index.build_index()
    before = h.read_turns(full["db"])
    if cut == "fewer turns":
        name, recs = "ft_question", h.records("ft_question")[:2]
    else:
        name, recs = "ft_basic", h.records("ft_basic")
        recs[0] = dict(recs[0], message={"content": recs[0]["message"]["content"][:700]})
    h.write_log(full["proj"] / f"{name}.jsonl", recs)
    stats = _refresh()
    assert stats["kept"] == [name]
    assert h.read_turns(full["db"]) == before


def test_refresh_with_the_mode_off_keeps_a_full_text_index(full, monkeypatch):
    index.build_index()
    before = h.read_turns(full["db"])
    monkeypatch.delenv(h.FULL_ENV)
    stats = _refresh()
    assert sorted(stats["kept"]) == sorted(h.LOG_NAMES)
    assert h.read_turns(full["db"]) == before


def test_refresh_upgrades_an_index_built_with_the_mode_off(full, monkeypatch):
    monkeypatch.delenv(h.FULL_ENV)
    index.build_index()
    assert h.dump_index(full["db"]) == h.golden("index_rows.json")
    monkeypatch.setenv(h.FULL_ENV, "1")
    stats = _refresh()
    assert stats["kept"] == []
    for name in h.LOG_NAMES:
        assert _stored(full, name) == _parsed_turns(full, name)
    assert len(_stored(full, "ft_question")) == 4


def test_refresh_adds_sessions_not_in_the_index(full):
    stats = _refresh()
    assert h.session_ids(full["db"]) == set(h.LOG_NAMES)
    assert stats["refreshed"] == 4


def test_cli_index_refresh(full, capsys):
    index.build_index()
    (full["proj"] / "ft_basic.jsonl").unlink()
    code, out = h.run_cli(["index", "--refresh"], capsys)
    assert code == 0
    stats = json.loads(out)
    assert stats["kept"] == [] and stats["missing_logs"] == 1
    assert {"refreshed", "kept", "missing_logs", "errors"} <= set(stats)
    assert h.session_ids(full["db"]) == set(h.LOG_NAMES)


def test_cli_refuses_refresh_with_rebuild(full, capsys):
    index.build_index()
    before = h.dump_index(full["db"])
    (full["proj"] / "ft_basic.jsonl").unlink()
    code, _ = h.run_cli(["index", "--refresh", "--rebuild"], capsys)
    assert code == 2
    assert h.dump_index(full["db"]) == before
    code, _ = h.run_cli(["index", "--refresh"], capsys)  # the flag itself exists
    assert code == 0
    assert h.session_ids(full["db"]) == set(h.LOG_NAMES)
