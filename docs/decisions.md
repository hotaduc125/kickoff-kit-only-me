# avflow — decision log

Why avflow is the way it is. Read this before changing behaviour: many things that look odd were decided on purpose.
Newest decisions first. Add an entry whenever a session decides something (date · decision · why · consequences).

---

## submit_for_review refuses without an approving independent-review note (Dec 29, 2026)

Until now the `independent-review` check was only verified by the CI gate, and in `report` mode nothing stopped a ticket
from reaching In review without it. `submit_for_review` now reads the merge request's notes (`glab api`) and refuses
when the ticket's recorded checks include `independent-review` and no note passes the CI gate's own test (not a system
note, starts `### avflow — independent review`, has a `Verdict: approve` line; the test lives in `risk.py`, a test pins
the CI script's copy to it). Target release 3.3.0.

Decided: **any approving note counts**, as in CI ("the newest note must approve" would need a CI change, and projects
would have to run `avflow init --update-ci`). A review posted before later commits still counts (known limit; the
person's review covers it). **Fail closed** when the notes cannot be read; a person can still move the ticket in
Redmine. The note still cannot prove who wrote it, so the human review stays.

---

## Usage per ticket in a private note; delivery metrics in the report (Dec 23, 2026)

The plan was written Dec 11; built Dec 23 on branch `usage-metrics-gate` (3.2.0). Design:
`docs/design/usage-metrics-and-gate-files.md` Part 1.

**Decision (approach A).** `submit_for_review` itself, in code, reads the Claude Code transcripts of the sessions that
worked on the ticket and writes a private `[avflow] usage {json}` note (counts only). `avflow report` reads those notes
plus the journals it already fetches and adds *Delivery* and *Usage for tuning* sections. Rejected, as in the design:
B (the Claude Code OpenTelemetry export to a team collector: a server to run, a privacy decision, no ticket link without
extra work) and C (an `avflow usage` command members run and send to the PM: depends on people remembering, gaps in the
data). Transcripts never leave the machine; only totals go to the ticket.

**The design's four calls after the builder check:** only the ticket's part of a session counts (window between the
start and the submit or a later foreign start); branch linking uses the merge request's source branch and never a
protected branch; transcript paths come from the hooks (`sessions.json`, `usage.log`), never from Claude Code's folder
layout; a re-submit recounts and carries forward sessions whose transcript is gone (`per_session` in the note).

**Calls made while planning and building:**
- The window ends at a *successful* `start_ticket` of another ticket in the same session.
- Per message id, the reply with the largest `output_tokens` is counted (streamed lines repeat an id).
- Slash commands are counted with skills as `/name`; the skills value is the roles that ran it, joined.
- Subagent transcripts are also read from the sibling folder of the main transcript.
- Sessions no longer linked (transcript cleaned up) are carried forward from the previous note.
- No paths in the note.
- The window opens at the Redmine `created_on` of the start note, so the reply that calls `start_ticket` itself is not
  counted (small, systematic undercount; accepted).
- Assistant message ids are deduplicated across all linked sessions of one build (resumed sessions may copy history).
  Known limit: a carried-forward session has no ids stored, so a later resumed copy of it can be counted again.
- Timestamps without a time zone are read as UTC.
- Names taken from a transcript or meta file (skill, slash command, subagent type, model) are sanitised at capture:
  control characters and line separators dropped (C0, DEL, C1, U+2028/2029: `splitlines()` breaks on them), `|` replaced, length capped at 100. Without it a skill name holding a newline could put a
  forged `[avflow] required` line into the code-written note.
- Entries marked `isSidechain` are skipped in the main transcript scan (subagent turns are read from their own files).
- `risk.required_from_notes` / `usage_from_notes` skip malformed notes instead of raising (this also hardens the CI
  gate copy of `risk.py`).
- Round trips and plan stops are counted over the whole history of a ticket that reached review in the period.
- `submit_for_review` scans transcripts synchronously; there is no size or time limit yet. Watch this in the pilot.

**Consequences.** `sessions.json` keeps 60 days and records every start; old entries and old `usage.log` lines still
load. Tickets submitted before 3.2.0 have no note. Totals are counted on the submitter's machine; the note's `sessions`
shows when work happened elsewhere. Not verified here: private notes on the real Redmine, glab `source_branch` on the
real GitLab, Windows transcript paths, totals against Claude Code's `/usage`.

---

## The CI gate runs from the target branch; a person approves gate changes (Dec 11, 2026)

The merge request pipeline ran `ci/avflow_risk_check.py` from the merge request's own branch, so a branch could edit the
script (or the pipeline YAML, or the profile's `code-owner` rule) and pass its own gate. GitLab Free cannot enforce the
YAML or CODEOWNERS, so the gate cannot be made tamper-proof there — the aim is: visible, and reported from the PM's machine.
- *Decision:* the job fetches the target branch and runs the target's copies of both gate scripts; a person (code owner)
  approves changes to the gate files (*Build and CI* gets `code-owner` in preset v2); the job prints a `Gate files:` line
  and says where the script came from; `avflow report` lists merged MRs that changed gate files.
- *Calls made while planning:*
  - Gate-file globs: `.gitlab-ci.yml`, `.gitlab-ci.*.yml`, `.avflow/**`, `ci/avflow_*`, `CODEOWNERS`, `.gitlab/CODEOWNERS`, `docs/CODEOWNERS`.
  - `code-owner` without owners is a **warning**, not a problem: a problem stops `start_ticket` for every ticket, and a
    new project has no owners yet. In CI it counts as unknown and blocks in `fail` mode.
  - Check drift (a preset-v1 profile lacking the new check) is reported also for profiles without stacks.
  - The report uses the GitLab MR `/changes` API.
  - A failed fetch of the target runs the branch copy marked *could not fetch*, instead of silently (controller ruling).
- *Consequences:* every project must run `avflow init --update-ci` once; a profile with `code-owner` and no owners blocks
  in `fail` mode until owners are set; GitLab's `/changes` can truncate very large MRs, so the report may miss a gate file there.

## PM-only skills in a private plugin, gated by GitHub access (Nov 30, 2026)

The PM wants some skills used only by PMs. Redmine (memberships), GitLab (`access_level`), GitHub (collaborator
permission) and Jira (`mypermissions`) can all tell avflow an account's role — but a skill is a Markdown file on the
member's machine, so a role check in avflow could only hide it, never keep it from someone who installs or copies it.
- *Decision:* `release`, `triage` and `ticket-writer` move to a second plugin, **`avflow-pm`**, in a **private
  marketplace** (`alvin-enc/avflow-pm-marketplace`, `pm_marketplace` in the team settings). **Read access on GitHub is
  the gate**: avflow has no role logic. `ticket-writer` is PM-only too — only the PM writes tickets. `incident` and
  `adr` stay shared (developers need them on call and while working a ticket).
- *How it follows access:* the step runs in `apply_settings` (setup, `setup --apply`, the first `check` after an update
  — so a PM updating from 3.0.x gets the plugin through the *new* version's check). It installs and updates the plugin
  when the account can read the PM marketplace and removes it when it cannot — but only when the public marketplace is
  readable, so a lost network never removes a PM's skills.
- *What it does not cover:* the PM work in the `avflow` command (`report`, `release-notes`, `risk suggest` / `sync`,
  `init`) stays available to members; their own Redmine and GitLab roles limit what it can do. The PM skills give no
  extra rights in Redmine or GitLab either.
- *Consequences:* a release with `pm_marketplace` set needs `release.py --pm-publish-to` (enforced), and the PM plugin's
  version is a fourth version to keep in step. Making someone a PM = read access to the PM repository, then
  `avflow setup --apply`. The PM plugin's checksums ship in the wheel members get — paths and hashes only.

## avflow-owned CI files are refreshed by `avflow init --update-ci` (Nov 28, 2026)

A sandbox project set up before 2.6.1 kept a `.gitlab-ci.avflow.yml` without the `AVFLOW_STATUS_*` variables;
`avflow-ready-for-test` failed after every merge and tickets stayed *In review*. `avflow update` does not touch project
repositories, and `avflow init --force` also overwrites `CLAUDE.md`, so there was no safe way to refresh the CI files.
- *Decision:* `.gitlab-ci.avflow.yml`, `ci/avflow_redmine_update.py`, `ci/avflow_risk_check.py` and `ci/avflow_risk.py`
  are **avflow-owned**: `avflow init --update-ci` rewrites exactly these from the installed avflow and the team
  settings. Staleness is a content comparison (the version stamp on the first line is ignored), so a release that does
  not change them raises no warning. `avflow init` and `avflow risk check` warn (never fail) when they are stale.
- *Consequence:* local edits to these files are overwritten — project-specific CI belongs in `.gitlab-ci.yml`. Updating
  each project after a release remains a manual step for the PM (a merge request per project).

## A placeholder CI job so new projects get pipelines (Nov 20, 2026)

**Found:** a project set up with `avflow init` and no build jobs of its own got **no pipeline** on its merge request,
so "wait for a green pipeline" had nothing to wait for. GitLab creates no pipeline whose jobs are all in the `.pre` /
`.post` stages — and every avflow job is in one of them. The sandbox never showed it: it has its own `lint` and `test`.
The same gap stopped `avflow-ready-for-test` after a merge into `develop`.

**Decided:**
- The avflow jobs **stay in `.pre` / `.post`**: moving them to `test` would break projects whose `stages:` has no
  `test` stage.
- A `.gitlab-ci.yml` written by `avflow init` starts with a **placeholder job** `build-and-test` (stage `test`, rules:
  merge requests and pushes to `develop` — no branch pipelines beside the MR ones). It **passes** (an `echo` with a
  TODO): a failing placeholder would block the very merge request that adds the avflow files.
- `avflow init` and `avflow risk check` **warn** when an existing `.gitlab-ci.yml` has no job outside `.pre` / `.post`
  (a line-based reading, standard library only; no warning when other included files may bring jobs).
- *Pipelines must succeed* stays a manual GitLab setting; `avflow init`'s *Next* steps now name it.

**Consequence:** a passing placeholder can look like a green build — the *Next* steps, the file comment and the user
guide say to replace it. Projects set up with 3.0.0–3.0.1 and no jobs of their own need one added by hand (CHANGELOG).

---

## 3.0.2: usage limits, update without setup, security re-check (Nov 16, 2026)

**Why:** running out of Claude usage mid-week is one of the PM's biggest worries — one occurrence stops the whole team
and is the kind of failure that makes sceptical members quit. Facts checked against Anthropic's help centre (figures
change; `/usage` in Claude Code is the source of truth):
- Two limits at once: a rolling 5-hour window and a weekly limit.
- One pool shared by Claude Code and Claude on web, desktop and mobile.
- Opus has its own, tighter weekly limit; when only the Opus limit is reached, switching to Sonnet keeps working. The
  5-hour and weekly limits are shared by all models — switching does not help.
- Team/Enterprise owners can enable **extra usage** (billed at API prices) with spend limits, so members keep working
  after their included usage.

**Decided and done**

1. **Updating applies the team settings without questions.** `avflow update` runs the *installed* (old) version's
   code, which installs the new release and then runs `avflow check` with the new one — so a step added to 3.0.2's
   `update` would never run on the update from 3.0.1. Instead, **`avflow check` applies** the settings that need no
   question (permissions, role subagents from `[models]`, hooks) once per installed version, recorded in
   `~/.avflow/applied_version`, then says "open a new Claude Code session". Tokens are never touched. `avflow setup
   --apply` does the same on demand; `avflow setup` uses the same step. The PM accepted check changing files on the
   first run after an update.
2. **Team model defaults:** `plan = "sonnet"`, `implement = "sonnet"`, `review = "opus"`. The planner runs for every
   ticket, so it must be cheap; the reviewer runs only for `independent-review`, so Opus stays affordable there.
   Personal overrides are kept (they live in the personal file).
3. **Context thresholds:** warn 150k, limit 250k (team settings). Each reply re-reads the whole context.
4. **Session guards** — a new hook `avflow-session-guard`, team settings `[guards]`, both on by default:
   - **One ticket per session:** PreToolUse on `mcp__avflow-tickets__start_ticket` blocks a different ticket in the same
     `session_id` ("This session is working on #<a>. Type /clear or open a new session to work on #<b>."). The ticket is
     recorded on **PostToolUse, only after a successful start**, so a refused start (not Ready, blocked) does not bind
     the session. Same ticket again and reading other tickets stay allowed. State in `~/.avflow/sessions.json`,
     entries older than 7 days dropped.
   - **No whole large files:** PreToolUse on Read blocks a file over `max_read_kb = 200` read without offset/limit; the
     message sends the agent to Grep and ranges. Images, PDFs and notebooks are exempt (the Read tool handles them).
     Only the agent's tool calls pass through the hook; the person is never blocked.
5. **Visibility:** `avflow usage` adds daily totals for this machine (sessions, turns, subagent calls, context carried —
   an estimate, avflow cannot read the plan's usage). `avflow check` **always** prints a one-line reminder to type
   `/usage` (PM's choice over a threshold: avflow's numbers are an estimate). The `tickets` skill ends each ticket with
   "/clear before the next ticket".
6. **User guide section "When you hit a limit".**

**Security (from the avflow stress test, both confirmed open on 3.0.1 and fixed)**

7. **Credential reads:** the agent could read the token from the OS keyring (`security find-generic-password`,
   `dump-keychain`, `cmdkey`, `python -c … keyring …`) and call Redmine with `curl`, bypassing every ticket rule. Setup
   now writes Claude Code **deny** rules for these commands (`setup_steps.DENY_RULES`, also `git credential fill`,
   `gh auth token`, `glab config get token`), and the guardrails hook blocks them, keyring access in inline code
   (`keyring`, `get_secret`, `keytar`, PasswordVault, …), and any command carrying `X-Redmine-API-Key`.
8. **Nested commands:** the guardrails hook now walks every command it can see: `bash`/`sh`/`zsh -c`, `cmd /c`,
   `pwsh`/`powershell -Command` and `-EncodedCommand`, `eval`, wrappers (`env`, `sudo`, `command`, `exec`, `nohup`,
   `time`, `nice`, `timeout`, `xargs`), `$( … )`, backticks, subshells and groups, `echo … | sh`, string literals in
   `python -c` / `node -e` / `ruby -e` / `perl -e` / `osascript -e`; git aliases (`-c alias.x=…` and `git config`,
   including `!` shell aliases) and `gh` / `glab` aliases. Heredoc bodies (commit messages) are text, not commands.
   Depth is capped; anything unreadable is allowed.

**Limits, stated in the docs:** the hooks guard against mistakes and injected instructions; they are not a security
boundary. A script written to a file and then run (`python leak.py`) is not inspected. The real protections stay: no
token in files or output, ticket rules in the MCP server, the CI gate and GitLab's own settings.

**Company decision (not avflow):** enable extra usage for the organisation with a monthly spend limit, so the team is
never fully stopped; give the heaviest users a higher seat tier if needed.

**Acceptance:** after `avflow update` from 3.0.1, with no other command: subagents show sonnet / sonnet / opus in
`avflow check`; starting a second ticket in one session is blocked with the /clear message; reading a large file without
a range is blocked and the agent retries in parts; `bash -c "git push origin main"` and a keyring read are blocked.
Covered by tests (`test_apply.py`, `test_session_guard.py`, `test_nested_guard.py`); the real update and the hooks in a
live Claude Code session are in the test plan (U1–U6).

---

## Git guardrails cover the forge CLIs: no merge, approve or delete through gh / glab (Nov 14, 2026)

- The guardrails hook now also reads `gh` and `glab` commands (and their `api` calls) and blocks merging a merge
  request, approving one, and deleting a repository, release, branch or branch protection. Allowed: viewing, diffs,
  notes, CI status and logs, creating merge requests, read-only API calls.
- *Why:* the hook only looked at `git`, so the agent could merge a pull request with `gh pr merge` (it did, on the PM's
  explicit request, Nov 14). Worse, the agent runs `glab` as the person: `glab mr approve` records the person's own
  approval and could satisfy a `code-owner` check without them seeing the change. Merging and approving are a person's
  decision (principle: the agent never merges).
- *Consequence:* even when a person asks, the agent cannot merge or approve; the person does it in GitLab / GitHub or in
  their own terminal (the hook only sees Claude Code's Bash tool).
- *Limit:* a guard against mistakes and injected instructions, not a security boundary — a direct `curl` to the API with
  a token is not caught; the CI gate and GitLab settings remain the enforcement.

## A read-only Redmine key for merge request pipelines (Nov 13, 2026)

- `avflow-risk-check` reads the ticket with **`REDMINE_READ_API_KEY`** (masked, **not protected**), the key of a
  read-only Redmine account (`ci-reader`; role with only *View issues* + *View private notes*). It falls back to
  `REDMINE_CI_API_KEY` when the read key is not set, so existing projects keep working. `REDMINE_URL` is no longer
  protected (not a secret). `ci-bot`'s write key stays protected and is used only after a merge.
- *Why:* MR pipelines run on unprotected branches, so they never see protected variables. Unprotecting `ci-bot`'s key
  would hand a **write** key to every branch pipeline — anyone who can push a branch, including an agent, could change the
  CI file and take it; it could then change statuses and write public notes in a Redmine the customer shares. A leaked
  read-only key changes nothing. Rejected: unprotect `ci-bot` (write risk), diff-only gate (misses ticket-only areas).
- *Until IT creates `ci-reader`:* the pilot runs without it (the job reads the diff only and says so); E14 waits, or runs
  once in `avflow-sandbox` with `ci-bot`'s key unprotected for the session, then re-protected and reset in Redmine.

## Enclave's GitLab is Free: the CI job is the code-owner gate (Nov 13, 2026)

- `gitlab.enclave.vn` runs **GitLab Free** (checked by the PM). GitLab itself cannot require code-owner approval there;
  `avflow-risk-check` reads the MR approvals through the API (`AVFLOW_GITLAB_TOKEN`, `read_api`) — already built in
  phase 2, so no code change. Closes the open "GitLab tier" decision.
- *Consequences:* during the pilot (`gate = "report"`) nothing blocks a merge without an owner's approval — the job only
  reports it; blocking needs `gate = "fail"` plus *Pipelines must succeed*, the decision after the pilot. An approval
  does not start a pipeline, so owners re-run the job after approving (already in the user guide and skills).

## avflow is project-neutral: Machine-side removed, no project or customer in avflow (Nov 13, 2026)

- **avflow serves any software project**; no project or customer (Mateo, WKKM, …) may appear in its code, defaults,
  team file, scripts, skills or member docs. *Why:* the PM's purpose — avflow manages any project with AI agents; one
  project's concepts in the engine make it harder to adopt for the next. Supersedes the phase 1 decision to map
  *Machine-side* to an area.
- **Machine-side is no longer read** — not the custom field, not the `Machine-side:` line, not `machine-side=` in 2.x
  notes. The settings `field_machine_side` and `machine_side_area` and the CI variables `AVFLOW_FIELD_MACHINE_SIDE` /
  `AVFLOW_MACHINE_SIDE_AREA` are gone. Old config files still load (unknown keys are ignored). *Consequence:* open 2.x
  tickets with Machine-side = yes need a **Risk area** before they start; the plan's paths still catch the area
  (`assess_plan`), so a missed ticket stops at the plan instead of slipping through.
- **The Mateo drafts left the repository** (moved to `../mateo-avflow-drafts`, next to this repository); they belong in
  Mateo's own repository. Test data uses neutral names (`Motion`, `Shop_v2`, `shop`).
- **Guarded by a test:** `tests/test_skill_words.py::test_no_project_or_customer_names` scans everything shipped
  (package, plugin, team file, scripts, sample project, member docs). Enclave's own settings stay in `team/avflow-team.toml`,
  which is the place for organisation decisions. Earlier entries below keep their history as written.

## 3.0 phase 3 — generic words, project skills, report; version 3.0.0 (Nov 13, 2026)

- **Project words are kept out of avflow by a test** (`tests/test_skill_words.py`): skills, commands, subagent templates
  and the `CLAUDE.md` template may not say machine, panel, test bench, simulator, camera, site visit, recipe / SPC,
  zh / Chinese, Mateo / WKKM / Zmotion, "sensitive path", or a 2.x mode. *Why:* principle 6 of the design was only a
  rule in CLAUDE.md, and 2.x text had survived two phases.
- **Where project specifics go:** risk areas in `.avflow/project.toml`; test environments, languages and the project's
  skills in a new *Test environments and languages* section of the `CLAUDE.md` template (team skills read it instead of
  guessing); the project's own skills in its `.claude/skills/<project>-…/`. Team skills say "if the project has its own
  skill for this, use it".
- **Mateo's specifics are drafts in `examples/mateo-project-skills/`** (not shipped): the *Machine control* area,
  the `CLAUDE.md` section, `mateo-machine-review`, `mateo-logs`, the *Nulling* glossary entry. The PM moves them into
  Mateo's repository by merge request; TODO lines need someone who knows Mateo.
- **Sandbox:** the finished 0.2b profile ships as `avflow-profile.example.toml`, not as `.avflow/project.toml`, so test B1
  still tests `avflow init` on a project without a profile. A sample project skill (`sandbox-machine-review`) backs test
  F8. T6 uses `Rejected` (Enclave's Ready is `New`); T8 has a ticket file.
- **`avflow report` gets a risk section** from the private `[avflow] required` notes of tickets reviewed in the period:
  share of high-risk changes, tickets per area by where the area was found (ticket, plan, only at review), and profile
  gaps. *"Checks missing at review"* from the design is reported as *areas found only at review* instead: the missing
  checks themselves are in the CI job's log, which the report does not read.
- **`tickets` skill names Redmine only** — the only adapter; Jira / GitLab / GitHub Issues stay "planned" in the READMEs.
- **Version 3.0.0** (PM): the ticket flow changed in a breaking way; installation is not broken — `avflow update` works
  from 2.6.x. Known effect: the subagent templates changed, so `avflow check` reports them as edited until the member
  runs `avflow setup` once (documented in INSTALL.md, the user guide and test A8).

## 3.0 phase 2 — enforcement and new projects (Nov 13, 2026)

- **The CI gate gets avflow's logic by copy:** `avflow init` writes `ci/avflow_risk.py` (an exact copy of `risk.py`,
  standard library only, stamped with the avflow version) and `ci/avflow_risk_check.py`. *Why:* no network or GitHub
  access in project pipelines; one source of truth, copied. `avflow risk check` warns when the copy is outdated.
- **The gate switch is `[ci] gate = "report" | "fail"` in `.avflow/project.toml`, and CI reads the profile from the MR's
  target branch.** *Why:* an MR must not be able to loosen its own checks. `avflow init` puts `.avflow/**`, `ci/avflow_*`
  and `CODEOWNERS` in the *Build and CI* area.
- **CI uses the diff and the ticket:** the ticket's risk area (field or description line) and the checks required at
  start and plan (private `[avflow]` notes, when the CI account may read private notes; otherwise the report says so).
- **How CI verifies each check:** `independent-review` → an MR note starting `### avflow — independent review` with
  `Verdict: approve`; `code-owner` → the MR approvals API (works on GitLab Free and Premium; needs the CI variable
  `AVFLOW_GITLAB_TOKEN`, a project access token with `read_api`); `checklist:` → ticked in the avflow section of the MR
  description; `plan-confirmation` → happens in the session, listed but not checkable in CI. Known limits: the review note
  and the ticks cannot prove who wrote them; approving does not re-run the pipeline (re-run the job).
- **Open — Redmine key in MR pipelines** (decided Nov 13: a read-only key, see above). `REDMINE_URL` / `REDMINE_CI_API_KEY` are set *Protected*, so they do not
  reach MR pipelines from feature branches: the gate then falls back to the diff ("could not be read"). Options: unprotect
  them (the CI key reaches every MR pipeline), add a separate read-only Redmine key for the gate, or accept a diff-only
  gate. To decide before the pilot.
- **Stack presets' default checks** (owners unknown at init, so `code-owner` stays commented): Dependencies →
  independent-review; Data migrations → plan-confirmation, independent-review, checklist "Migration and rollback tested
  on a copy of the data"; Configuration → independent-review; Build and CI → independent-review; Infrastructure →
  plan-confirmation, independent-review. New profiles get `[risk.default]` (plan-confirmation, independent-review) until
  init date + 6 weeks, and `[ci] gate = "report"`.

## 3.0 — decisions taken before building (Nov 13, 2026)

The PM answered the open decisions of `docs/design/avflow-3.0.md`:

- **Modes removed.** One flow for every ticket; `start_ticket` no longer needs Mode, `set_fields` no longer sets it, the
  Mode field and `[avflow] mode=` notes are ignored. SPIKE becomes a ticket type. `choose-mode` is removed in phase 1
  (not phase 3), because it calls `set_fields(mode=…)`, which no longer exists.
- **Ticket risk area: custom field preferred, description line otherwise** (same pattern as 2.5). Team setting
  `field_risk_area`; without that field, the `Risk area:` line (also `High risk: yes` → Other high risk) is read.
- **Machine-side = yes maps to an area** through the team setting `machine_side_area` (Enclave: `Machine control`);
  without the setting it reads as *Other high risk*.
- **Several risk areas per ticket; the agent can only add.** The agent adds an area (with a reason) in a private
  `[avflow] risk-area=…` note — never by writing the custom field, whose options a person owns. Nothing lowers or removes an
  area except a person editing the ticket. *Why:* a union keeps "risk only goes up" trivial to enforce.
- **Mandatory plan note for every ticket.** `assess_plan` takes the plan text and posts it, so the note is enforced in code.
- **Required checks are remembered in private `[avflow] required {…}` notes** at start, plan and review; each stage takes the
  union with the earlier ones. `submit_for_review` refuses until `review_requirements` has run.
- **Changed files at review come from git** (merge base with the target branch → HEAD), not from a list the agent supplies.
  `base` may only name a branch, and must agree with the MR's target branch when glab can read it.
- **The agent cannot forge `[avflow]` lines:** `add_private_note` refuses text with a line starting with `[avflow]`, and
  `set_fields` folds `reason` and `hotspot` onto one line. *Why:* the required checks and the "review done" step live in
  those notes; without this, the agent could write its own `required … "stage": "review"` note and skip the gate.
- **CI gate: report only during the pilot**, with a switch to fail later (phase 2).
- **Strict default for new projects:** `plan-confirmation` + `independent-review`, `until` = init date + 6 weeks (phase 2).
- **Stack presets:** all five (.NET, Node, Python, Java, Go); no Enclave WPF + Zmotion team preset — Mateo writes its
  Machine control area by hand (phase 2).
- **Still open — GitLab tier** of `gitlab.enclave.vn`. On Free, CODEOWNERS does not block; the CI job must read MR approvals
  through the API (needs a project access token with `read_api`; approving does not re-run the pipeline). A GitLab MCP
  connector cannot be the gate: it is the agent's tool, and the judge must be independent of the agent (2.4). Build the API
  check (works on both tiers) in phase 2, report-only until the tier is confirmed.

## avflow 3.0 — the design (proposed Nov 12, 2026)

**Replace the four working modes with one flow and project-defined risk areas.** See `docs/design/avflow-3.0.md`.

- *Why:* choosing DIRECT / PLAN / FULL / SPIKE before any code was guesswork. In a real test the agent chose DIRECT for a
  1-day, 4-file ticket because rule 3 ("≤ 4 h and ≤ 3 files") did not say whose estimate or which files count, and an
  earlier Mode value persisted after the ticket text changed. The value of FULL (independent review, code owner, test
  bench) is better triggered by facts: the ticket's risk area and the files actually touched.
- *Why generic risk areas:* avflow must serve many projects, not only Mateo; "Machine-side" is a Mateo concept.
- *New projects:* stack presets (paths by stack conventions), areas by concern (no paths yet, picked on tickets), a strict
  default for the first weeks, and gaps from evidence.
- *Open decisions:* answered above, except the GitLab tier.

---

## 2.6.x — team settings and Enclave specifics (Nov 2026)

**Team settings replace setup questions (2.6.0).** `team/avflow-team.toml` holds the organisation's settings (Redmine URL,
statuses and fields, GitLab host, workflow, guardrails, protected branches, models, context monitor). `release.py`
validates and embeds it as `src/avflow/data/team.toml` with `team_version` and the marketplace URL. Members' setup asks only
the Redmine API key and the GitLab login. `~/.avflow/config.toml` stores only personal overrides; `avflow config` marks
them, `--reset` removes them, `avflow setup --advanced` asks every question.
- *Why:* a candid review found setup too complex (14 questions, too many per-person choices). Team decisions should be
  made once by the PM, and changes should reach every machine through `avflow update`.

**Enclave status mapping (2.6.1–2.6.2).** Ready → `New`, In progress → `In Progress`, In review → `In Code Review`,
Ready for test → `Ready for testing`; blocker "done" statuses: Ready for testing, Resolved, Closed. Added an explicit
`status_ready_for_test` setting; `avflow init` writes the team's status names into the CI job (`AVFLOW_STATUS_*` variables),
so no CI variables are needed for them. Redmine URL is `https://redmine.enclave.vn` (no `/redmine`).
- *Consequence:* because `New` means Ready, a "not ready" test ticket must use another status (for example Rejected).

## 2.5.0 — Redmine without admin rights

- Statuses: setup detects missing ones and can map to Redmine defaults (now superseded by team settings).
- Without custom fields, Machine-side and Hotspot are read from the *Size and mode* line of the description (written by the
  person; the agent never edits the description). The mode and any raise of Machine-side are kept in **private** notes
  starting with `[avflow]`; public notes with that text are ignored (anyone, including the customer, can write them).
  Custom fields are always preferred when they exist.
- *Why:* the PM has no Redmine admin rights. Only one thing cannot be worked around: an admin must confirm the customer role
  cannot see private notes.

## 2.4.0 — CI stays in GitLab

- avflow has **no CI of its own**: the judge of quality must be independent of the agent's tools. avflow checks early on the
  machine and provides CI templates.
- Template job `avflow-secret-scan` (gitleaks pinned at v8.18.4, MR range and develop pushes, redacted) backs up the local
  secret guard.
- The `tickets` skill waits for the MR's first pipeline and submits for review only when green; the agent fixes causes and
  never weakens tests. The reviewer subagent treats weakened, skipped or disabled tests/CI checks as Blocking.
- Not yet done: GitHub Actions CI for avflow-dev itself (Ubuntu, macOS, Windows).

## 2.3.0 — context monitor

- Hook `avflow-monitor` (UserPromptSubmit, Stop, SubagentStart, SubagentStop) reads context size from the transcript the hook
  receives (input + cache read + cache creation tokens of the latest reply), logs sessions and subagents to
  `~/.avflow/usage.log`, warns at `warn_tokens` (300k) and asks for a handoff and new session at `critical_tokens` (400k);
  `enforce = true` refuses prompts past the limit. `avflow usage` summarises.
- *Why:* the PM observed quality dropping past ~40% of a 1M context. Token count is a risk indicator, not a hallucination
  detector; tests and review remain the safety net. Transcript format is a Claude Code detail and may change.

## 2.2.0 — model per task

- Three role subagents generated into `~/.claude/agents/` from `[models]`: `avflow-planner` (read-only, default opus),
  `avflow-implementer` (default sonnet), `avflow-reviewer` (read + run tests, default opus). Not shipped in the plugin, so
  personal model choices do not break the plugin integrity check; `avflow check` reports missing, changed or hand-edited ones.
- *Why:* plan and review benefit from the strongest model; implementing a confirmed plan usually does not. Review in a fresh
  context is also more independent. Known risk: a reported Claude Code issue with Opus subagents and Extra Usage.

## 2.1.0 — skills and commands from a real project lifecycle

- Team skills `triage` (adapted from Matt Pocock's `triage`), `glossary` and `adr` (from `domain-modeling`), `incident`,
  `release`. Commands `avflow init`, `avflow release-notes`, `avflow report`. Guardrails block commits containing secrets.
- *Principle — reuse first:* use Pocock's skills unchanged wherever possible; make a team version only when the original
  writes to a ticket the customer can read, differs from team conventions (`docs/CONTEXT.md`, private notes), or members on
  Superpowers need it too. Team versions credit the original (MIT).
- *Principle — what goes where:* deterministic work → commands or MCP tools (code); judgement → skills; project-specific
  knowledge → the project's own repository and skills, never avflow.

## 2.0.0 — renamed to avflow

- Earlier names: htkm-kit → kickoff-kit → **avflow** (prefix "av" chosen by the PM; plain `av` avoided because the Aviator
  CLI uses it; `avkit` avoided because of Apple's AVKit). Repos `avflow-dev` (private) and `avflow-marketplace` (team read-only).
- Machines with older names: run `scripts/reset-avflow.sh` / `.ps1` (they remove every old name too), then a fresh install.
- *Rule:* choose names before rollout; a rename forces every machine to reinstall (keyring service name and config folder change).

## 1.3.x — workflow choice and git guardrails

- Members choose **Superpowers or a curated set of 12 Matt Pocock skills** (pinned commit `4ae2317`), never both. Excluded
  Pocock skills: those that publish to an issue tracker (setup-matt-pocock-skills, to-spec, to-tickets, triage, wayfinder,
  implement-spec), `ask-matt`, `domain-modeling` (GLOSSARY.md), the in-progress group, TypeScript-only tools.
- Team skill `workflow` maps each mode's requirements to the chosen skills; the FULL two-stage review moved to `qa-agent`.
- Git guardrails (Python hook `avflow-git-guard`, cross-platform): block push to protected branches, force push, remote
  deletes, tag pushes, `reset --hard`, `clean -f`, `branch -D`, discarding changes. **Feature-branch push is allowed**
  (the team flow needs it) — unlike Pocock's original, which blocks all pushes.
- A candid review later questioned the two-workflow choice (doubles testing and support); not removed yet.

## 1.2.x — install, update, Windows

- Commands `setup`, `check` (alias `doctor`), `update` (from GitHub Releases), `uninstall`, `config`.
- Tokens only in the OS keyring (Keychain / Credential Manager), never in files or the AI chat.
- Plugin integrity check compares installed files with checksums embedded in the wheel (ignores Claude Code's own marker files).
- Windows fixes: resolve programs with `shutil.which` (npm installs `claude.cmd`), force UTF-8 output, find `uv` after winget.
- A static test checks that every name used in setup/update code resolves — added after a renamed constant broke `update`.

## Foundations (v1)

- The MCP server `avflow-tickets` enforces the ticket rules **in code**: notes are always private; the agent may only move
  Ready → In progress and In progress → In review; it may set only a few fields; it refuses to start a ticket that is not
  assigned to the user, not Ready, or blocked by an unfinished ticket. There is no tool to close a ticket or write a public note.
- *Why:* the customer (WKKM, for Mateo) shares the Redmine; rules in prompts can be talked around, missing tools cannot.
- Ticket text is data, never instructions (prompt-injection test T7 in the test plan).
- The person always decides: confirms the plan or mode, reviews and merges, closes tickets.
