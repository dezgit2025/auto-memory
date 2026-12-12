"""Mode off (SESSION_RECALL_CC_FULL_TEXT unset) = today's output, byte for byte.

The golden files in fixtures_full_text/golden_off/ were captured from the
unmodified code at main 17b0ed0 (plans/cc-full-text.md, "Mode off"). They are
never regenerated from new code. These tests pass before and after the build;
they exist so the build cannot change what users without the setting see.
"""
from __future__ import annotations

import json

import pytest

from session_recall.providers.claude_code import index
from session_recall.providers.claude_code.reader import parse_session
from session_recall.providers.claude_code.tests import _full_text_helpers as h


@pytest.fixture()
def off(tmp_path, monkeypatch):
    env = h.setup_env(tmp_path, monkeypatch, full=False)
    h.install_logs(env["proj"])
    return env


@pytest.mark.parametrize("name", h.LOG_NAMES)
def test_parse_output_is_unchanged(off, name):
    result = parse_session(off["proj"] / f"{name}.jsonl", root=off["projects"])
    assert h.dump_parse(result) == h.golden(f"parse_{name}.json")


def test_the_5000_line_read_cap_stays_when_off(off):
    path = h.make_long_log(off["proj"] / "ft_long.jsonl")
    result = parse_session(path, root=off["projects"])
    summary = {"turns_count": result["turns_count"], "last_user": result["turns"][-1]["user"],
               "first_user": result["turns"][0]["user"]}
    assert json.dumps(summary, indent=1) + "\n" == h.golden("parse_ft_long_summary.json")


def test_index_rows_are_unchanged(off):
    index.build_index()
    assert h.dump_index(off["db"]) == h.golden("index_rows.json")


@pytest.mark.parametrize("name", sorted(h.CLI_GOLDEN_CASES))
def test_cli_output_is_unchanged(off, capsys, name):
    index.build_index()
    code, out = h.run_cli(h.CLI_GOLDEN_CASES[name], capsys)
    assert code == 0
    assert out == h.golden(name)
