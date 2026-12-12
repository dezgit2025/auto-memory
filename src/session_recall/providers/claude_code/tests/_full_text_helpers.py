"""Shared helpers for the full-text mode tests (plans/cc-full-text.md).

Test code: the builder must not edit this file. Everything lives in pytest's
tmp_path; the index path comes from SESSION_RECALL_CC_INDEX_PATH and the
projects folder is monkeypatched, so no test reads or writes ~/.claude.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import sqlite3

FIXTURES = pathlib.Path(__file__).parent / "fixtures_full_text"
GOLDEN = FIXTURES / "golden_off"
LOG_NAMES = ("ft_basic", "ft_multiblock", "ft_question", "ft_dangling")
PROJECT = "-fixture-home-Projects-demo"
FULL_ENV = "SESSION_RECALL_CC_FULL_TEXT"
QA_MARKER = "[question-answer]"
FAR_DAYS = "999999"


def setup_env(tmp_path, monkeypatch, *, full: bool) -> dict:
    """Fake projects folder + index path in tmp_path; full-text mode on or off."""
    projects = tmp_path / "projects"
    proj = projects / PROJECT
    proj.mkdir(parents=True)
    db = tmp_path / "index" / "sr-index.db"
    monkeypatch.setenv("SESSION_RECALL_CC_INDEX_PATH", str(db))
    monkeypatch.setenv("SESSION_RECALL_ENABLE_CLAUDE_BACKEND", "1")
    monkeypatch.setenv("SESSION_RECALL_JSONL_DAYS", FAR_DAYS)
    monkeypatch.setenv("SESSION_RECALL_CC_PRUNE_DAYS", FAR_DAYS)
    for target in (
        "session_recall.providers.claude_code.detect.CC_PROJECTS_DIR",
        "session_recall.providers.claude_code.reader._CLAUDE_PROJECTS_ROOT",
        "session_recall.providers.claude_code.provider.CC_PROJECTS_DIR",
    ):
        monkeypatch.setattr(target, projects)
    if full:
        monkeypatch.setenv(FULL_ENV, "1")
    else:
        monkeypatch.delenv(FULL_ENV, raising=False)
    return {"projects": projects, "proj": proj, "db": db}


def install_logs(proj: pathlib.Path, names=LOG_NAMES) -> list[pathlib.Path]:
    """Copy the committed fixture logs into the fake project folder."""
    out = []
    for name in names:
        dest = proj / f"{name}.jsonl"
        shutil.copyfile(FIXTURES / f"{name}.jsonl", dest)
        out.append(dest)
    return out


def records(name: str) -> list[dict]:
    """The raw records of a committed fixture log."""
    text = (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def write_log(path: pathlib.Path, recs: list[dict]) -> pathlib.Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return path


def make_long_log(path: pathlib.Path, n_lines: int = 6000) -> pathlib.Path:
    """n_lines lines, two per turn; the last turn's prompt is 'final-turn-marker'."""
    cwd = "/fixture/home/Projects/demo"
    recs = []
    for i in range(n_lines // 2):
        prompt = "final-turn-marker" if i == n_lines // 2 - 1 else f"prompt number {i}"
        ts = f"2026-11-24T{(i // 3600) % 24:02d}:{(i // 60) % 60:02d}:{i % 60:02d}.000Z"
        recs.append({"type": "user", "timestamp": ts, "cwd": cwd,
                     "message": {"content": prompt}})
        recs.append({"type": "assistant", "timestamp": ts,
                     "message": {"content": [{"type": "text", "text": f"reply {i}"}]}})
    return write_log(path, recs)


def dump_parse(result) -> str:
    return json.dumps(result, sort_keys=True, ensure_ascii=False, indent=1) + "\n"


def _rows(conn: sqlite3.Connection, sql: str) -> list[list]:
    return [list(r) for r in conn.execute(sql).fetchall()]


def dump_index(db: pathlib.Path) -> str:
    """Every session, turn and file row (not cc_meta, which holds a run time)."""
    conn = sqlite3.connect(str(db))
    try:
        data = {
            "cc_sessions": _rows(conn, "SELECT * FROM cc_sessions ORDER BY id"),
            "cc_turns": _rows(conn, "SELECT * FROM cc_turns ORDER BY session_id, turn_index"),
            "cc_files": _rows(conn, "SELECT * FROM cc_files ORDER BY session_id, file_path"),
        }
    finally:
        conn.close()
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def read_turns(db: pathlib.Path) -> dict[str, list[dict]]:
    """session id -> its stored turns, in turn_index order."""
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        out: dict[str, list[dict]] = {}
        for sid in [r[0] for r in conn.execute("SELECT id FROM cc_sessions ORDER BY id")]:
            rows = conn.execute(
                "SELECT * FROM cc_turns WHERE session_id=? ORDER BY turn_index", (sid,),
            ).fetchall()
            out[sid] = [dict(r) for r in rows]
        return out
    finally:
        conn.close()


def session_ids(db: pathlib.Path) -> set[str]:
    conn = sqlite3.connect(str(db))
    try:
        return {r[0] for r in conn.execute("SELECT id FROM cc_sessions")}
    finally:
        conn.close()


def run_cli(argv: list[str], capsys) -> tuple[int, str]:
    """Run session-recall-cc in-process; returns (exit code, stdout)."""
    from session_recall.providers.claude_code.cli import main

    capsys.readouterr()
    try:
        main(argv)
        code = 0
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    return code, capsys.readouterr().out


def golden(name: str) -> str:
    return (GOLDEN / name).read_text(encoding="utf-8")


CLI_GOLDEN_CASES = {
    "cli_list.txt": ["list", "--days", "36500", "--limit", "10"],
    "cli_search.txt": ["search", "alphaword", "--days", "36500"],
    "cli_files.txt": ["files", "--days", "36500"],
    "cli_show.txt": ["show", "ft_question"],
    "cli_show_basic.txt": ["show", "ft_basic"],
}
