"""Builds Claude Code transcript files (JSONL) for tests: the shape usage.py reads."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def _stamp(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def tool(tid: str, name: str, **input) -> dict:
    return {"type": "tool_use", "id": tid, "name": name, "input": input}


def reply(mid, time, model="claude-sonnet-x", inp=0, out=0, cr=0, cc=0, tools=()) -> dict:
    return {"type": "assistant", "timestamp": _stamp(time), "message": {
        "id": mid, "model": model, "role": "assistant",
        "usage": {"input_tokens": inp, "output_tokens": out,
                  "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc},
        "content": [{"type": "text", "text": "ok"}, *tools]}}


def result(tid: str, text: str, error: bool = False, time: datetime | None = None) -> dict:
    entry = {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": [{"type": "text", "text": text}], "is_error": error}]}}
    if time is not None:
        entry["timestamp"] = _stamp(time)
    return entry


def command(time, name: str) -> dict:
    return {"type": "user", "timestamp": _stamp(time), "message": {"role": "user", "content":
            f"<command-message>x</command-message>\n<command-name>{name}</command-name>"}}


def _write(path: Path, sid: str, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for e in entries:
        e = dict(e)
        e.setdefault("sessionId", sid)
        e.setdefault("gitBranch", "main")
        lines.append(json.dumps(e))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_session(root, sid: str, entries: list[dict],
                  subagents: dict[str, tuple[str | None, list[dict]]] = {}) -> Path:
    root = Path(root)
    main = root / f"{sid}.jsonl"
    _write(main, sid, entries)
    for aid, (agent_type, sub) in subagents.items():
        _write(root / sid / "subagents" / f"agent-{aid}.jsonl", sid, sub)
        if agent_type is not None:
            (root / sid / "subagents" / f"agent-{aid}.meta.json").write_text(
                json.dumps({"agentType": agent_type}), encoding="utf-8")
    return main
