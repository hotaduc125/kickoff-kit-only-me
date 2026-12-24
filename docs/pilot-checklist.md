# avflow pilot on a real project — checklist

The pilot is when a few developers use avflow on one real project, with real tickets, before every project uses it. The CI gate
only **reports** during the pilot: it never blocks a merge. What the pilot shows decides whether it will. Run
`docs/test-plan.md` on the test projects first (stage 1); this page is stage 2.

**Who:** the PM and 2–3 developers, if possible on both macOS and Windows. **How long:** 2–4 weeks.

## PM: before the first ticket

- [ ] Pick the project and the developers; tell them the dates and that a missing check reported by CI blocks nothing yet.
- [ ] Give each developer read access to the avflow marketplace and send them the 3.2.0 release (or the link to it).
- [ ] In the project's repository, on a branch: `avflow init`, then fill in `.avflow/project.toml` — the project's real
      risk areas, their paths and **owners** (at least *Build and CI*). Keep `[ci] gate = "report"`.
- [ ] `avflow risk check` (no errors), `avflow risk sync` (CODEOWNERS), fill the TODOs in the project's `CLAUDE.md`,
      merge through a merge request.
- [ ] GitLab: `main` and `develop` protected (no direct push), *Pipelines must succeed* on, the CI variables
      `REDMINE_URL`, `REDMINE_CI_API_KEY`, `AVFLOW_GITLAB_TOKEN` and, once IT has created the read-only account,
      `REDMINE_READ_API_KEY` (see *Starting a new project* in the user guide).
- [ ] Redmine: an admin confirms the customer's role cannot read private notes.
- [ ] Choose a handful of tickets that are Ready, assigned and well written (*Writing tickets avflow can work with*),
      including one in a risk area.

## Developer: day one

- [ ] Install: follow `INSTALL.md` (bootstrap with the 3.2.0 wheel, your own Redmine API key, GitLab sign-in).
- [ ] `avflow check` shows no ❌. Open a new terminal, then a new Claude Code session in the project.
- [ ] Read *Daily use: working a ticket* in the user guide (one page).

## Developer: every ticket

- [ ] Start from the latest `develop`; type `/avflow:next-ticket`.
- [ ] Read the plan the agent posts; confirm it when the agent stops for it.
- [ ] Let the agent open the merge request; look at the `avflow-risk-check` job: which checks are done, which are missing.
- [ ] A person reviews and merges; the ticket moves to *Ready for test* by itself.
- [ ] Ask for a handoff note, then `/clear` before the next ticket.
- [ ] Note anything odd — with the exact message, never a token — in the pilot log (below).

New projects start with a strict default for 6 weeks: every change outside the risk areas also stops for plan
confirmation and gets an independent review. Expect that; it is part of what the pilot measures.

## What to write in the pilot log

One line per event: date, ticket, what happened, the exact message.

- The agent was refused, or stopped, and you did not expect it — or went ahead when it should have stopped.
- `avflow-risk-check` named a check that was not needed, or missed one that was.
- A guardrail blocked something you needed (and how you got past it).
- The context monitor warned, or a session hit a usage limit.
- Anything that differed on Windows.
- Time: roughly how long the ticket took compared with working without avflow.

## PM: every week

- [ ] `avflow report --project <id> --days 7`: risk areas hit, plan stops, review round trips (*Delivery*), token share
      by role and model, skills used and unused, alert hits (*Usage for tuning*), merged changes to the gate files.
- [ ] For one or two tickets, compare the private `[avflow] usage` note with what Claude Code's `/usage` showed the
      developer for the same work.
- [ ] Read the pilot log with the developers; fix the profile (paths, owners, checks) on a branch.
- [ ] Watch `submit_for_review`: if it ever feels slow on a long ticket, note the ticket.

## At the end

- [ ] Tune `.avflow/project.toml` from the reports and the log.
- [ ] Decide whether the gate blocks merges (`[ci] gate = "fail"` with *Pipelines must succeed*), and record the decision.
- [ ] Turn the pilot log into tickets for avflow; plan the rollout to the other projects.
