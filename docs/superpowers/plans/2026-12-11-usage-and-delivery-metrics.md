# Usage and delivery metrics per ticket — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a ticket is submitted for review, avflow counts the tokens, skills, questions and monitor alerts of the sessions that worked on it and writes them as a private `[avflow] usage` note; `avflow report` adds a *Delivery* section (lead time, round trips, plan stops) and a *Usage (for tuning)* section built from those notes.

**Architecture:** The hooks only record facts: the monitor adds `transcript` and `branch` to its `usage.log` lines, the session guard keeps `transcript_path` and every started ticket in `sessions.json` for 60 days. A new module `usage.py` (standard library) links sessions to a ticket, reads their transcripts (main and subagents) within the ticket's time window, totals them and renders the note. `tickets/core.py` calls it after `submit_for_review` changed the status and never lets it fail the submit. `report.py` parses the notes (`risk.USAGE`) next to the status journals it already fetches.

**Tech Stack:** Python 3, pytest, Claude Code JSONL transcripts, Redmine journals (via the existing adapter and `tests/fake_redmine.py`).

**Spec:** `docs/design/usage-metrics-and-gate-files.md` — Part 1 (approved by the PM, Dec 10, 2026; approach A). Read it with this plan.

**Prerequisite:** the gate plan (`2026-12-11-ci-gate-files.md`) is done on the same branch; it committed the design and this plan.

## Global Constraints

- Branch `usage-metrics-gate` (check before every commit; never `main`). Do not add `package/uv.lock` or `.DS_Store`. No version bump; CHANGELOG under `## 3.2.0 — unreleased` (created by the gate plan).
- Note format `v: 1` is fixed by this plan; first line `risk.MARKER + " usage "` + JSON (`"[avflow] usage {…}"`), parsed like `[avflow] required`.
- The note is **private** and written by code only (`adapter.add_private_note`), never by an agent tool; no MR notes. Only counts and names (model, role / subagent type, skill name, session id) — no prompt or transcript content, no file paths.
- `submit_for_review` never fails or blocks because of usage: any exception → no note, result `"usage": "not recorded: <reason>"`.
- Hooks: allow and exit 0 on unexpected input; no new process and no extra file read in the monitor (the branch comes from the tail pass it already does).
- `sessions.json` keeps entries **60 days** (`KEEP_DAYS = 60`); its format only gains keys (`tickets`, `transcript_path`); old entries (only `ticket`, `time`) still load. Old `usage.log` lines (no `transcript`) still load.
- Count each assistant `message.id` once. Role = `main` for the session transcript, the subagent's `.meta.json` `agentType`, else `subagent`.
- Only the ticket's part of a session counts: replies between the ticket's start (created_on of the first private `[avflow] required` note with stage `start`) and the submit, and not after a *successful* `start_ticket` of another ticket in that session.
- Branch linking uses the MR's source branch (glab), the current branch as fallback, never a branch matching `[workflow] protected_branches`.
- Transcript paths come from the hooks (`sessions.json`, `usage.log`), never from Claude Code's folder layout — except subagent transcripts, which live in `<main transcript without .jsonl>/subagents/` (verified layout) and are also taken from `usage.log` SubagentStop lines.
- Cross-platform: `pathlib` only; open files as UTF-8 with `errors="replace"`; timestamps parsed with `Z` → `+00:00`.
- Generic: nothing project-specific in the note or the report. Per project, never per person.
- New module `usage.py` goes into the static name check list (`tests/test_update.py::test_every_setup_step_name_resolves`).
- Tests: `cd package && python3 -m pytest -q` green after every task.

## Review Focus

- **A refused or blocked `start_ticket` for another ticket in the middle of a session** (the session guard blocks it, but the `tool_use` is still in the transcript): the session keeps counting for the current ticket — only a start whose `tool_result` is not an error and contains `required_checks` switches tickets (Task 4 test `test_a_refused_start_of_another_ticket_does_not_switch`).
- **The same `message.id` on several lines with different `output_tokens`** (streamed reply): counted once, with the largest values (Task 4 test `test_repeated_message_ids_count_once_with_the_largest_usage`).
- **Truncated last line, non-JSON lines, entries without `timestamp`, a missing or unreadable file**: skipped; a missing transcript makes the note `"incomplete": true` and the session "not counted" (Task 4 `test_scan_skips_bad_lines`, Task 6 `test_linked_session_without_transcript_is_not_counted`).
- **Re-submit after Claude Code cleaned up an old transcript (30 days)**: that session keeps its numbers from the previous note (Task 6 `test_resubmit_carries_forward_sessions_that_are_gone`).
- **Sessions on `develop` (a protected branch)**: never linked by branch, even when active after the start (Task 5 `test_protected_branch_never_links`).

---

### Task 1: The usage note marker in `risk.py`

**Files:**
- Modify: `package/src/avflow/risk.py` (next to `REQUIRED`, `marker_fields`, `required_from_notes`)
- Test: `package/tests/test_risk.py`

**Interfaces:**
- Produces:
  - `USAGE = MARKER + " usage "`
  - `usage_from_notes(private_notes: list[str]) -> dict | None` — the JSON of the **latest** note whose first line starts with `USAGE` and parses to a dict with `"v"`; `None` when none.
  - `marker_fields()` ignores `USAGE` lines (a skill or session name in the JSON must never read as `risk-area=` / `hotspot=`).

- [ ] **Step 1: Write the failing tests**

```python
def test_usage_from_notes_takes_the_latest_valid_note():
    old = risk.USAGE + json.dumps({"v": 1, "sessions": 1}) + "\n### table"
    new = risk.USAGE + json.dumps({"v": 1, "sessions": 2})
    assert risk.usage_from_notes([old, "plain", risk.USAGE + "{broken", new])["sessions"] == 2
    assert risk.usage_from_notes([risk.USAGE + "[1, 2]"]) is None and risk.usage_from_notes([]) is None

def test_usage_lines_are_not_marker_fields():
    note = risk.USAGE + json.dumps({"v": 1, "skills": {"x risk-area=Payments": "main", "hotspot=src/a.cs": "main"}})
    assert risk.marker_fields([note]) == {"risk_areas": []}

def test_usage_notes_do_not_count_as_required_stages():
    assert risk.required_from_notes([risk.USAGE + json.dumps({"v": 1})])["stages"] == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_risk.py -q -k usage`
Expected: FAIL — no attribute `USAGE`.

- [ ] **Step 3: Implement** the constant, the parser and the `marker_fields` skip.

- [ ] **Step 4: Run the suite** — `cd package && python3 -m pytest -q` → all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/risk.py package/tests/test_risk.py
git commit -m "risk: the [avflow] usage note marker and parser"
```

---

### Task 2: The monitor logs the transcript and the branch

**Files:**
- Modify: `package/src/avflow/monitor.py` — `last_usage`, new `tail_facts`, `handle`
- Test: `package/tests/test_monitor.py`

**Interfaces:**
- Produces:
  - `tail_facts(transcript: str | None) -> dict` — `{"tokens": int | None, "model": str | None, "branch": str | None}` from the same tail read as today: tokens/model of the latest reply with `usage`, `branch` = `gitBranch` of the latest entry that has one. Missing/unreadable → all `None`.
  - `last_usage(transcript)` stays, returning `(facts["tokens"], facts["model"])`.
  - `usage.log` main-agent lines gain `"transcript": payload.get("transcript_path")` and `"branch"`; `SubagentStop` lines gain `"transcript": payload.get("agent_transcript_path")`. Existing fields unchanged.

- [ ] **Step 1: Write the failing tests** (extend the `transcript()` helper with an optional `branch=` that adds `"gitBranch"` to each entry)

```python
def test_tail_facts_reads_the_branch_of_the_latest_entry(tmp_path):
    t = transcript(tmp_path / "t.jsonl", (100, 0, 0), branch="feature/12-pause")
    assert monitor.tail_facts(t) == {"tokens": 100, "model": "claude-opus-x", "branch": "feature/12-pause"}
    assert monitor.tail_facts(None) == {"tokens": None, "model": None, "branch": None}

def test_main_lines_carry_transcript_and_branch(tmp_path):
    t = transcript(tmp_path / "t.jsonl", (1000, 0, 0), branch="feature/12-pause")
    monitor.handle({"hook_event_name": "Stop", "session_id": "s1", "transcript_path": t}, MonitorConfig(), tmp_path, NOW)
    e = json.loads((tmp_path / "usage.log").read_text().splitlines()[-1])
    assert e["transcript"] == t and e["branch"] == "feature/12-pause"

def test_subagent_stop_carries_its_transcript(tmp_path):
    t = transcript(tmp_path / "a.jsonl", (10, 0, 0))
    monitor.handle({"hook_event_name": "SubagentStop", "session_id": "s1", "agent_type": "avflow-reviewer",
                    "agent_transcript_path": t}, MonitorConfig(), tmp_path, NOW)
    assert json.loads((tmp_path / "usage.log").read_text().splitlines()[-1])["transcript"] == t

def test_missing_transcript_still_logs_and_allows(tmp_path):
    code, out = monitor.handle({"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                                "transcript_path": str(tmp_path / "gone.jsonl")}, MonitorConfig(), tmp_path, NOW)
    e = json.loads((tmp_path / "usage.log").read_text().splitlines()[-1])
    assert (code, out) == (0, None) and e["branch"] is None and e["transcript"].endswith("gone.jsonl")
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_monitor.py -q` → the new tests FAIL.

- [ ] **Step 3: Implement** `tail_facts` (one reversed pass over the tail lines: stop when both the latest `usage` and the latest `gitBranch` are known) and the two log fields.

- [ ] **Step 4: Run the suite** — all pass (`summary()` ignores unknown fields).

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/monitor.py package/tests/test_monitor.py
git commit -m "monitor: log the transcript path and the git branch"
```

---

### Task 3: The session guard remembers every started ticket for 60 days

**Files:**
- Modify: `package/src/avflow/session_guard.py` — `KEEP_DAYS`, `_record`, `check_ticket`, `handle`, docstring
- Test: `package/tests/test_session_guard.py`

**Interfaces:**
- Produces:
  - `KEEP_DAYS = 60`
  - `load_state(home: Path) -> dict` — public name for `_state` (used by `usage.py`)
  - entry format: `{"ticket": "12", "time": iso, "tickets": ["11", "12"], "transcript_path": str | None}` — `ticket` stays the latest (the guard reads only it); `tickets` appends each successfully started ticket once; an old entry without `tickets` is read as `[ticket]`.
  - `PostToolUse` of `start_ticket` records **whatever** `one_ticket_per_session` is; only the `PreToolUse` block depends on it.

- [ ] **Step 1: Write the failing tests**

Uses the file's existing `pre(tool, tool_input, session)`, `post(tool, tool_input, response, session)`, `START`, `OK_RESPONSE`; add `NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)`.

```python
def test_start_is_recorded_with_transcript_and_all_tickets(tmp_path):
    off = GuardsConfig(one_ticket_per_session=False)
    for t in (11, 12):
        p = {**post(START, {"ticket_id": t}, OK_RESPONSE), "transcript_path": "/x/s1.jsonl"}
        assert sg.handle(p, off, tmp_path, NOW) == (0, None)
    e = sg.load_state(tmp_path)["s1"]
    assert e["ticket"] == "12" and e["tickets"] == ["11", "12"] and e["transcript_path"] == "/x/s1.jsonl"

def test_sessions_are_kept_for_60_days(tmp_path, cfg):
    sg.handle(post(START, {"ticket_id": 12}, OK_RESPONSE), cfg, tmp_path, NOW - timedelta(days=59))
    sg.handle(post(START, {"ticket_id": 13}, OK_RESPONSE, session="s2"), cfg, tmp_path, NOW)
    assert "s1" in sg.load_state(tmp_path)

def test_old_entries_without_tickets_still_guard(tmp_path, cfg):
    (tmp_path / "sessions.json").write_text(json.dumps({"s1": {"ticket": "12", "time": NOW.isoformat()}}))
    assert sg.handle(pre(START, {"ticket_id": 13}), cfg, tmp_path, NOW)[0] == 2
```
Adjust `test_old_sessions_are_forgotten` to use `timedelta(days=61)`.

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_session_guard.py -q`.

- [ ] **Step 3: Implement** (`handle` routes `start_ticket` to `check_ticket` always; `check_ticket` returns a block reason only when `cfg.one_ticket_per_session`).

- [ ] **Step 4: Run the suite** — all pass (`test_rule_can_be_turned_off` still allows).

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/session_guard.py package/tests/test_session_guard.py
git commit -m "session guard: keep started tickets and the transcript path for 60 days"
```

---

### Task 4: `usage.py` — read a transcript once

**Files:**
- Create: `package/src/avflow/usage.py`
- Create: `package/tests/fake_transcript.py` (fixture builder)
- Create: `package/tests/test_usage.py`
- Modify: `package/tests/test_update.py` — add `usage` to the static name check's import and module tuple

**Interfaces:**
- Produces (in `usage.py`):
  - `@dataclass Reply: time: datetime | None; model: str; tokens: dict[str, int]` — keys `in`, `out`, `cr`, `cc` (from `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`)
  - `@dataclass Scan: readable: bool; replies: dict[str, Reply]; starts: list[tuple[datetime, str]]; skills: list[tuple[datetime | None, str]]; questions: list[datetime | None]`
  - `scan(path: str | Path | None) -> Scan` — streams the file line by line. Replies keyed by `message.id`, keeping the line with the largest `output_tokens`. `tool_use` blocks deduplicated by their `id`: `Skill` → `input.skill`; `AskUserQuestion` → a question; a name ending in `__start_ticket` → a start, recorded only if its `tool_result` (matched by `tool_use_id`) is not `is_error` and its text contains `required_checks`. Slash commands: user entries whose text contains `<command-name>/name</command-name>` add skill `/name`. Missing / unreadable file → `Scan(readable=False, …empty)`.
  - `ticket_at(starts: list[tuple[datetime, str]], t: datetime | None) -> str | None` — the ticket of the latest start at or before `t`.
- `fake_transcript.py`: `reply(mid, time, model="claude-sonnet-x", inp=0, out=0, cr=0, cc=0, tools=()) -> dict`, `tool(tid, name, **input) -> dict`, `result(tid, text, error=False) -> dict` (user entry with a `tool_result`), `command(time, name) -> dict`, `write_session(root, sid, entries, subagents: dict[str, tuple[str | None, list[dict]]] = {}) -> Path` — writes `<root>/<sid>.jsonl` and `<root>/<sid>/subagents/agent-<id>.jsonl` plus `agent-<id>.meta.json` (`{"agentType": …}`, omitted when `None`). Entries carry `sessionId`, `timestamp`, `gitBranch`.

- [ ] **Step 1: Write the failing tests**

```python
T0 = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)
def at(m): return T0 + timedelta(minutes=m)

def test_repeated_message_ids_count_once_with_the_largest_usage(tmp_path):
    p = write_session(tmp_path, "s1", [reply("m1", at(1), inp=10, out=5), reply("m1", at(1), inp=10, out=40),
                                       reply("m2", at(2), inp=20, out=1, cr=100, cc=7)])
    s = usage.scan(p)
    assert set(s.replies) == {"m1", "m2"} and s.replies["m1"].tokens == {"in": 10, "out": 40, "cr": 0, "cc": 0}

def test_scan_skips_bad_lines(tmp_path):
    p = write_session(tmp_path, "s1", [reply("m1", at(1), inp=1)])
    p.write_text(p.read_text() + "not json\n{\"type\": \"assistant\", \"message\": {\"id\": \"m2\"\n", encoding="utf-8")
    s = usage.scan(p)
    assert s.readable and list(s.replies) == ["m1"]
    assert usage.scan(tmp_path / "gone.jsonl").readable is False

def test_skills_questions_and_commands(tmp_path):
    p = write_session(tmp_path, "s1", [
        command(at(0), "/avflow:next-ticket"),
        reply("m1", at(1), tools=[tool("t1", "Skill", skill="avflow:workflow"), tool("t2", "AskUserQuestion", questions=[])]),
        reply("m1", at(1), tools=[tool("t1", "Skill", skill="avflow:workflow")])])
    s = usage.scan(p)
    assert [n for _, n in s.skills] == ["/avflow:next-ticket", "avflow:workflow"] and len(s.questions) == 1

def test_a_refused_start_of_another_ticket_does_not_switch(tmp_path):
    p = write_session(tmp_path, "s1", [
        reply("m1", at(1), tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)]),
        result("a", '{"required_checks": []}'),
        reply("m2", at(5), tools=[tool("b", "mcp__avflow-tickets__start_ticket", ticket_id=13)]),
        result("b", "BLOCKED by avflow: This session is working on #12", error=True)])
    s = usage.scan(p)
    assert s.starts == [(at(1), "12")] and usage.ticket_at(s.starts, at(9)) == "12" and usage.ticket_at(s.starts, at(0)) is None
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_usage.py -q` → `ModuleNotFoundError: avflow.usage`.

- [ ] **Step 3: Implement** `Reply`, `Scan`, `scan`, `ticket_at`, `_time(s) -> datetime | None`; add `usage` to `test_update.py`'s list.

- [ ] **Step 4: Run the suite** — all pass, including `test_every_setup_step_name_resolves`.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/usage.py package/tests/fake_transcript.py package/tests/test_usage.py package/tests/test_update.py
git commit -m "usage: read Claude Code transcripts (counts only)"
```

---

### Task 5: `usage.py` — link sessions to a ticket and count the ticket's part

**Files:**
- Modify: `package/src/avflow/usage.py`
- Test: `package/tests/test_usage.py`

**Interfaces:**
- Consumes: `scan`, `ticket_at` (Task 4); `session_guard.load_state` (Task 3); `usage.log` fields (Task 2); `git_guard._is_protected(branch, protected)` for the branch test.
- Produces:
  - `read_log(home: Path) -> list[dict]` — `usage.log` lines that parse to dicts with a `time`; others skipped.
  - `link_sessions(ticket: str, sessions: dict, log: list[dict], branch: str | None, protected: list[str], started: datetime | None) -> dict[str, dict]` — `{session_id: {"via": "start_ticket" | "branch", "transcript": str | None, "subagents": list[str]}}`. `start_ticket` when `ticket` is in the entry's `tickets` (or `ticket`); else `branch` when `branch` is set, not protected, `started` is set, and the session has a main-agent log line with that `branch` and `time >= started`. `transcript` = the entry's `transcript_path`, else the latest non-null `transcript` of the session's main log lines; `subagents` = `transcript` of its `SubagentStop` lines.
  - `subagent_files(main: Path, logged: list[str]) -> list[tuple[str, Path]]` — `(role, path)` for `<main.with_suffix("")>/subagents/agent-*.jsonl` plus `logged`, deduplicated by resolved path; role from the sibling `agent-<id>.meta.json` `agentType`, else `"subagent"`.
  - `count(main: Scan, subagents: list[tuple[str, Scan]], log_lines: list[dict], ticket: str, started: datetime | None, until: datetime) -> dict` — `{"tokens": {"role|model": {"in", "out", "cr", "cc", "replies"}}, "skills": {name: roles}, "questions": int, "hits": {"warn": int, "critical": int}, "peak": int}`. A dated item counts when `started <= time <= until` (no lower bound when `started` is `None`) and `ticket_at(main.starts, time) in (None, ticket)`; undated items never count. `skills` value: the roles it ran in, sorted, joined with `", "`. `hits` / `peak` from the session's `UserPromptSubmit` main lines under the same rule.

- [ ] **Step 1: Write the failing tests**

```python
def test_start_ticket_sessions_link_with_their_transcript():
    sessions = {"s1": {"ticket": "13", "tickets": ["12", "13"], "time": "…", "transcript_path": "/t/s1.jsonl"},
                "s2": {"ticket": "12", "time": "…"}}                                   # old entry, no transcript
    log = [{"time": at(3).isoformat(), "session": "s2", "agent": "main", "event": "Stop", "transcript": "/t/s2.jsonl"}]
    links = usage.link_sessions("12", sessions, log, None, [], at(0))
    assert links["s1"]["via"] == "start_ticket" and links["s1"]["transcript"] == "/t/s1.jsonl"
    assert links["s2"]["transcript"] == "/t/s2.jsonl"

def test_branch_links_only_after_the_start():
    log = [{"time": at(-5).isoformat(), "session": "old", "agent": "main", "branch": "feature/12", "transcript": "a"},
           {"time": at(5).isoformat(), "session": "new", "agent": "main", "branch": "feature/12", "transcript": "b"}]
    assert list(usage.link_sessions("12", {}, log, "feature/12", ["develop"], at(0))) == ["new"]

def test_protected_branch_never_links():
    log = [{"time": at(5).isoformat(), "session": "s", "agent": "main", "branch": "develop", "transcript": "b"}]
    assert usage.link_sessions("12", {}, log, "develop", ["main", "develop", "release/*"], at(0)) == {}

def test_subagent_role_comes_from_meta(tmp_path):
    p = write_session(tmp_path, "s1", [], subagents={"a1": ("avflow-reviewer", []), "a2": (None, [])})
    assert sorted(r for r, _ in usage.subagent_files(p, [])) == ["avflow-reviewer", "subagent"]

def test_count_keeps_only_the_tickets_part(tmp_path):
    main = usage.scan(write_session(tmp_path, "s1", [
        reply("m0", at(-1), inp=999),                                                      # before the start
        reply("m1", at(1), inp=10, out=2, tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)]),
        result("a", '{"required_checks": []}'),
        reply("m2", at(2), inp=5, out=1, tools=[tool("k", "Skill", skill="avflow:workflow")]),
        reply("m3", at(3), tools=[tool("b", "mcp__avflow-tickets__start_ticket", ticket_id=13)]),
        result("b", '{"required_checks": []}'),
        reply("m4", at(4), inp=777)]))                                                     # ticket 13's part
    sub = usage.scan(write_session(tmp_path, "s9", [reply("r1", at(2), model="claude-opus-x", inp=3, out=3)]))
    log = [{"time": at(2).isoformat(), "event": "UserPromptSubmit", "agent": "main", "level": "warn", "context_tokens": 160000}]
    c = usage.count(main, [("avflow-reviewer", sub)], log, "12", at(0), at(10))
    assert c["tokens"]["main|claude-sonnet-x"] == {"in": 15, "out": 3, "cr": 0, "cc": 0, "replies": 2}   # m1, m2 (m3 starts #13)
    assert c["tokens"]["avflow-reviewer|claude-opus-x"]["replies"] == 1
    assert c["skills"] == {"avflow:workflow": "main"} and c["hits"] == {"warn": 1, "critical": 0} and c["peak"] == 160000
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_usage.py -q`.

- [ ] **Step 3: Implement** `read_log`, `link_sessions`, `subagent_files`, `count`.

- [ ] **Step 4: Run the suite** — all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/usage.py package/tests/test_usage.py
git commit -m "usage: link sessions to a ticket and count only the ticket's part"
```

---

### Task 6: `usage.py` — the note (totals, carry-forward, rendering)

**Files:**
- Modify: `package/src/avflow/usage.py`
- Test: `package/tests/test_usage.py`

**Interfaces:**
- Consumes: Tasks 4–5; `risk.USAGE` (Task 1); `avflow.__version__`.
- Produces:
  - `aggregate(per_session: dict[str, dict]) -> dict` — sums `tokens` per key and field, merges `skills` (roles unioned), sums `questions` and `hits`, `peak` = max.
  - `build(ticket: int, started: datetime | None, until: datetime, branch: str | None, previous: dict | None, home: Path, protected: list[str], shared_sessions: bool, version: str) -> dict` — the note JSON (exact keys, `v: 1`):
    `{"v": 1, "avflow": version, "sessions": n, "linked": {"start_ticket": a, "branch": b}, "not_counted": k, "carried": c, "incomplete": bool, "shared_sessions": bool, "tokens": …, "skills": …, "questions": …, "hits": …, "peak_context": …, "per_session": {sid: {"via", "tokens", "skills", "questions", "hits", "peak"}}}`.
    A linked session whose main transcript is unreadable is "not counted" (`incomplete: true`), unless `previous["per_session"]` has it — then its previous entry is kept and counted in `carried`. A session in `previous["per_session"]` that is no longer linked (e.g. `sessions.json` expired) is also carried. Totals are `aggregate(per_session)`; `sessions = len(per_session)`.
  - `render(data: dict) -> str` — line 1 `risk.USAGE + json.dumps(data, ensure_ascii=False, separators=(",", ":"))`; then `### avflow — usage for this ticket (counts only)`, the table `| Role | Model | Input | Output | Cache read | Cache write | Replies |` (one row per `tokens` key, largest first), and lines for sessions (with "not counted" / "carried from the previous note"), skills, questions, warning / critical hits, peak context; when `shared_sessions`, a line saying sessions may hold other tickets (only this ticket's part is counted).
  - `class Recorder: __init__(self, home: Path, protected: list[str], one_ticket_per_session: bool, version: str = __version__)`; `note(self, ticket: int, started: datetime | None, until: datetime, branch: str | None, previous: dict | None) -> str` = `render(build(..., shared_sessions=not one_ticket_per_session, ...))`.

- [ ] **Step 1: Write the failing tests**

Fixture `home(tmp_path)`: `write_session(tmp_path / "projects", "s1", [user entry "hi there" at `at(0)`, `reply("m1", at(1), inp=10, out=2, tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)])`, `result("a", '{"required_checks": []}')`])`; `sessions.json` = `{"s1": {"ticket": "12", "tickets": ["12"], "time": at(1).isoformat(), "transcript_path": <that path>}}`; `usage.log` = one `UserPromptSubmit` main line for `s1` at `at(2)`, level `ok`, no `branch`. Returns `tmp_path`.

```python
def test_note_round_trips_through_the_parser(home):
    text = usage.Recorder(home, ["develop"], True, "3.2.0").note(12, at(0), at(60), "feature/12", None)
    d = risk.usage_from_notes([text])
    assert d["v"] == 1 and d["avflow"] == "3.2.0" and d["sessions"] == 1 and d["linked"] == {"start_ticket": 1, "branch": 0}
    assert d["incomplete"] is False and d["shared_sessions"] is False and "main|claude-sonnet-x" in d["tokens"]
    assert text.splitlines()[1] == "### avflow — usage for this ticket (counts only)"

def test_linked_session_without_transcript_is_not_counted(home):
    (home / "sessions.json").write_text(json.dumps({"s1": {"ticket": "12", "time": at(0).isoformat(),
                                                           "transcript_path": str(home / "gone.jsonl")}}))
    d = usage.build(12, at(0), at(60), None, None, home, [], True, "3.2.0")
    assert d["not_counted"] == 1 and d["incomplete"] is True and d["shared_sessions"] is True and d["per_session"] == {}

def test_resubmit_carries_forward_sessions_that_are_gone(home):
    prev = {"v": 1, "per_session": {"old": {"via": "branch", "tokens": {"main|m": {"in": 5, "out": 1, "cr": 0, "cc": 0, "replies": 1}},
                                            "skills": {}, "questions": 0, "hits": {"warn": 0, "critical": 0}, "peak": 0}}}
    d = usage.build(12, at(0), at(60), None, prev, home, [], False, "3.2.0")
    assert "old" in d["per_session"] and d["carried"] == 1 and d["tokens"]["main|m"]["in"] == 5

def test_note_holds_no_paths_or_content(home):
    text = usage.Recorder(home, [], True, "3.2.0").note(12, at(0), at(60), None, None)
    assert str(home) not in text and "hi there" not in text        # the fixture's user message text
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_usage.py -q`.

- [ ] **Step 3: Implement** `aggregate`, `build`, `render`, `Recorder`.

- [ ] **Step 4: Run the suite** — all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/usage.py package/tests/test_usage.py
git commit -m "usage: the [avflow] usage note with per-session carry-forward"
```

---

### Task 7: `submit_for_review` writes the usage note

**Files:**
- Modify: `package/src/avflow/tickets/adapters/base.py` (protocol), `package/src/avflow/tickets/adapters/redmine.py` — `avflow_journals`; `avflow_notes` built on it
- Modify: `package/src/avflow/tickets/repo.py` — `mr_source`, `current_branch` (refactor `mr_target` onto a shared `_mr(url) -> dict | None`)
- Modify: `package/src/avflow/tickets/core.py` — `TicketTools.__init__(…, usage=None)`, `submit_for_review`, new `_record_usage`
- Modify: `package/src/avflow/tickets/server.py` — `make_tools` passes `usage.Recorder(HOME, cfg.workflow.protected_branches, cfg.guards.one_ticket_per_session)`; the `submit_for_review` description adds "and records a private usage note (counts only)"
- Modify: `package/tests/fake_redmine.py` (journals get `"created_on": self.now`, attribute `now = "2026-12-11T09:00:00Z"`), `package/tests/fake_repo.py` (`source="feature/12-pause"`, `branch="feature/12-pause"` → `mr_source`, `current_branch`)
- Test: `package/tests/test_usage_note.py` (new), `package/tests/test_repo.py`

**Interfaces:**
- Consumes: `Recorder.note` (Task 6), `risk.USAGE` / `usage_from_notes` (Task 1).
- Produces:
  - `Adapter.avflow_journals(ticket_id: int) -> list[dict]` — `[{"notes": str, "created_on": str}]`, private notes containing the marker, oldest first.
  - `GitRepo.mr_source(url: str) -> str | None` (`source_branch` of the MR via glab); `GitRepo.current_branch() -> str | None` (`git rev-parse --abbrev-ref HEAD`; `None` on error or `HEAD`).
  - `TicketTools._record_usage(ticket_id: int, url: str) -> str` — `"recorded"` or `"not recorded: <reason>"`; catches **every** `Exception`. Inputs: `started` = `created_on` of the first journal whose first line is a `REQUIRED` note with `"stage": "start"`; `previous` = `risk.usage_from_notes(notes)`; `branch` = `repo.mr_source(url) or repo.current_branch()`; `until` = now (UTC).
  - `submit_for_review` result gains `"usage"` only when `self.usage` is set; the note is added **after** `set_status` succeeded, via `self.a.add_private_note`.

- [ ] **Step 1: Write the failing tests**

Helper in `test_usage_note.py`: `MR = "https://gitlab.com/enclave/x/-/merge_requests/87"`; `make_reviewed(tmp_path, usage=None, extra_notes=()) -> (TicketTools, FakeRedmine)` — `issue(1, status="In progress")` whose journals are private notes: `risk.required_line("start", {}, [])` with `created_on "2026-12-11T09:00:00Z"`, `risk.required_line("review", {}, [])` at `10:00`, then each of `extra_notes` at `10:30`; tools built like `test_tickets.make` with `repo=FakeRepo(files=["src/a.py"])` and `usage=usage`.

```python
class StubRecorder:
    def __init__(self, fail=None): self.fail, self.calls = fail, []
    def note(self, ticket, started, until, branch, previous):
        self.calls.append((ticket, started, branch, previous))
        if self.fail: raise self.fail
        return risk.USAGE + '{"v": 1}\n### avflow — usage for this ticket (counts only)'

def test_submit_writes_a_private_usage_note_after_the_status(tmp_path):
    rec = StubRecorder()
    t, fake = make_reviewed(tmp_path, usage=rec)          # ticket 1 started + review_requirements done (existing helpers)
    r = t.submit_for_review(1, MR)
    j = fake.issues[1]["journals"]
    assert r["usage"] == "recorded" and j[-1]["notes"].startswith(risk.USAGE) and j[-1]["private_notes"] is True
    assert fake.issues[1]["status"]["name"] == "In review"
    assert rec.calls[0][1] == datetime(2026, 12, 11, 9, tzinfo=timezone.utc) and rec.calls[0][2] == "feature/12-pause"

def test_usage_failure_never_blocks_the_submit(tmp_path):
    t, fake = make_reviewed(tmp_path, usage=StubRecorder(fail=OSError("disk")))
    r = t.submit_for_review(1, MR)
    assert r["status"] == "In review" and r["usage"] == "not recorded: disk"
    assert not any(x["notes"].startswith(risk.USAGE) for x in fake.issues[1]["journals"])

def test_resubmit_passes_the_previous_note(tmp_path):
    rec = StubRecorder()
    t, fake = make_reviewed(tmp_path, usage=rec, extra_notes=[risk.USAGE + '{"v": 1, "sessions": 4}'])
    t.submit_for_review(1, MR)
    assert rec.calls[0][3]["sessions"] == 4

def test_agent_cannot_forge_a_usage_note(tmp_path):
    t, _ = make_reviewed(tmp_path)
    with pytest.raises(ToolError):
        t.add_private_note(1, risk.USAGE + '{"v": 1}')

def test_no_recorder_no_usage_key(tmp_path):
    t, _ = make_reviewed(tmp_path)
    assert "usage" not in t.submit_for_review(1, MR)
```
In `test_repo.py`: `test_mr_source_and_current_branch` — fake runner returns `{"target_branch": "develop", "source_branch": "feature/12"}` for the glab call and `feature/12\n` for `git rev-parse --abbrev-ref HEAD`; a failing runner gives `None` for both.

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_usage_note.py tests/test_repo.py -q`.

- [ ] **Step 3: Implement** the adapter method, the repo methods, the fakes, `_record_usage`, the `submit_for_review` call and `make_tools`.

- [ ] **Step 4: Run the suite** — all pass (existing submit tests use no recorder).

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/tickets package/tests/fake_redmine.py package/tests/fake_repo.py package/tests/test_usage_note.py package/tests/test_repo.py
git commit -m "submit_for_review: write a private [avflow] usage note, never blocking"
```

---

### Task 8: `avflow report` — Delivery section

**Files:**
- Modify: `package/src/avflow/report.py` — new `delivery()`, `delivery_section()`; `build_report()` adds the section after *Reopened*
- Test: `package/tests/test_pm_tools.py`

**Interfaces:**
- Consumes: `journals` and `statuses` already fetched in `build_report`; `cfg.status_in_progress`, `status_in_review`, `status_ready_for_test`; `risk.REQUIRED`.
- Produces:
  - `delivery(journals_by_issue: dict[int, list[dict]], statuses: list[dict], cfg, since: datetime) -> dict` — `{"tickets": [ids], "to_review": {id: hours}, "to_test": {id: hours}, "round_trips": {id: n}, "plan_stops": {id: n}}`. A ticket is in when a status change to In review or Ready for test has `created_on >= since`. Hours from the **first** change to In progress to the **first** In review / Ready for test (status names compared case-insensitively via the id → name map). Round trips: changes In review → In progress. Plan stops: private notes starting with `risk.REQUIRED` with stage `plan` whose text contains `Decision: STOP`. Tickets with none are left out of `round_trips` / `plan_stops`.
  - `delivery_section(d: dict, reopened: list[int]) -> list[str]` — heading `## Delivery ({n} ticket{s} reached In review or Ready for test)` (singular for 1, like `risk_section`); lines `- Lead time to In review: median {x} h · slowest #{id} {y} h`, the same for Ready for test (`—` when none), `- Review round trips: {total} on {k} tickets`, `- Plan stops: {total} on {k} tickets`, `- Reopened: {len(reopened)}`. Returns `- No ticket reached In review or Ready for test in the period.` when empty. `build_report` returns `delivery()` data for Task 9 (keep it in a local).

- [ ] **Step 1: Write the failing tests** (`CFG = TicketConfig(url=…)` has the default names In progress / In review / Ready for test)

```python
STATUSES = [{"id": 2, "name": "Ready"}, {"id": 3, "name": "In progress"}, {"id": 4, "name": "In review"},
            {"id": 5, "name": "Ready for test"}]

def _st(when, old, new): return {"created_on": when, "details": [{"name": "status_id", "old_value": str(old), "new_value": str(new)}]}

def delivery_journals():
    return {1: [_st("2026-11-04T08:00:00Z", 2, 3), _st("2026-11-05T08:00:00Z", 3, 4), _st("2026-11-05T12:00:00Z", 4, 3),
                _st("2026-11-06T08:00:00Z", 3, 4), _st("2026-11-07T08:00:00Z", 4, 5),
                {"created_on": "2026-11-04T09:00:00Z", "private_notes": True,
                 "notes": risk.required_line("plan", {}, ["plan-confirmation"]) + "\nDecision: STOP — waiting"}],
            2: [_st("2026-10-01T08:00:00Z", 2, 3), _st("2026-10-02T08:00:00Z", 3, 4)]}           # before the period

def test_delivery_lead_times_round_trips_and_plan_stops():
    d = report.delivery(delivery_journals(), STATUSES, CFG, SINCE)
    assert d["tickets"] == [1] and d["to_review"] == {1: 24.0} and d["to_test"] == {1: 72.0}
    assert d["round_trips"] == {1: 1} and d["plan_stops"] == {1: 1}

def test_delivery_section_text():
    text = "\n".join(report.delivery_section(report.delivery(delivery_journals(), STATUSES, CFG, SINCE), [7]))
    assert "## Delivery (1 ticket reached In review or Ready for test)" in text
    assert "Lead time to In review: median 24.0 h · slowest #1 24.0 h" in text and "Reopened: 1" in text
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_pm_tools.py -q`.

- [ ] **Step 3: Implement** `delivery`, `delivery_section`, the `build_report` call (the old *Reopened* section stays).

- [ ] **Step 4: Run the suite** — all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/report.py package/tests/test_pm_tools.py
git commit -m "report: delivery — lead time, review round trips, plan stops"
```

---

### Task 9: `avflow report` — Usage (for tuning) section

**Files:**
- Modify: `package/src/avflow/usage.py` — `installed_skills()`
- Modify: `package/src/avflow/report.py` — `usage_summary()`, `usage_section()`; `build_report(…, installed: list[str] | None = None)`
- Modify: `package/src/avflow/cli.py` — the `report` command passes `installed=usage.installed_skills(cfg.workflow.profile)`
- Test: `package/tests/test_pm_tools.py`, `package/tests/test_usage.py`

**Interfaces:**
- Consumes: `risk.usage_from_notes`, `risk.required_from_notes`, `delivery()` result (Task 8), `integrity.shipped_manifest()`, `setup_steps.skills_for(profile)`.
- Produces:
  - `usage.installed_skills(profile: str, manifest: dict | None = None) -> list[str]` — `avflow:<name>` for manifest keys `skills/<name>/SKILL.md`, `/avflow:<name>` for `commands/<name>.md`, plus the bare names of `setup_steps.skills_for(profile)`; sorted.
  - `report.usage_summary(journals_by_issue: dict[int, list[dict]], since: datetime, delivery: dict) -> dict` — `{"tickets": {id: note}, "high_risk": [ids], "without_note": [ids]}`: the latest **private** usage note per ticket, created in the period; `high_risk` = tickets whose `required_from_notes` has areas; `without_note` = `delivery["to_review"]` tickets with no usage note at all.
  - `report.usage_section(s: dict, delivery: dict, installed: list[str] | None) -> list[str]` — heading `## Usage for tuning ({n} tickets with a usage note)`; lines (exact prefixes): `- Tokens: {total} in all · per ticket median {m} (input side {i}, output {o})` (input side = in + cr + cc); table `| Role | Model | Input side | Output | Share |` (share of all tokens, %, largest first); `- High-risk tickets: median {a} tokens ({k}) · standard: median {b} ({j})`; table `| Skill | Tickets |`; `- Installed, ran on no ticket: …` (only when `installed` is given; Superpowers skills are not listed — say so once); `- Reached the warning level: {k} ticket{s} (median lead time to In review {x} h; others {y} h) · critical: {c}`; `- Questions to the person: {total} ({median} per ticket)`; `- Incomplete notes: #…`; `- Without a usage note: #… (submitted before 3.2.0, or not recorded)`.

- [ ] **Step 1: Write the failing tests**

```python
def _usage(tokens, skills=(), hits=0, questions=0, when="2026-11-08T00:00:00Z", private=True, incomplete=False):
    d = {"v": 1, "tokens": tokens, "skills": {s: "main" for s in skills}, "questions": questions,
         "hits": {"warn": hits, "critical": 0}, "incomplete": incomplete, "sessions": 1}
    return {"created_on": when, "private_notes": private, "notes": risk.USAGE + json.dumps(d)}

T = lambda i, o: {"in": i, "out": o, "cr": 0, "cc": 0, "replies": 1}

def test_usage_summary_uses_private_notes_in_the_period():
    j = {1: [_usage({"main|s": T(100, 10)}), _usage({"main|s": T(300, 30)}, when="2026-11-09T00:00:00Z")],
         2: [_usage({"main|s": T(1, 1)}, private=False)],
         3: [_usage({"main|s": T(1, 1)}, when="2026-10-01T00:00:00Z")]}
    s = report.usage_summary(j, SINCE, {"to_review": {1: 5.0, 4: 2.0}})
    assert list(s["tickets"]) == [1] and s["tickets"][1]["tokens"]["main|s"]["in"] == 300 and s["without_note"] == [4]

def test_usage_section_text():
    j = {1: [_usage({"main|s": T(300, 100), "avflow-reviewer|o": T(500, 100)}, skills=["avflow:workflow"], hits=1, questions=2),
             _note("review", {"Payments": "ticket"}, ["independent-review"])],
         2: [_usage({"main|s": T(100, 0)})]}
    d = {"to_review": {1: 30.0, 2: 10.0}}
    text = "\n".join(report.usage_section(report.usage_summary(j, SINCE, d), d, ["avflow:workflow", "avflow:adr"]))
    assert "## Usage for tuning (2 tickets with a usage note)" in text and "- Tokens: 1100 in all" in text
    assert "| avflow-reviewer | o | 500 | 100 | 55% |" in text
    assert "High-risk tickets: median 1000 tokens (1) · standard: median 100 (1)" in text
    assert "| avflow:workflow | 1 |" in text and "ran on no ticket: avflow:adr" in text
    assert "Reached the warning level: 1 ticket (median lead time to In review 30.0 h; others 10.0 h)" in text

def test_installed_skills_from_the_manifest_and_profile():
    m = {"files": {"skills/tickets/SKILL.md": "x", "skills/tickets/ref.md": "x", "commands/check.md": "x"}}
    names = usage.installed_skills("pocock", m)
    assert "avflow:tickets" in names and "/avflow:check" in names and "tdd" in names and "avflow:ref.md" not in names
```

- [ ] **Step 2: Run to verify they fail** — `cd package && python3 -m pytest tests/test_pm_tools.py tests/test_usage.py -q`.

- [ ] **Step 3: Implement**; `build_report` places *Usage for tuning* after *Delivery*; existing `build_report` tests pass with `installed=None`.

- [ ] **Step 4: Run the suite** — all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/usage.py package/src/avflow/report.py package/src/avflow/cli.py package/tests/test_pm_tools.py package/tests/test_usage.py
git commit -m "report: usage for tuning — tokens by role and model, skills, alerts"
```

---

### Task 10: Docs, decision, CHANGELOG, current state

**Files:**
- Modify: `CHANGELOG.md` — under `## 3.2.0 — unreleased` (from the gate plan): *Added* (the private usage note on submit; the report's Delivery and Usage sections; monitor / session guard fields), *Changed* (`sessions.json` kept 60 days; the session guard records starts even with `one_ticket_per_session = false`). Upgrading: nothing to do; tickets submitted before 3.2.0 show as "without a usage note".
- Modify: `docs/decisions.md` — new top entry `## Usage per ticket in a private note; delivery metrics in the report (Dec 11, 2026)`: approach A and why (B, C rejected as in the design), the design's four "calls made after the builder check", and this plan's calls (window ends at a *successful* foreign `start_ticket`; replies with the largest `output_tokens` per id; slash commands counted with skills as `/name`; skills value = roles joined; subagent transcripts also from the sibling folder; sessions no longer linked are carried forward; no paths in the note).
- Modify: `docs/user-guide.md` — *Context monitoring* (the extra log fields), *For the PM* (the two report sections, how to read them for tuning `[models]`, skills and thresholds; the note is private, counts only), a sentence in *Daily use* that `submit_for_review` records usage.
- Modify: `docs/test-plan.md` (Vietnamese) — new cases: usage note after `submit_for_review` (private, numbers plausible against `/usage`), re-submit is cumulative, a session on another machine is not counted (note's `sessions`), `avflow report` Delivery and Usage sections; mark real-Redmine cases as not verifiable here.
- Modify: `docs/WINDOWS_TEST.md` — one check: after a submit on Windows the usage note has `incomplete: false` (transcript paths with backslashes).
- Modify: `package/README.md` — `avflow report` row (delivery, usage); the eleven-tools table: `submit_for_review` also records usage.
- Modify: `INSTALL.md`, `plugin/README.md`, the `tickets` skill — only if they describe what `submit_for_review` returns (grep first; the skill must not tell the agent to write usage notes).
- Modify: `CLAUDE.md` — *Current state*: both parts of `usage-metrics-gate` done, not released; the layout table lists `usage.py`.

**Interfaces:** none (docs).

- [ ] **Step 1: Grep** — `grep -rn "submit_for_review\|usage.log\|sessions.json\|7 days" INSTALL.md docs package/README.md plugin` → every hit describing old behaviour is on the list above.

- [ ] **Step 2: Write the docs.**

- [ ] **Step 3: Full suite** — `cd package && python3 -m pytest -q` → all pass, including `test_skill_words.py` and `test_pm_skills.py`.

- [ ] **Step 4: Commit**

```bash
git add CHANGELOG.md CLAUDE.md docs/decisions.md docs/user-guide.md docs/test-plan.md docs/WINDOWS_TEST.md package/README.md
git commit -m "docs: usage and delivery metrics per ticket (3.2.0)"
```

Not verifiable here (say so in the summary): private notes on the real Redmine, glab `source_branch` on the real GitLab, Windows transcript paths, token totals compared with Claude Code's `/usage`.
