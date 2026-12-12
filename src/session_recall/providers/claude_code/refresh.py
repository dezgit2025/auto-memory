"""`index --refresh`: re-parse every log on disk and upsert, never delete."""
from __future__ import annotations

import sqlite3
import sys

from ..file._path_safety import is_under_root
from .coverage import first_uncovered
from .private import precreate_private, secure_index_files
from .upsert import _upsert_session


def _old_user_msgs(conn: sqlite3.Connection, sid: str) -> list[str] | None:
    """The stored user texts of a session in turn order; None if not indexed."""
    if conn.execute("SELECT 1 FROM cc_sessions WHERE id=?", (sid,)).fetchone() is None:
        return None
    rows = conn.execute(
        "SELECT user_msg FROM cc_turns WHERE session_id=? ORDER BY turn_index", (sid,),
    ).fetchall()
    return [r[0] or "" for r in rows]


def _maybe_write(conn: sqlite3.Connection, session: dict, kept: list[str]) -> int:
    """Insert a new session, or replace one only if no old text would be lost."""
    old = _old_user_msgs(conn, session["id"])
    if old is not None:
        new = [t["user"] for t in session["turns"]]
        if first_uncovered(old, new) is not None:
            kept.append(session["id"])
            return 0
    _upsert_session(conn, session)
    return 1


def refresh_index() -> dict:
    """Refresh the index from the logs in the current mode; nothing is deleted."""
    from .detect import CC_PROJECTS_DIR, list_session_files
    from .index import _index_path, _open
    from .reader import parse_session

    precreate_private(_index_path())
    conn = _open()
    secure_index_files(_index_path())
    refreshed = errors = 0
    kept: list[str] = []
    on_disk: set[str] = set()
    try:
        conn.execute("BEGIN")
        for jf in list_session_files():
            if jf.is_symlink() or not is_under_root(jf, CC_PROJECTS_DIR):
                continue
            on_disk.add(jf.stem)
            try:
                session = parse_session(jf)
            except OSError as e:
                print(f"warning: cannot read {jf}: {e}", file=sys.stderr)
                errors += 1
                continue
            if session:
                refreshed += _maybe_write(conn, session, kept)
        ids = {r[0] for r in conn.execute("SELECT id FROM cc_sessions")}
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"refreshed": refreshed, "kept": kept,
            "missing_logs": len(ids - on_disk), "errors": errors}
