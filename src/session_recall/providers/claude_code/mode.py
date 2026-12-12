"""Opt-in full-text mode switch (read at call time, never at import)."""
from __future__ import annotations

import os

FULL_TEXT_ENV = "SESSION_RECALL_CC_FULL_TEXT"


def full_text_enabled() -> bool:
    """True only when SESSION_RECALL_CC_FULL_TEXT is exactly "1"."""
    return os.environ.get(FULL_TEXT_ENV) == "1"
