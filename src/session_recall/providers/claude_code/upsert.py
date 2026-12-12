"""Write one parsed session into the Claude Code index (replace its rows)."""
from __future__ import annotations

import sqlite3


def _upsert_session(conn: sqlite3.Connection, session: dict) -> None:
    sid = session["id"]
    conn.execute(
        "INSERT OR REPLACE INTO cc_sessions VALUES(?,?,?,?,?,?,?,?,?,?)",
        (sid, session["cwd"], session["repository"], session["branch"],
         session["summary"], session["first_seen"], session["last_seen"],
         session["turns_count"], session["files_count"], session["version"]))
    conn.execute("DELETE FROM cc_turns WHERE session_id=?", (sid,))
    conn.execute("DELETE FROM cc_files WHERE session_id=?", (sid,))
    conn.execute("DELETE FROM cc_search WHERE session_id=?", (sid,))
    for i, turn in enumerate(session.get("turns", [])):
        conn.execute(
            "INSERT OR REPLACE INTO cc_turns VALUES(?,?,?,?,?,?)",
            (sid, i, turn["user"], turn["assistant"], turn["timestamp"],
             turn["assistant_summary"]),
        )
        conn.execute(
            "INSERT INTO cc_search(session_id, user_msg, assistant_msg,"
            " summary, assistant_summary) VALUES(?,?,?,?,?)",
            (sid, turn["user"], turn["assistant"], session["summary"],
             turn["assistant_summary"]),
        )
    for f in session.get("files", []):
        conn.execute("INSERT OR IGNORE INTO cc_files VALUES(?,?,?)",
                     (sid, f["file_path"], f["tool_name"]))
