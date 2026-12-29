# Changelog

What changed in each avflow release, newest first. Why things changed is in `docs/decisions.md`; releases before
3.0.0 are described there by version.

## 3.3.0 — Dec 29, 2026

### Changed

- **`submit_for_review` refuses without the independent review.** When the ticket's required checks include
  `independent-review`, the merge request must have an approving review note (not a system note, starting
  `### avflow — independent review`, with a `Verdict: approve` line — the same test as the CI gate) before the ticket
  moves to In review. Without one, or when the merge request's notes cannot be read, the tool refuses and says what to
  do. Nothing changes for tickets that do not need the check. No project change is needed (no `avflow init --update-ci`).

## 3.2.0 — Dec 24, 2026

The CI gate's own files. Upgrading: `avflow update`, then in each project repository run `avflow init --update-ci` on a
branch and merge the result (`avflow update` does not change project repositories). Run `avflow risk check`: it names
the change to the *Build and CI* checks (`code-owner`) and the owners to set. Until a project runs `--update-ci`, its
pipeline keeps the old job, which runs the script from the merge request's own branch. Rollout order: members still on 3.1 treat `code-owner` without owners as a profile
problem (`start_ticket` refuses their tickets), and a target branch still holding the old `ci/avflow_risk.py` passes
such a profile, so update every member (`avflow update`) and run `avflow init --update-ci` in the project before
running `avflow init` for a new project or giving *Build and CI* `code-owner` without owners.

### Changed

- `~/.avflow/sessions.json` keeps entries for **60 days** (it was 7), and the session guard records every
  `start_ticket` even when `one_ticket_per_session = false`, so usage can be linked to tickets.
- **The CI job runs the target branch's copy of the gate.** `avflow-risk-check` fetches the target branch and runs its
  `ci/avflow_risk_check.py` and `ci/avflow_risk.py`, so a merge request that edits the gate script cannot pass itself.
  If the target has no copy yet (the first merge request that adds avflow) the branch copy runs and the log says so; if
  the fetch fails, the branch copy runs and the log says *could not fetch <target>*.
- **Stack presets are version 2: *Build and CI* needs `code-owner`.** A person approves changes to the pipeline, the
  profile, the avflow CI scripts and CODEOWNERS.
- A `code-owner` check on an area **without owners** is now a warning (it was an error that stopped the ticket). In CI
  such an area counts as *unknown* and blocks the merge when `[ci] gate = "fail"`.

### Added

- The job prints a `Gate files:` line when a merge request changes the pipeline, the profile, the avflow scripts or
  CODEOWNERS, and where the gate script came from.
- `avflow report` lists merged merge requests that changed those gate files, so the PM sees them after the fact.
- `avflow init` and `avflow risk check` warn when the profile does not cover the gate files, when `code-owner` areas
  have no owners, and (risk check) when a profile written from preset v1 lacks the *Build and CI* `code-owner` check.
- **Usage per ticket.** `submit_for_review` writes a private `[avflow] usage` note with token counts per role and model,
  skills used, questions to the person, threshold hits and peak context, read from the Claude Code transcripts of the
  sessions that worked on the ticket. Counts only, no paths or content. It never blocks the submit: a failure is
  reported in the tool result (`usage: not recorded: …`). A re-submit writes a new cumulative note. The agent cannot
  write such a note.
- **`avflow report` has two new sections.** *Delivery*: lead time to In review and to Ready for test, review round
  trips and plan stops. *Usage for tuning*: tokens per ticket, role by model, high-risk vs standard tickets, skills that
  ran (and installed ones that ran on no ticket), tickets that reached the context thresholds, questions, tickets
  without a note.
- The context monitor logs the transcript path and git branch of each main session in `usage.log`; the session guard
  stores the transcript path in `sessions.json`.
  The session-guard hook is installed only when at least one guard rule is on; with both rules off nothing is recorded
  in `sessions.json`, and sessions are then linked to a ticket by branch only.

Upgrading from 3.1: nothing to do. Tickets submitted before 3.2.0 show as "without a usage note" in the report.

## 3.1.0 — Dec 11, 2026

PM-only skills. Upgrading: `avflow update` (the PM releases with `--pm-publish-to`, see below). Nothing to do in project
repositories; a project `CLAUDE.md` written by an older `avflow init` still names `avflow:triage` and
`avflow:release` — harmless (members' agents simply do not find them), edit the line by hand if you like.

### Changed

- **`release`, `triage` and `ticket-writer` are PM skills now.** They moved from the `avflow` plugin to a new plugin,
  **`avflow-pm`**, published to a private marketplace that only PMs can read on GitHub (`pm_marketplace` in the team
  settings). Members lose the three skills with this update; the other seven skills and both commands are unchanged.
- The `workflow` and `incident` skills and the `CLAUDE.md` template no longer send the agent to the moved skills.

### Added

- **The PM plugin follows GitHub access.** `avflow setup`, `avflow setup --apply` and the first `avflow check` after an
  update install (and update) `avflow-pm` when the account can read the PM marketplace, and remove it when it cannot.
  When neither marketplace can be reached, nothing is removed.
- `avflow check` verifies the PM plugin's files against the release, like the `avflow` plugin; members see one ➖ line,
  *PM skills (avflow-pm): not installed*.
- `avflow config` shows `pm_marketplace`; `avflow uninstall` and the reset scripts also remove `avflow-pm`.
- `release.py --pm-publish-to <clone of the PM marketplace>` syncs, commits and tags the PM plugin (pushed with
  `--push`; no GitHub Release there). It is required whenever the team settings set `pm_marketplace`, and the PM
  plugin's version must match the other two.

## 3.0.5 — Nov 28, 2026

Hotfix. Upgrading: `avflow update`, then in each project repository run `avflow init --update-ci` on a branch and merge
the result (`avflow update` does not change files in project repositories).

### Fixed

- **Tickets stayed *In review* after a merge** in projects set up with an older avflow: their `.gitlab-ci.avflow.yml`
  had no `AVFLOW_STATUS_*` variables (added in 2.6.1), so `avflow-ready-for-test` looked for the generic status
  "Ready for test", did not find it and failed in the `develop` pipeline.

### Added

- **`avflow init --update-ci`** rewrites only the avflow CI files — `.gitlab-ci.avflow.yml` and `ci/avflow_*.py` — from
  this avflow and the team's status and field names. `CLAUDE.md`, the risk profile, CODEOWNERS and the project's own
  `.gitlab-ci.yml` are not touched. It also replaces the hand edit that 3.0.3 asked for.
- **Out-of-date CI files are reported:** `avflow init` (without `--force`) and `avflow risk check` warn when a
  project's avflow CI files are missing or differ from this avflow, even in a project without a risk profile.
  `.gitlab-ci.avflow.yml` now starts with the avflow version that wrote it.
- **`avflow-ready-for-test` explains a missing status:** it lists the statuses Redmine has, says when the CI file has
  no `AVFLOW_STATUS_*` variables, and points to `avflow init --update-ci`. A wrong *In review* name now fails the job
  too, instead of leaving every ticket unchanged.

## 3.0.4 — Nov 21, 2026

Hotfix. Upgrading: `avflow update`.

### Fixed

- **`avflow report`, `avflow risk suggest` and `avflow release-notes` showed a Python traceback** when the ticket
  system returned an error, most often when `--project` was not a project identifier (for example the display name).
  They now print a short message; for an unknown project they say to use the identifier (the short name in the
  project's URL) and list the projects your account can see.
- `avflow report` now URL-encodes the date in its GitLab merge-request query (the `+` of the time zone was sent as-is).

## 3.0.3 — Nov 20, 2026

Hotfix. Upgrading: `avflow update`. Projects already set up with avflow must also fix their
`.gitlab-ci.avflow.yml` by hand (below): `avflow update` does not change files in project repositories.

### Fixed

- **`avflow-mr-title` failed on every merge request:** the script line was not quoted, so YAML read ` #` in
  `'refs #[0-9]+'` as a comment and the shell got an unterminated quote. The line is now quoted. Projects set up with
  an earlier version: in `.gitlab-ci.avflow.yml`, replace the `avflow-mr-title` script line with
  `- 'echo "$CI_MERGE_REQUEST_TITLE" | grep -Eiq "refs #[0-9]+" || (echo "MR title must contain Refs #<ticket-id>"; exit 1)'`
  (do not use `avflow init --force` for this: it also overwrites the project's `CLAUDE.md`).

## 3.0.2 — Nov 20, 2026

Upgrading from 3.0.x: `avflow update`, then open a new Claude Code session — no setup needed. The first `avflow check`
after the update applies the new team settings on its own.

### Changed

- **Update applies the team settings without questions:** the first `avflow check` after an update regenerates the
  role subagents and re-registers permissions and hooks for the new version, without touching the token, then says
  to open a new Claude Code session. `avflow setup --apply` does the same on demand. No more *"edited by hand"* after a
  release that changes the subagents.
- **Cheaper models by default:** the planner now uses **Sonnet** (it runs for every ticket); the implementer stays on
  Sonnet and the reviewer on Opus. Personal overrides are kept.
- **Smaller context thresholds:** warn at 150k tokens, limit at 250k (were 300k / 400k).

### Added

- **One ticket per session:** starting a second ticket in the same Claude Code session is refused — *"This session is
  working on #12. Type /clear or open a new session to work on #15."* Reading other tickets still works; a refused start
  does not count. The `tickets` skill ends each ticket with "/clear before the next ticket".
- **No large files read whole:** the agent may not read a file over 200 KB without a range; it searches with Grep and
  reads only the part it needs. Images, PDFs and notebooks are exempt.
- Both rules are team settings (`[guards]`, on by default) in a new hook, `avflow-session-guard`.
- **`avflow usage` daily totals** for this machine (sessions, turns, subagent calls, context carried — an estimate).
  `avflow check` reminds you that `/usage` in Claude Code shows the plan's 5-hour and weekly limits.
- **User guide: "When you hit a limit"** — what to do for the Opus, 5-hour and weekly limits.

### Fixed

- **No pipeline in a new project:** every avflow CI job is in the `.pre` / `.post` stages, and GitLab creates no
  pipeline whose jobs are all there — so in a project that had no build or test jobs yet, merge requests got no
  pipeline (and *Ready for test* never ran after a merge). `avflow init` now writes `.gitlab-ci.yml` with a placeholder
  job `build-and-test` (stage `test`, on merge requests and pushes to `develop`) to replace with the project's own
  jobs. `avflow init` and `avflow risk check` warn when an existing `.gitlab-ci.yml` has no job outside `.pre` / `.post`.
  Projects set up with 3.0.0–3.0.1 and no build jobs of their own: add one job in a normal stage.

### Security

- **Stored tokens cannot be read by the agent:** setup now denies commands that read the OS keyring or CLI tokens
  (`security find-generic-password`, `dump-keychain`, `cmdkey`, `secret-tool`, `keyring get`, `git credential fill`,
  `gh auth token`, `glab config get token`, …) in Claude Code's permissions, and the guardrails hook blocks them too —
  including keyring access in inline code and any command that sends `X-Redmine-API-Key`.
- **Guardrails see nested commands:** `bash -c`, `sh -c`, `cmd /c`, `pwsh -Command` (also encoded), `python -c`,
  `node -e`, `eval`, `env`, `sudo`, `xargs`, `$( … )`, backticks, subshells, `echo … | sh`, and git / `gh` / `glab`
  aliases (`git p` = `push --force`) are evaluated like the plain command.
- The hooks guard against mistakes and injected instructions; they are not a security boundary (a script written to a
  file and then run is not inspected).

## 3.0.1 — Nov 15, 2026

Upgrading from 3.0.0: `avflow update` — no setup needed. From 2.6.x: follow the 3.0.0 steps below.

### Security

- **Git guardrails cover `gh` and `glab`:** the agent may not merge a merge request (`gh pr merge`, `glab mr merge` /
  `accept`), approve one (`glab mr approve`, `gh pr review --approve`), or delete a repository, release, branch or branch
  protection — also through `gh api` / `glab api`. The agent runs these CLIs as the person, so its approval would count
  as theirs. Viewing, notes, diffs, CI status and creating merge requests still work. Members get it with
  `avflow update`; no setup needed.

## 3.0.0 — Nov 13, 2026

avflow 3.0 replaces the four working modes with **one ticket flow**, and lets **each project define its own risk
areas**. A change gets extra checks only when it is actually risky — judged from the ticket, the plan and the files it
changes.

### Upgrading from 2.6.x

1. `avflow update`
2. `avflow setup` once — the role subagents changed; until then `avflow check` reports them as *"edited by hand"*.
3. Open a new Claude Code session.
4. **Projects** (once, on a feature branch): `avflow init`, describe the project's risk areas in
   `.avflow/project.toml`, `avflow risk check`, `avflow risk sync`, merge.
5. **Open tickets:** set a **Risk area** on any ticket that relied on *Machine-side = yes* — that field is no longer
   read.

### Breaking changes

- **Modes removed:** DIRECT / PLAN / FULL / SPIKE and the `choose-mode` skill are gone. The *Mode* field and old
  `mode=` notes are ignored.
- **Machine-side removed:** the field, the description line and old notes are no longer read. Use **Risk area**.
- `start_ticket` no longer takes or proposes a mode; `submit_for_review` requires `review_requirements` first.

### Added

- **One ticket flow:** start → short plan (every ticket) → confirmation only when risky → implement tests first →
  merge request with a green pipeline → required checks → a person reviews and merges.
- **Risk areas per project** in `.avflow/project.toml`: paths, owners and checks per area; `[risk.other]` for "risky,
  no area yet"; `[risk.default]` as an optional strict default for new projects, with an end date.
- **Four required checks:** `plan-confirmation` (stop after the plan until you confirm), `independent-review` (fresh
  reviewer subagent, verdict posted on the merge request), `code-owner` (an area owner approves), `checklist:<text>`
  (a box a person ticks in the merge request).
- **Risk is checked three times and only goes up:** the ticket's risk area at start, the planned files
  (`assess_plan`), the diff (`review_requirements`).
- **New tools:** `assess_plan` (posts the plan privately, decides whether to stop) and `review_requirements` (final
  checks, writes the checklist into the merge request).
- **CI gate `avflow-risk-check`:** on every merge request, reads the profile from the target branch, matches the
  changed files, verifies the review note, owner approvals and checklist ticks. `report` (pilot default) or `fail`.
  Works on GitLab Free.
- **Commands:** `avflow risk check` (validate), `avflow risk files` (which areas and checks apply to given files),
  `avflow risk sync` (regenerate the CODEOWNERS block), `avflow risk suggest` (propose paths from profile gaps).
- **Stack presets in `avflow init`:** .NET, Node, Python, Java, Go — detected from the repository (or `--stack`),
  written as a starting profile.
- **CODEOWNERS generated from the risk areas**, so checks and owners cannot drift apart.
- **`avflow report` risk section:** share of high-risk changes, areas by where the risk was found, areas found only at
  review, profile gaps.
- **Release notes** mark tickets by risk area, e.g. **[Payments]**.
- **`CLAUDE.md` template:** new section *Test environments and languages*, read by the team skills.
- **Project skills:** a project can add its own skills (`.claude/skills/<project>-…/`); the team skills use them.
- **`REDMINE_READ_API_KEY`:** optional read-only Redmine key so the CI gate can read tickets in merge request pipelines.

### Changed

- **Team skills use generic words** (risk area, test environment, the customer's environment); nothing in avflow names
  a project or customer, enforced by a test.
- **Role subagents** (planner, implementer, reviewer) work from risk areas instead of "sensitive paths".
- **`/avflow:next-ticket`** starts the ticket and posts the plan; it stops only when the plan needs your confirmation.
- **`REDMINE_URL`** no longer needs to be protected in GitLab.

### Security

- The agent cannot forge `[avflow]` lines; only private notes count.
- The review is always compared against the merge request's target branch.
- A risk area can be added but never removed by the agent.
- The CI gate's ticket-reading key can be read-only, so the write key stays protected.

### Known issues

- Not yet run against the real Redmine and GitLab (the pilot covers it).
- Windows: `docs/WINDOWS_TEST.md` is updated but not yet run on a Windows PC.
- `avflow init` does not update CI scripts in projects that already have them.
