"""Turn assembly for full-text mode: whole prompts, whole-turn replies, Q&A turns."""
from __future__ import annotations

QA_MARKER = "[question-answer]"
_ASK_TOOL = "AskUserQuestion"


def _blocks(content) -> list[dict]:
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict)]


def _text_of(block: dict) -> str:
    text = block.get("text", "")
    return text if isinstance(text, str) else ""


def user_text(content) -> str:
    """A string prompt whole; a list prompt's text blocks joined by one space."""
    if isinstance(content, str):
        return content
    return " ".join(_text_of(b) for b in _blocks(content) if b.get("type") == "text")


def assistant_texts(content) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [_text_of(b) for b in _blocks(content) if b.get("type") == "text"]


def _answer_text(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(_text_of(b) for b in _blocks(content) if b.get("type") == "text")


def qa_text(questions, answer: str) -> str:
    """The [question-answer] turn text (marker first line)."""
    lines = [QA_MARKER]
    for q in questions if isinstance(questions, list) else []:
        if not isinstance(q, dict):
            continue
        lines.append(f"Q: {q.get('question', '')}")
        opts = q.get("options")
        labels = [str(o.get("label", "")) for o in opts if isinstance(o, dict)] \
            if isinstance(opts, list) else []
        if labels:
            lines.append("Options: " + " | ".join(labels))
    lines.append(f"Answer: {answer}")
    return "\n".join(lines)


class FullTextTurns:
    """Feed user and assistant records in order; read .turns after finish()."""

    def __init__(self) -> None:
        self.turns: list[dict] = []
        self._cur: dict | None = None
        self._asks: dict[str, list] = {}

    def _start(self, user: str, ts: str) -> None:
        self._close()
        self._cur = {"user": user, "ts_user": ts, "ts_asst": None, "texts": []}

    def _close(self) -> None:
        c = self._cur
        if c is None:
            return
        reply = "\n\n".join(c["texts"])
        self.turns.append({
            "user": c["user"], "assistant": reply, "assistant_summary": reply[:300],
            "timestamp": c["ts_user"] if c["ts_asst"] is None else c["ts_asst"],
        })
        self._cur = None

    def user(self, content, ts: str | None) -> None:
        results = [b for b in _blocks(content) if b.get("type") == "tool_result"]
        if not results:
            self._start(user_text(content), ts or "")
            return
        for b in results:
            questions = self._asks.get(b.get("tool_use_id"))
            if questions is not None:
                self._start(qa_text(questions, _answer_text(b.get("content"))), ts or "")

    def assistant(self, content, ts: str | None) -> None:
        for b in _blocks(content):
            if b.get("type") == "tool_use" and b.get("name") == _ASK_TOOL:
                qs = (b.get("input") or {}).get("questions")
                self._asks[b.get("id")] = qs if isinstance(qs, list) else []
        c = self._cur
        if c is None:
            return
        if c["ts_asst"] is None:
            c["ts_asst"] = ts or ""
        c["texts"].extend(assistant_texts(content))

    def finish(self) -> list[dict]:
        self._close()
        return self.turns
