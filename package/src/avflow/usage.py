"""Read a Claude Code transcript (JSONL) once and keep only counts and names.

Per reply: model and token counts. Per session: which skills and slash commands ran, how often the agent asked the
person a question, and when a ticket was started. Never prompts, replies, tool input or file contents.
Standard library only; every malformed line is skipped, a missing file gives an unreadable, empty scan.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

_TOKEN_KEYS = {"in": "input_tokens", "out": "output_tokens",
               "cr": "cache_read_input_tokens", "cc": "cache_creation_input_tokens"}
_COMMAND = re.compile(r"<command-name>\s*([^<\s]+)\s*</command-name>")


@dataclass
class Reply:
    time: datetime | None
    model: str
    tokens: dict[str, int]


@dataclass
class Scan:
    readable: bool = True
    replies: dict[str, Reply] = field(default_factory=dict)
    starts: list[tuple[datetime, str]] = field(default_factory=list)
    skills: list[tuple[datetime | None, str]] = field(default_factory=list)
    questions: list[datetime | None] = field(default_factory=list)


def clean_name(v, limit: int = 100) -> str:
    """A name taken from a transcript or meta file, made safe for a code-written note: no control characters or line separators
    (a newline could start a forged '[avflow] required' line), no '|' (breaks tables), capped length."""
    return re.sub("[\x00-\x1f\x7f-\x9f\u2028\u2029]", "", str(v)).replace("|", "/")[:limit]


def _time(s) -> datetime | None:
    if not isinstance(s, str):
        return None
    try:
        t = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b["text"] for b in content
                         if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def _user_text(content) -> str:
    return _result_text(content)


def _ticket_id(v) -> str | None:
    try:
        return str(int(v)) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def scan(path: str | Path | None) -> Scan:
    out = Scan()
    if path is None:
        out.readable = False
        return out
    seen_tools: set[str] = set()
    pending: dict[str, tuple[datetime, str]] = {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        out.readable = False
        return out
    with fh:
        try:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    _entry(entry, out, seen_tools, pending)
        except (OSError, ValueError):
            pass
    out.starts.sort(key=lambda s: s[0])
    return out


def _entry(entry: dict, out: Scan, seen: set[str], pending: dict) -> None:
    msg = entry.get("message")
    if not isinstance(msg, dict):
        return
    if entry.get("isSidechain") is True:
        return
    when = _time(entry.get("timestamp"))
    kind = entry.get("type")
    content = msg.get("content")
    if kind == "assistant":
        mid = msg.get("id")
        if isinstance(mid, str):
            u = msg.get("usage")
            u = u if isinstance(u, dict) else {}
            tokens = {k: _int(u.get(v)) for k, v in _TOKEN_KEYS.items()}
            old = out.replies.get(mid)
            if old is None or tokens["out"] > old.tokens["out"]:
                model = msg.get("model")
                out.replies[mid] = Reply(when, clean_name(model) if isinstance(model, str) else "", tokens)
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    _tool_use(b, when, out, seen, pending)
    elif kind == "user":
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    _tool_result(b, out, pending)
        for m in _COMMAND.finditer(_user_text(content)):
            name = clean_name(m.group(1))
            out.skills.append((when, name if name.startswith("/") else "/" + name))


def _tool_use(b: dict, when, out: Scan, seen: set, pending: dict) -> None:
    tid, name = b.get("id"), b.get("name")
    if not isinstance(tid, str) or not isinstance(name, str) or tid in seen:
        return
    seen.add(tid)
    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
    if name == "Skill":
        if isinstance(inp.get("skill"), str):
            out.skills.append((when, clean_name(inp["skill"])))
    elif name == "AskUserQuestion":
        out.questions.append(when)
    elif name.endswith("__start_ticket") and when is not None:
        ticket = _ticket_id(inp.get("ticket_id"))
        if ticket:
            pending[tid] = (when, ticket)


def _tool_result(b: dict, out: Scan, pending: dict) -> None:
    start = pending.pop(b.get("tool_use_id"), None) if isinstance(b.get("tool_use_id"), str) else None
    if start and not b.get("is_error") and "required_checks" in _result_text(b.get("content")):
        out.starts.append(start)


def ticket_at(starts: list[tuple[datetime, str]], t: datetime | None) -> str | None:
    """The ticket of the latest start at or before t."""
    if t is None:
        return None
    found = None
    for when, ticket in starts:
        try:
            if when <= t:
                found = ticket
        except TypeError:  # naive vs aware: ignore
            continue
    return found


# --- linking sessions to a ticket and counting the ticket's part -----------------------------------------------------

def read_log(home: Path) -> list[dict]:
    """usage.log lines that are JSON objects with a time; never raises."""
    out: list[dict] = []
    try:
        with open(Path(home) / "usage.log", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and "time" in e:
                    out.append(e)
    except (OSError, ValueError):
        pass
    return out


def _path(v) -> str | None:
    return v if isinstance(v, str) and v else None


def link_sessions(ticket: str, sessions: dict, log: list[dict], branch: str | None, protected: list[str],
                  started: datetime | None) -> dict[str, dict]:
    from .git_guard import _is_protected
    ticket = str(ticket)
    by_session: dict[str, list[dict]] = {}
    for e in log:
        if isinstance(e, dict) and isinstance(e.get("session"), str):
            by_session.setdefault(e["session"], []).append(e)
    links: dict[str, dict] = {}
    for sid, entry in (sessions.items() if isinstance(sessions, dict) else []):
        if not isinstance(entry, dict):
            continue
        tickets = entry.get("tickets") if isinstance(entry.get("tickets"), list) else []
        if ticket in [str(t) for t in tickets] or (entry.get("ticket") is not None and str(entry["ticket"]) == ticket):
            links[sid] = {"via": "start_ticket", "transcript": _path(entry.get("transcript_path"))}
    if branch and started is not None and not _is_protected(branch, protected or []):
        for sid, lines in by_session.items():
            if sid in links:
                continue
            for e in lines:
                t = _time(e.get("time"))
                if e.get("agent") == "main" and e.get("branch") == branch and t is not None and t >= started:
                    links[sid] = {"via": "branch", "transcript": None}
                    break
    for sid, link in links.items():
        lines = by_session.get(sid, [])
        if link["transcript"] is None:
            for e in lines:  # log order: the last non-null main transcript wins
                if e.get("agent") == "main" and _path(e.get("transcript")):
                    link["transcript"] = e["transcript"]
        subs: list[str] = []
        for e in lines:
            p = _path(e.get("transcript"))
            if e.get("event") == "SubagentStop" and p and p not in subs:
                subs.append(p)
        link["subagents"] = subs
    return links


def subagent_files(main: Path, logged: list[str]) -> list[tuple[str, Path]]:
    main = Path(main)
    paths = sorted((main.with_suffix("") / "subagents").glob("agent-*.jsonl"))
    paths += [Path(p) for p in logged if _path(p)]
    seen: set[str] = set()
    out: list[tuple[str, Path]] = []
    for p in paths:
        try:
            key = str(p.resolve())
        except (OSError, ValueError):
            key = str(p)
        if key in seen:
            continue
        seen.add(key)
        role = "subagent"
        try:
            meta = json.loads(p.with_name(p.stem + ".meta.json").read_text(encoding="utf-8", errors="replace"))
            if isinstance(meta, dict) and isinstance(meta.get("agentType"), str) and meta["agentType"]:
                role = clean_name(meta["agentType"]) or role
        except (OSError, ValueError):
            pass
        out.append((role, p))
    return out


def count(main: Scan, subagents: list[tuple[str, Scan]], log_lines: list[dict], ticket: str,
          started: datetime | None, until: datetime) -> dict:
    ticket = str(ticket)

    def mine(t: datetime | None) -> bool:
        if t is None:
            return False
        try:
            if (started is not None and t < started) or t > until:
                return False
        except TypeError:
            return False
        return ticket_at(main.starts, t) in (None, ticket)

    tokens: dict[str, dict] = {}
    roles: dict[str, set[str]] = {}
    questions = 0
    for role, sc in [("main", main), *subagents]:
        for r in sc.replies.values():
            if mine(r.time):
                k = tokens.setdefault(f"{role}|{r.model}", {"in": 0, "out": 0, "cr": 0, "cc": 0, "replies": 0})
                for key in ("in", "out", "cr", "cc"):
                    k[key] += r.tokens.get(key, 0)
                k["replies"] += 1
        for t, name in sc.skills:
            if mine(t):
                roles.setdefault(name, set()).add(role)
        questions += sum(1 for t in sc.questions if mine(t))
    hits = {"warn": 0, "critical": 0}
    peak = 0
    for e in log_lines:
        if not isinstance(e, dict) or e.get("agent") != "main" or e.get("event") != "UserPromptSubmit":
            continue
        if not mine(_time(e.get("time"))):
            continue
        if e.get("level") in hits:
            hits[e["level"]] += 1
        ctx = e.get("context_tokens")
        if isinstance(ctx, int) and not isinstance(ctx, bool):
            peak = max(peak, ctx)
    return {"tokens": tokens, "skills": {n: ", ".join(sorted(r)) for n, r in roles.items()},
            "questions": questions, "hits": hits, "peak": peak}


# --- the note: totals, carry-forward, rendering -----------------------------------------------------------------------

_FIELDS = ("in", "out", "cr", "cc")


def _num(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def aggregate(per_session: dict[str, dict]) -> dict:
    tokens: dict[str, dict] = {}
    roles: dict[str, set[str]] = {}
    questions = 0
    hits = {"warn": 0, "critical": 0}
    peak = 0
    for e in per_session.values():
        for key, t in (e.get("tokens") or {}).items():
            k = tokens.setdefault(key, {"in": 0, "out": 0, "cr": 0, "cc": 0, "replies": 0})
            for f in (*_FIELDS, "replies"):
                k[f] += _num(t.get(f))
        for name, r in (e.get("skills") or {}).items():
            roles.setdefault(name, set()).update(x.strip() for x in str(r).split(",") if x.strip())
        questions += _num(e.get("questions"))
        for h in hits:
            hits[h] += _num((e.get("hits") or {}).get(h))
        peak = max(peak, _num(e.get("peak")))
    return {"tokens": tokens, "skills": {n: ", ".join(sorted(r)) for n, r in roles.items()},
            "questions": questions, "hits": hits, "peak": peak}


def _valid_entry(e) -> bool:
    return (isinstance(e, dict) and isinstance(e.get("tokens", {}), dict) and isinstance(e.get("skills", {}), dict)
            and isinstance(e.get("hits", {}), dict)
            and all(isinstance(t, dict) for t in e.get("tokens", {}).values()))


def _dedup(sc: Scan, seen: set[str]) -> Scan:
    fresh = {i: r for i, r in sc.replies.items() if i not in seen}
    seen.update(sc.replies)
    return Scan(sc.readable, fresh, sc.starts, sc.skills, sc.questions)


def build(ticket: int, started: datetime | None, until: datetime, branch: str | None, previous: dict | None,
          home: Path, protected: list[str], shared_sessions: bool, version: str) -> dict:
    from . import session_guard
    home = Path(home)
    prev = previous.get("per_session") if isinstance(previous, dict) else None
    prev = {k: v for k, v in prev.items() if isinstance(k, str) and _valid_entry(v)} if isinstance(prev, dict) else {}
    log = read_log(home)
    links = link_sessions(str(ticket), session_guard.load_state(home), log, branch, protected, started)
    per_session: dict[str, dict] = {}
    seen: set[str] = set()
    not_counted = carried = 0
    incomplete = False
    for sid in sorted(links):
        link = links[sid]
        main = link.get("transcript")
        sc = scan(main) if isinstance(main, str) and main else None
        if sc is None or not sc.readable:
            if sid in prev:
                per_session[sid] = prev[sid]
                carried += 1
            else:
                not_counted += 1
            continue
        subs: list[tuple[str, Scan]] = []
        for role, p in subagent_files(Path(main), link.get("subagents") or []):
            s = scan(p)
            if not s.readable:
                incomplete = True
            subs.append((role, s))
        main_scan = _dedup(sc, seen)
        subs = [(role, _dedup(s, seen)) for role, s in subs]
        lines = [e for e in log if isinstance(e, dict) and e.get("session") == sid]
        got = count(main_scan, subs, lines, str(ticket), started, until)
        per_session[sid] = {"via": link["via"], **got}
    for sid, entry in prev.items():
        if sid not in links:
            per_session[sid] = entry
            carried += 1
    total = aggregate(per_session)
    return {"v": 1, "avflow": version, "sessions": len(per_session),
            "linked": {"start_ticket": sum(1 for x in links.values() if x["via"] == "start_ticket"),
                       "branch": sum(1 for x in links.values() if x["via"] == "branch")},
            "not_counted": not_counted, "carried": carried, "incomplete": incomplete or not_counted > 0,
            "shared_sessions": bool(shared_sessions), "tokens": total["tokens"], "skills": total["skills"],
            "questions": total["questions"], "hits": total["hits"], "peak_context": total["peak"],
            "per_session": per_session}


def render(data: dict) -> str:
    from . import risk
    first = risk.USAGE + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    lines = [first, "### avflow — usage for this ticket (counts only)", "",
             "| Role | Model | Input | Output | Cache read | Cache write | Replies |", "|---|---|---|---|---|---|---|"]
    rows = sorted(data.get("tokens", {}).items(), key=lambda kv: -(_num(kv[1].get("in")) + _num(kv[1].get("out"))
                                                                  + _num(kv[1].get("cr")) + _num(kv[1].get("cc"))))
    for key, t in rows:
        role, _, model = key.partition("|")
        lines.append(f"| {role} | {model or '(unknown)'} | {t.get('in', 0)} | {t.get('out', 0)} | {t.get('cr', 0)} "
                     f"| {t.get('cc', 0)} | {t.get('replies', 0)} |")
    lines.append("")
    n = data.get("sessions", 0)
    extra = []
    if data.get("carried"):
        extra.append(f"{data['carried']} carried from the previous note")
    if data.get("not_counted"):
        extra.append(f"{data['not_counted']} not counted (transcript not found)")
    lines.append(f"Sessions: {n}" + (f" ({', '.join(extra)})" if extra else "") + ".")
    if data.get("shared_sessions"):
        lines.append("Sessions may hold other tickets; only this ticket's part is counted.")
    skills = data.get("skills") or {}
    lines.append("Skills: " + (", ".join(f"{clean_name(k)} ({clean_name(v)})" for k, v in sorted(skills.items())) if skills else "none") + ".")
    hits = data.get("hits") or {}
    lines.append(f"Questions to the person: {data.get('questions', 0)}. Context warnings: {hits.get('warn', 0)}, "
                 f"critical: {hits.get('critical', 0)}. Peak context: {data.get('peak_context', 0)} tokens.")
    if data.get("incomplete"):
        lines.append("Incomplete: some transcripts could not be read, so the totals may be low.")
    return "\n".join(lines) + "\n"


class Recorder:
    def __init__(self, home: Path, protected: list[str], one_ticket_per_session: bool, version: str | None = None):
        if version is None:
            from . import __version__ as version
        self.home, self.protected, self.one, self.version = Path(home), protected, one_ticket_per_session, version

    def note(self, ticket: int, started: datetime | None, until: datetime, branch: str | None,
             previous: dict | None) -> str:
        return render(build(ticket, started, until, branch, previous, self.home, self.protected,
                            not self.one, self.version))


def installed_skills(profile: str, manifest: dict | None = None) -> list[str]:
    """Names of the skills and commands the team installs: avflow:<name>, /avflow:<name> and the profile's bare names. Never raises."""
    names: set[str] = set()
    try:
        from . import setup_steps
        names.update(setup_steps.skills_for(profile))
    except Exception:
        pass
    try:
        if manifest is None:
            from . import integrity
            manifest = integrity.shipped_manifest()
        for key in (manifest.get("files") or {}):
            parts = key.split("/")
            if len(parts) == 3 and parts[0] == "skills" and parts[2] == "SKILL.md":
                names.add(f"avflow:{parts[1]}")
            elif len(parts) == 2 and parts[0] == "commands" and parts[1].endswith(".md"):
                names.add(f"/avflow:{parts[1][:-3]}")
    except Exception:
        pass
    return sorted(names)
