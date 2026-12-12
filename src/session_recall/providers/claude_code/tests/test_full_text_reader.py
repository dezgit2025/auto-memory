"""Full-text mode (SESSION_RECALL_CC_FULL_TEXT=1): what parse_session returns.

Contract: plans/cc-full-text.md, sections "Parsing in full-text mode" and
"Question-answer turns". Expected values come from the raw fixture records,
never from the code under test.
"""
from __future__ import annotations

import json

import pytest

from session_recall.providers.claude_code.reader import parse_session
from session_recall.providers.claude_code.tests import _full_text_helpers as h


def _parse(env, name):
    path = env["proj"] / f"{name}.jsonl"
    return parse_session(path, root=env["projects"])


@pytest.fixture()
def full(tmp_path, monkeypatch):
    env = h.setup_env(tmp_path, monkeypatch, full=True)
    h.install_logs(env["proj"])
    return env


def _texts(rec) -> list[str]:
    return [b["text"] for b in rec["message"]["content"] if b.get("type") == "text"]


def test_whole_string_prompt_and_whole_turn_reply(full):
    recs = h.records("ft_basic")
    long_a = recs[0]["message"]["content"]
    assert len(long_a) == 1200
    reply = "\n\n".join(_texts(recs[1]) + _texts(recs[4]) + _texts(recs[5]))
    result = _parse(full, "ft_basic")
    assert result["turns"] == [
        {"user": long_a, "assistant": reply, "assistant_summary": reply[:300],
         "timestamp": recs[1]["timestamp"]},
        {"user": "short second prompt", "assistant": "ok", "assistant_summary": "ok",
         "timestamp": recs[7]["timestamp"]},
    ]
    assert result["turns_count"] == 2
    assert len(result["turns"][0]["assistant_summary"]) == 300
    assert "hidden" not in result["turns"][0]["assistant"]


def test_session_fields_unchanged_in_full_mode(full):
    result = _parse(full, "ft_basic")
    assert result["summary"] == "short second prompt"
    assert result["files"] == [{"file_path": "/fixture/home/Projects/demo/app.py",
                                "tool_name": "Read"}]
    assert result["repository"] == "Projects/demo"
    assert sorted(result) == sorted(json.loads(h.golden("parse_ft_basic.json")))


def test_list_prompts_keep_every_text_block_whole(full):
    recs = h.records("ft_multiblock")
    users = [" ".join(_texts(recs[i])) for i in (0, 2, 4)]
    assert len(_texts(recs[0])[0]) == 350
    result = _parse(full, "ft_multiblock")
    assert [t["user"] for t in result["turns"]] == users
    assert [t["assistant"] for t in result["turns"]] == ["reply one", "reply two", "reply three"]


def _qa(questions: list[tuple[str, list[str]]], answer: str) -> str:
    lines = [h.QA_MARKER]
    for question, labels in questions:
        lines.append(f"Q: {question}")
        lines.append("Options: " + " | ".join(labels))
    lines.append(f"Answer: {answer}")
    return "\n".join(lines)


def test_question_dialogs_become_their_own_turns(full):
    recs = h.records("ft_question")
    answer1 = recs[3]["message"]["content"][0]["content"]
    answer2 = recs[9]["message"]["content"][0]["content"][0]["text"]
    qa1 = _qa([("Which database?", ["SQLite (Recommended)", "Postgres"]),
               ("Which checks?", ["Unit", "Golden", "Browser"])], answer1)
    qa2 = _qa([("Ship it now?", ["Yes", "No"])], answer2)
    result = _parse(full, "ft_question")
    assert result["turns"] == [
        {"user": "Pick the plan options", "assistant": "Let me ask two questions.",
         "assistant_summary": "Let me ask two questions.", "timestamp": recs[1]["timestamp"]},
        {"user": qa1, "assistant": "Great, SQLite it is.\n\nDone listing.",
         "assistant_summary": "Great, SQLite it is.\n\nDone listing.",
         "timestamp": recs[4]["timestamp"]},
        {"user": qa2, "assistant": "", "assistant_summary": "",
         "timestamp": recs[9]["timestamp"]},
        {"user": "Not yet, first run the tests", "assistant": "Running tests.",
         "assistant_summary": "Running tests.", "timestamp": recs[11]["timestamp"]},
    ]


def test_marker_is_the_first_line_of_question_turns_only(full):
    result = _parse(full, "ft_question")
    marked = [t["user"].split("\n", 1)[0] == h.QA_MARKER for t in result["turns"]]
    assert marked == [False, True, True, False]
    assert "a.txt" not in json.dumps(result["turns"])


def test_prompts_without_a_reply_are_kept(full):
    recs = h.records("ft_dangling")
    result = _parse(full, "ft_dangling")
    assert result["turns"] == [
        {"user": "first prompt, interrupted", "assistant": "", "assistant_summary": "",
         "timestamp": recs[0]["timestamp"]},
        {"user": "second prompt", "assistant": "answer to second",
         "assistant_summary": "answer to second", "timestamp": recs[2]["timestamp"]},
        {"user": "final prompt with no reply", "assistant": "", "assistant_summary": "",
         "timestamp": recs[3]["timestamp"]},
    ]


def test_a_6000_line_log_is_read_to_its_end(full):
    path = h.make_long_log(full["proj"] / "ft_long.jsonl")
    assert len(path.read_text().splitlines()) == 6000
    result = parse_session(path, root=full["projects"])
    assert result["turns_count"] == 3000
    assert result["turns"][-1]["user"] == "final-turn-marker"
    assert result["turns"][-1]["assistant"] == "reply 2999"


def test_the_1mb_line_cap_stays_in_full_mode(full):
    recs = h.records("ft_dangling")
    path = full["proj"] / "big.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(recs[1]) + "\n")
        f.write(json.dumps({"type": "user", "message": {"content": "x" * 1_100_000}}) + "\n")
        f.write(json.dumps(recs[2]) + "\n")
    result = parse_session(path, root=full["projects"])
    assert [t["user"] for t in result["turns"]] == ["second prompt"]


@pytest.mark.parametrize("value", ["0", "", "true", "yes"])
def test_only_the_value_1_turns_full_text_on(tmp_path, monkeypatch, value):
    env = h.setup_env(tmp_path, monkeypatch, full=False)
    h.install_logs(env["proj"])
    monkeypatch.setenv(h.FULL_ENV, value)
    for name in h.LOG_NAMES:
        assert h.dump_parse(_parse(env, name)) == h.golden(f"parse_{name}.json")
