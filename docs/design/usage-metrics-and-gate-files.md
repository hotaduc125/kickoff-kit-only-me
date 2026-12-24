# Usage per ticket, delivery metrics, and the CI gate's own files — design

Status: approved by the PM · Dec 10, 2026 · planned Dec 11, 2026 (docs/superpowers/plans/2026-12-11-*.md)

Two independent changes, built in this order: **(2) the gate's own files** (small), then **(1) usage and delivery
metrics** (larger). Both come out of the review of *The Local Harness Is Part of Your SDLC* (A. Tkachuk, Nov 2026).

---

## Part 1 — Usage and delivery metrics per ticket

### Why

The PM wants to **tune avflow itself**: the models per role (`[models]`), which skills earn their place, and the monitor
thresholds (150k / 250k). Today there is no per-ticket evidence for any of it. `~/.avflow/usage.log` records context
size per turn, but only on each member's machine, not per ticket, and context size is not spend. `avflow report`
measures MR open → merge only, not from when a ticket is picked up.

Tuning question this must answer, e.g.: *"With the reviewer on Opus, what share of a ticket's tokens does review take,
and do high-risk tickets cost much more? Which skills actually ran on the tickets of the last month? How often did
sessions pass 150k, and did those tickets take longer?"*

### Goals

- For every ticket submitted for review: tokens by **role** (main session, each subagent type) and **model**, split
  into input / output / cache read / cache creation; number of sessions; skills that ran; questions the agent asked
  the person; how often the monitor's warning / critical level was reached.
- That data reaches the PM through the ticket system — a **private** `[avflow] usage` note — with no new service.
- `avflow report` aggregates it, next to **lead time** (picked up → In review → Ready for test) and **interventions**
  (plan stops, review round trips, reopened), so cost can be read against delivery.

### Non-goals

- Dollar amounts. The team works within subscription usage limits; tokens by type and model are what matter. Prices
  can come later as a team setting.
- Comparing against work done before avflow (would need Redmine-only measures; not the purpose).
- Central telemetry (OpenTelemetry collector) — rejected below.
- Per-person dashboards. Notes sit on tickets; the report aggregates per project, not per person.

### Anti-goals (a failure even if it works)

- `submit_for_review` failing or slowing noticeably because usage could not be computed.
- A hook crashing or blocking Claude Code.
- Anything the customer can read: no public notes, no MR notes with usage.
- Prompt or transcript **content** leaving the machine. Only counts and names (model, subagent type, skill name).

### Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | `submit_for_review` totals the linked sessions' transcripts locally and writes a private `[avflow] usage` note; `avflow report` reads the notes | Uses the existing channel (private notes, like `[avflow] required`); no infrastructure. Work after the last submit is not counted until a re-submit; sessions must be linked to the ticket |
| B | Claude Code OpenTelemetry export to a team collector | Official, richest data — but a server to run, a privacy decision, and no ticket link without extra work. Too heavy before the pilot |
| C | `avflow usage` command members run and send to the PM | Simplest to build; depends on people remembering — gaps in the data |

### Design

**1. Linking sessions to a ticket (local, on the member's machine).**
- The monitor hook (`monitor.py`) adds two fields to its existing `usage.log` lines for the main agent:
  `transcript` (the transcript path from the hook payload) and `branch` (the `gitBranch` of the latest transcript
  entry, read in the same tail pass it already does — no extra `git` call in the hook).
- A session belongs to ticket *N* when either:
  - `sessions.json` says so (the session called `start_ticket` *N* — the session guard already records it), or
  - its `usage.log` lines show the **ticket's branch** (the current branch of the repository the MCP server runs in,
    at submit time), and the session was active after the ticket was started (time of the first `[avflow] required`
    *start* note).
- `sessions.json` keeps entries **60 days** instead of 7 (tickets can run longer than a week). Format unchanged.

**2. Totals from transcripts.** For each linked session: the main transcript plus `<session>/subagents/agent-*.jsonl`
(role from the sibling `.meta.json` `agentType`; unknown → `subagent`).
- Assistant messages repeat across several lines with the same `message.id` — **count each id once** (verified on a
  real transcript: 37 of 52 ids repeat).
- Per (role, model): `input`, `output`, `cache_read`, `cache_creation` tokens, and number of replies.
- Skills: `tool_use` blocks named `Skill` → `input.skill`, counted once per ticket per skill (and where: main or a
  subagent).
- Questions: `tool_use` blocks named `AskUserQuestion` (the "agent got stuck / needed the person" signal).
- Threshold hits: `usage.log` `UserPromptSubmit` lines of linked sessions with level `warn` / `critical`; peak context.
- A missing or unreadable transcript is skipped and the note says the totals are incomplete. Old `usage.log` lines
  (before this change) have no `transcript` field: sessions linked only through them are reported as "not counted".

**3. The note.** After the status change succeeds, `submit_for_review` adds a private note:

```
[avflow] usage {"v": 1, "avflow": "3.x.y", "sessions": 3, "linked": {"start_ticket": 1, "branch": 2},
                "incomplete": false, "tokens": {"main|claude-sonnet-…": {"in": …, "out": …, "cr": …, "cc": …, "replies": …},
                                               "avflow-reviewer|claude-opus-…": {…}},
                "skills": {"avflow:workflow": "main", "superpowers:test-driven-development": "avflow-implementer"},
                "questions": 2, "hits": {"warn": 1, "critical": 0}, "peak_context": 172000}
### avflow — usage for this ticket (counts only)
| Role | Model | Input | Output | Cache read | Cache write |
…
```

- First line: `MARKER + " usage "` + JSON, parsed like `[avflow] required` (`risk.py` gets the constant and a parser).
- **Never blocks the submit:** any error → no note, and the tool result says `"usage": "not recorded: <reason>"`.
- A re-submit (after review sent it back) writes a new note with cumulative totals; the report uses the latest.
- Totals are counted on the machine of whoever submits. Work on the same ticket on another machine is not included
  (rare: one assignee per ticket); the note's `sessions` makes this visible.

**4. `avflow report`.** Two new sections, from journals the report already fetches:

- **Delivery** (tickets that reached In review / Ready for test in the period): median and slowest lead time from the
  first move to In progress → first In review, and → Ready for test; review round trips (In review → In progress);
  plan stops (`assess_plan` notes with decision STOP); reopened (existing).
- **Usage (for tuning)** (tickets with a usage note in the period): total and median tokens per ticket (output and
  input-side shown separately); a role × model table (share of all tokens); high-risk vs standard tickets (joins the
  existing risk summary); skills — on how many tickets each ran, and installed skills that ran on none (the "remove it
  for a week" test; the installed list comes from the plugin manifest and the workflow profile); tickets that reached
  the warning / critical level and their lead time next to the others'; questions per ticket; tickets without a note
  (submitted before this release, or not recorded).

### Constraints

- Ticket rules stay in `tickets/core.py`; the usage note is written by code, never by the agent (no new MCP tool;
  `add_private_note` already refuses any line starting with `[avflow]`, so the agent cannot forge a usage note).
- Hooks: allow and exit 0 on any unexpected input; the extra fields must not slow the hook (no new process).
- Cross-platform: transcript paths on Windows; UTF-8.
- Update path: old `usage.log` lines and old notes still load; no config format change; `sessions.json` unchanged.
- Generic: nothing project-specific in the note or the report.

### Calls made after the builder check (Claude's calls; the PM may overrule)

- **Only the ticket's part of a session counts:** replies between the ticket's start (first `[avflow] required` start
  note) and the submit, and before any later `start_ticket` of another ticket in that session. This avoids counting
  the same tokens twice when `one_ticket_per_session` is off. When it is off, the note says `"shared_sessions": true`.
- **Branch linking uses the MR's source branch** (from the MR URL via glab; the current branch only as a fallback),
  and never links on a protected branch (`[workflow] protected_branches`) — otherwise every session on `develop` would count.
- **Transcript paths come from the hooks, never from Claude Code's folder layout:** the session guard also stores
  `transcript_path` in `sessions.json` (its PostToolUse payload has it), and the monitor logs it in `usage.log`. A
  session linked with no known transcript is counted as "not counted" in the note.
- **Re-submit recounts, carrying forward what is gone:** the note keeps per-session totals (`"per_session": {id: …}`);
  on a re-submit a session whose transcript has been cleaned up (Claude Code keeps them 30 days by default) keeps
  its numbers from the previous note. This is fixed in note format `v: 1` before the first release.

### Left to the builder

- Where the transcript reader lives (a new module, e.g. `usage.py`, added to the static name check).
- Exact report layout and wording.
- Whether slash commands (`/avflow:next-ticket`) are counted alongside skills.

---

## Part 2 — The CI gate's own files

### What the code shows (correcting the first review)

- `avflow-risk-check` already reads `.avflow/project.toml` from the **target** branch: an MR cannot loosen its own profile.
- Every profile written by `avflow init` has the shared **"Build and CI"** area (`data/presets.toml`):
  `.gitlab-ci.yml`, `.gitlab-ci.*.yml`, `.avflow/**`, `ci/avflow_*`, `CODEOWNERS`, … with `independent-review`. So an MR
  touching the gate is already flagged — by a target-branch profile.
- **The gap:** the gate *script* (`ci/avflow_risk_check.py`, `ci/avflow_risk.py`) runs from the MR's own branch. An MR
  — or an agent trying to get a green pipeline — can edit the script so it reports nothing missing.
- **Not closable on GitLab Free:** the pipeline YAML itself (`.gitlab-ci.avflow.yml`, `.gitlab-ci.yml`) also comes from
  the branch; an MR can drop the job. Enforced pipelines are Premium. Free does not enforce CODEOWNERS. The aim is
  therefore: make weakening the gate need a visible YAML change, and make such changes show up where the branch
  cannot hide them.
- The gate is still `report` by default, so today it blocks nothing; this matters once a project sets `gate = "fail"`.

### Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (recommended)** | Run the target branch's copy of the gate script; report merged MRs that changed gate files; warn when a profile lost its gate-file coverage | Closes the script hole with a few YAML lines; the YAML hole stays (Free) but becomes visible |
| B | A built-in, non-removable "avflow gate" area in `risk.py` | Overlaps the preset area; a code change in `risk.py` for every project; little gain over A's warning |
| C | A local guard (git guardrails) that blocks the agent from editing gate files | Only stops the agent, not a person; blocks legitimate `avflow init --update-ci` work by the agent |

### Design (A)

1. **Target-branch script.** In `.gitlab-ci.avflow.yml`, the job fetches the target branch and runs
   `git show origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME:ci/avflow_risk_check.py` (and `avflow_risk.py`) from a temp
   directory. When the target has no copy yet (the MR that adds avflow), it runs the branch copy and prints that it did.
2. **Say it loudly.** When the changed files include gate files, the job prints a line naming them ("this MR changes
   the avflow gate / the pipeline: …"), from the target-branch script.
3. **`avflow report`:** a list of merged MRs in the period that changed `.gitlab-ci*.yml`, `.avflow/**`, `ci/avflow_*`
   or `CODEOWNERS` (GitLab MR changes API, same 50-MR cap as the pipeline lookup). The report runs on the PM's machine,
   which the branch cannot change.
4. **`avflow risk check` / `avflow init`:** warn when no area of the profile matches the gate files (the "Build and CI"
   area was removed or narrowed).
5. Projects get the new YAML through `avflow init --update-ci` (the staleness warning already tells them).

### Decided by the PM (Dec 10, 2026): a person approves gate and pipeline changes

6. The shared preset's "Build and CI" checks become `["independent-review", "code-owner"]` (`data/presets.toml`,
   bump `version` so `avflow risk check` tells existing projects). `avflow init` / `risk check` warn while that area
   has `code-owner` but no `owners` (the CI job cannot verify an approval without them); the *Next* steps of
   `avflow init` say to set them. On GitLab Free the approval is checked by the CI job — the target branch's copy
   after step 1. Existing projects keep their own profile until they adopt the change (the drift warning names it).

---

## Both parts

- Tests first, with `fake_redmine.py`, fake runners and small transcript fixtures (including repeated message ids and
  a subagent with `.meta.json`).
- Docs: `CHANGELOG.md`, `docs/user-guide.md` (report sections), `docs/test-plan.md` (new cases: usage note, report,
  target-branch gate), `package/README.md`; a `docs/decisions.md` entry for each part.
- Sequencing (PM, Dec 10, 2026): **release 3.1.0 first**, then build this on a new branch from `main` for the next
  version. The `docs/decisions.md` entries are written on that branch.
- Not verifiable here: real Redmine (private notes as the CI account), real GitLab pipeline with the target-branch
  script, Windows transcript paths.
