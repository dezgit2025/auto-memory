"""Output tiers: cheap by default (cut at 500), whole text only on request."""
from __future__ import annotations

TIER_CHARS = 500


def cap_search_rows(rows: list[dict]) -> list[dict]:
    return [{**r, "user_msg": (r.get("user_msg") or "")[:TIER_CHARS]} for r in rows]


def cap_session_turns(session: dict) -> dict:
    """Cut each turn's user_msg and assistant_msg (assistant_summary stays as stored)."""
    turns = [{**t, "user_msg": (t.get("user_msg") or "")[:TIER_CHARS],
              "assistant_msg": (t.get("assistant_msg") or "")[:TIER_CHARS]}
             for t in session.get("turns", [])]
    return {**session, "turns": turns}
