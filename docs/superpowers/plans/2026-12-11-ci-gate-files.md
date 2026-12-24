# The CI gate's own files — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An MR can no longer weaken the avflow CI gate by editing the gate script; changes to the gate or the pipeline are printed by the job, listed in `avflow report`, warned about locally, and (by default for new profiles) need a code owner's approval.

**Architecture:** The `avflow-risk-check` job runs the **target branch's** copies of `ci/avflow_risk_check.py` and `ci/avflow_risk.py` from a temp directory (branch copy only when the target has none). `risk.py` gains one definition of "gate files" (`GATE_FILES`, `gate_files`, `gate_coverage_gaps`) used by the CI script, `avflow init` / `avflow risk check` and `avflow report`. The shared preset's "Build and CI" area gains `code-owner` (preset `version = 2`); `code-owner` without owners becomes a warning instead of a problem, so a fresh profile stays valid.

**Tech Stack:** Python 3 (standard library in the CI files), pytest, GitLab CI YAML (POSIX `sh` in `python:3.12-slim`), `glab api` for the report.

**Spec:** `docs/design/usage-metrics-and-gate-files.md` — Part 2 (approved by the PM, Dec 10, 2026). Read it with this plan.

## Global Constraints

- Branch `usage-metrics-gate` (check `git branch --show-current` before every commit; never commit on `main`). Do not add `package/uv.lock` or `.DS_Store`.
- Do **not** bump the version (four places); the CHANGELOG section is `## 3.2.0 — unreleased`.
- The CI files (`templates/ci/*.py`, `risk.py` — copied to `ci/avflow_risk.py`) stay **standard library only**.
- Gate files (spec, Part 2 §3): `.gitlab-ci*.yml`, `.avflow/**`, `ci/avflow_*`, `CODEOWNERS` — as globs: `.gitlab-ci.yml`, `.gitlab-ci.*.yml`, `.avflow/**`, `ci/avflow_*`, `CODEOWNERS`, `.gitlab/CODEOWNERS`, `docs/CODEOWNERS`.
- The shared preset's "Build and CI" checks become exactly `["independent-review", "code-owner"]`; `data/presets.toml` `version = 2`.
- The report's MR lookup keeps the same 50-MR cap as the pipeline lookup.
- Projects get the new YAML only through `avflow init --update-ci` (`avflow update` never touches project repositories); the existing staleness warning must fire for every project set up before this change.
- Generic: no project or customer words in templates, messages or docs examples (`tests/test_skill_words.py`).
- Cross-platform: path handling through `risk.norm_path` / `glob_match` (backslashes); shell tests skip where `sh` or `git` is missing (Windows).
- Tests: `cd package && python3 -m pytest -q` green after every task (766 pass at the start).

## Review Focus

- **Target branch has only one of the two gate files** (e.g. `ci/avflow_risk_check.py` but no `ci/avflow_risk.py`): the job must not mix a target script with a branch module — it runs both branch copies and says so (Task 5 test `test_job_never_mixes_target_and_branch_copies`).
- **The MR edits the gate script to print "all ok"**: the job output must come from the target copy (Task 5 test `test_job_runs_the_target_branch_gate_script`).
- **Existing project with preset_version 1 and no stack** (`presets = []`): it still must hear that "Build and CI" now wants `code-owner` — `preset_check_drift` must not require `presets` to be non-empty (Task 3 test `test_check_drift_reaches_profiles_without_a_stack`).
- **Profile whose "Build and CI" has `code-owner` but no owners, gate = "fail"**: the CI job must report it as not verifiable (blocking), not "missing an approval from nobody", and not "profile has problems → pass" (Task 4 test `test_code_owner_without_owners_is_unknown_and_blocks_in_fail_mode`).
- **Windows-style or `./`-prefixed paths in the changed-files list / MR changes**: still recognised as gate files (Task 2 test `test_gate_files_normalises_paths`).

---

### Task 1: Commit the approved design and the two plans

**Files:**
- Add: `docs/design/usage-metrics-and-gate-files.md` (untracked, approved Dec 10, 2026)
- Add: `docs/superpowers/plans/2026-12-11-ci-gate-files.md`, `docs/superpowers/plans/2026-12-11-usage-and-delivery-metrics.md`

**Interfaces:** none.

- [ ] **Step 1: Check the branch and what is staged**

Run: `git branch --show-current && git status --short`
Expected: `usage-metrics-gate`; untracked design and plans; `package/uv.lock` and `.DS_Store` must stay unstaged.

- [ ] **Step 2: Update the design's status line** to `Status: approved by the PM · Dec 10, 2026 · planned Dec 11, 2026 (docs/superpowers/plans/2026-12-11-*.md)`.

- [ ] **Step 3: Commit**

```bash
git add docs/design/usage-metrics-and-gate-files.md docs/superpowers/plans/2026-12-11-ci-gate-files.md docs/superpowers/plans/2026-12-11-usage-and-delivery-metrics.md
git commit -m "docs: design and plans for usage metrics and the CI gate's own files"
```

---

### Task 2: One definition of "gate files" in `risk.py`

**Files:**
- Modify: `package/src/avflow/risk.py` (new section after `preset_drift`)
- Test: `package/tests/test_risk.py`

**Interfaces:**
- Produces:
  - `GATE_FILES: tuple[str, ...] = (".gitlab-ci.yml", ".gitlab-ci.*.yml", ".avflow/**", "ci/avflow_*", "CODEOWNERS", ".gitlab/CODEOWNERS", "docs/CODEOWNERS")`
  - `GATE_SAMPLES: tuple[str, ...] = (".gitlab-ci.yml", ".gitlab-ci.avflow.yml", ".avflow/project.toml", "ci/avflow_risk_check.py", "ci/avflow_risk.py", "CODEOWNERS")` — representative real files used for the coverage check
  - `gate_files(files: list[str]) -> list[str]` — the given files (normalised with `norm_path`, input order, no duplicates) that match any `GATE_FILES` glob
  - `gate_coverage_gaps(profile: Profile) -> list[str]` — the `GATE_SAMPLES` no area's `paths` match

- [ ] **Step 1: Write the failing tests**

```python
def test_gate_files_picks_pipeline_profile_scripts_and_codeowners():
    files = ["src/a.py", ".gitlab-ci.yml", ".gitlab-ci.avflow.yml", ".avflow/project.toml",
             "ci/avflow_risk_check.py", "ci/build.sh", "CODEOWNERS", "docs/CODEOWNERS", "README.md"]
    assert risk.gate_files(files) == [".gitlab-ci.yml", ".gitlab-ci.avflow.yml", ".avflow/project.toml",
                                      "ci/avflow_risk_check.py", "CODEOWNERS", "docs/CODEOWNERS"]

def test_gate_files_normalises_paths():
    assert risk.gate_files(["ci\\avflow_risk.py", "./.gitlab-ci.yml"]) == ["ci/avflow_risk.py", ".gitlab-ci.yml"]

def test_gate_coverage_of_a_rendered_profile_is_complete():
    assert risk.gate_coverage_gaps(risk.parse(risk.render_profile("x", []))) == []

def test_gate_coverage_gaps_when_build_and_ci_is_narrowed_or_removed():
    narrowed = '[[risk.area]]\nname = "Build and CI"\npaths = [".gitlab-ci.yml"]\nchecks = ["independent-review"]'
    assert risk.gate_coverage_gaps(risk.parse(narrowed)) == [".gitlab-ci.avflow.yml", ".avflow/project.toml",
                                                             "ci/avflow_risk_check.py", "ci/avflow_risk.py", "CODEOWNERS"]
    assert risk.gate_coverage_gaps(risk.parse("")) == list(risk.GATE_SAMPLES)
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_risk.py -q -k gate`
Expected: FAIL — `AttributeError: module 'avflow.risk' has no attribute 'gate_files'`.

- [ ] **Step 3: Implement** the two constants and two functions in `risk.py` with `glob_match` (any area, any path).

- [ ] **Step 4: Run to verify they pass**, then the whole suite.

Run: `cd package && python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/risk.py package/tests/test_risk.py
git commit -m "risk: one definition of the CI gate's own files"
```

---

### Task 3: "Build and CI" needs a code owner (preset version 2)

**Files:**
- Modify: `package/src/avflow/data/presets.toml` (`version = 2`; `[checks] ci = ["independent-review", "code-owner"]`)
- Modify: `package/src/avflow/risk.py` — `parse()` (line ~360), `render_profile()` (owners comment line ~528), new `preset_check_drift()` next to `preset_drift()`
- Modify: `examples/avflow-sandbox/avflow-profile.example.toml` (`preset_version = 2`; header comment no longer lists "code-owner on Build and CI" as a difference)
- Test: `package/tests/test_presets.py`, `package/tests/test_risk.py`, `package/tests/test_risk_cli.py`, `package/tests/test_examples.py`

**Interfaces:**
- Consumes: nothing from Task 2.
- Produces:
  - `parse()`: an area with `code-owner` and no `owners` adds to `Profile.warnings` (no longer `problems`) the text `"{where}: 'code-owner' needs owners — until they are set, the CI job cannot verify the approval (for example owners = [\"@lead\"])"`
  - `preset_check_drift(profile: Profile, presets: dict | None = None) -> dict[str, list[str]]` — area name → checks the current preset gives that area and the profile's area of the same name lacks; only when `profile.preset_version is not None and < presets["version"]`; works with `profile.presets == []` (the shared areas apply to every project); areas the project removed are skipped.

- [ ] **Step 1: Write the failing tests**

In `test_presets.py`, extend `test_rendered_profile_is_valid_and_has_the_agreed_defaults`:
```python
    assert a["Build and CI"].checks == ["independent-review", "code-owner"] and a["Build and CI"].owners == []
    assert any("Build and CI" in w and "owners" in w for w in p.warnings)
```
New tests:
```python
def test_check_drift_names_code_owner_for_profiles_of_preset_version_1():
    p = risk.parse('[project]\npresets = ["node"]\npreset_version = 1\n'
                   '[[risk.area]]\nname = "Build and CI"\npaths = ["ci/avflow_*"]\nchecks = ["independent-review"]')
    assert risk.preset_check_drift(p) == {"Build and CI": ["code-owner"]}

def test_check_drift_reaches_profiles_without_a_stack():
    p = risk.parse('[project]\npresets = []\npreset_version = 1\n'
                   '[[risk.area]]\nname = "Build and CI"\npaths = ["ci/avflow_*"]\nchecks = ["independent-review"]')
    assert risk.preset_check_drift(p) == {"Build and CI": ["code-owner"]}

def test_check_drift_is_quiet_for_current_profiles_and_removed_areas():
    assert risk.preset_check_drift(risk.parse(risk.render_profile("x", ["node"]))) == {}
    assert risk.preset_check_drift(risk.parse('[project]\npreset_version = 1\n')) == {}
```
In `test_risk.py`: remove the `("…checks = [\"code-owner\"]", "owners")` row from `test_problems` and add
```python
def test_code_owner_without_owners_is_a_warning_not_a_problem():
    p = risk.parse('[[risk.area]]\nname = "A"\npaths = ["x/**"]\nchecks = ["code-owner"]')
    assert p.problems == [] and any("owners" in w and "cannot verify" in w for w in p.warnings)
```
In `test_risk_cli.py`, `test_check_problems_fail` uses `checks = ["telepathy"]` and asserts `"unknown check"`; add
```python
def test_check_shows_the_owners_warning_and_passes(tmp_path, capsys):
    write(tmp_path, '[[risk.area]]\nname = "A"\npaths = ["x/**"]\nchecks = ["code-owner"]')
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 0
    assert "needs owners" in capsys.readouterr().out
```
In `test_examples.py`: `assert p.preset_version == risk.load_presets()["version"]`.

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_presets.py tests/test_risk.py tests/test_risk_cli.py tests/test_examples.py -q`
Expected: FAIL (checks are `["independent-review"]`, `preset_check_drift` undefined, code-owner still a problem).

- [ ] **Step 3: Implement** the preset change, the `parse()` move from `problems` to `warnings`, `preset_check_drift`, and in `render_profile` print, for an area whose checks contain `code-owner`, the owners line as `# owners = ["@username"]   # needed: a person approves these changes (code-owner); then run \`avflow risk sync\`` (other areas keep today's comment). Update the sandbox example.

- [ ] **Step 4: Run the suite**

Run: `cd package && python3 -m pytest -q`
Expected: all pass (the `fake_repo.SAMPLE` and CI fixtures already set owners).

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/data/presets.toml package/src/avflow/risk.py examples/avflow-sandbox/avflow-profile.example.toml package/tests/test_presets.py package/tests/test_risk.py package/tests/test_risk_cli.py package/tests/test_examples.py
git commit -m "presets v2: a code owner approves gate and pipeline changes"
```

---

### Task 4: The CI script says where it came from, names gate-file changes, and cannot verify an owner-less area

**Files:**
- Modify: `package/src/avflow/templates/ci/avflow_risk_check.py` — `main()` and the `code-owner` branch of `verify()`
- Test: `package/tests/test_ci_risk_check.py`

**Interfaces:**
- Consumes: `risk.gate_files(files)` (Task 2); `code-owner` without owners now parses without problems (Task 3).
- Produces: environment variable `AVFLOW_GATE_SCRIPT` read by `main()`: `"target"` or `"branch"` (set by the YAML in Task 5; absent → nothing printed about it). Output lines (exact prefixes, Task 5 and docs rely on them):
  - header gains ` · gate script from {target}` (`target`) or ` · gate script from this branch ({target} has none yet)` (`branch`)
  - `Gate files: this MR changes the avflow gate / the pipeline: {comma-separated files} — a code owner should approve it.` printed right after the "Risk areas" line when `risk.gate_files(files)` is non-empty
  - for a `code-owner` area with no owners: result `("unknown", "code-owner", f"{a.name}: no owners in the profile on {target} — set owners, then re-run this job")`

- [ ] **Step 1: Write the failing tests** (use the existing `World`; add `env_extra` / a profile variant as needed)

```python
def test_gate_file_changes_are_named():
    code, out = World(files=["src/a.py", ".gitlab-ci.avflow.yml", "ci/avflow_risk.py"]).run()
    line = next(l for l in out if l.startswith("Gate files:"))
    assert ".gitlab-ci.avflow.yml" in line and "ci/avflow_risk.py" in line and "src/a.py" not in line

def test_no_gate_line_for_ordinary_changes():
    _, out = World(files=["README.md"]).run()
    assert not any(l.startswith("Gate files:") for l in out)

@pytest.mark.parametrize("source,text", [("target", "gate script from develop"),
                                         ("branch", "gate script from this branch (develop has none yet)")])
def test_header_says_where_the_gate_script_came_from(source, text):
    w = World(); w.env["AVFLOW_GATE_SCRIPT"] = source
    assert text in w.run()[1][0]

def test_code_owner_without_owners_is_unknown_and_blocks_in_fail_mode():
    w = World(gate="fail", files=[".gitlab-ci.yml"])
    w.profile = '[ci]\ngate = "fail"\n[[risk.area]]\nname = "Build and CI"\npaths = [".gitlab-ci.yml"]\nchecks = ["code-owner"]'
    code, out = w.run()
    assert code == 1 and any("Build and CI: no owners in the profile on develop" in l for l in out)
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_ci_risk_check.py -q`
Expected: the four new tests FAIL.

- [ ] **Step 3: Implement** in `main()` and in `verify()` (skip `owners_usernames` when `a.owners` is empty).

- [ ] **Step 4: Run the suite** (`test_ci_files.py` stays green: `ci_files` is rendered from the template, so stamps stay current)

Run: `cd package && python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/templates/ci/avflow_risk_check.py package/tests/test_ci_risk_check.py
git commit -m "avflow-risk-check: name gate-file changes and the script's source"
```

---

### Task 5: The job runs the target branch's gate script

**Files:**
- Modify: `package/src/avflow/templates/.gitlab-ci.avflow.yml` — job `avflow-risk-check` (`script:`) and the header comment
- Test: `package/tests/test_ci_files.py`

**Interfaces:**
- Consumes: `AVFLOW_GATE_SCRIPT` (Task 4).
- Produces: the job script below (exact; `_render` only replaces `{project}`, `{date}` and the `{status_*}` / `{field_*}` names, so `$VAR` is safe).

```yaml
  script:
    - apt-get update -qq && apt-get install -y -qq git > /dev/null
    - |
      T="$CI_MERGE_REQUEST_TARGET_BRANCH_NAME"; D="$(mktemp -d)"
      git fetch -q origin "+refs/heads/$T:refs/remotes/origin/$T" || true
      if git show "origin/$T:ci/avflow_risk_check.py" > "$D/avflow_risk_check.py" 2>/dev/null &&
         git show "origin/$T:ci/avflow_risk.py" > "$D/avflow_risk.py" 2>/dev/null; then
        export AVFLOW_GATE_SCRIPT=target
      else
        cp ci/avflow_risk_check.py ci/avflow_risk.py "$D/"; export AVFLOW_GATE_SCRIPT=branch
        echo "avflow-risk-check: $T has no avflow gate script yet — running this branch's copy."
      fi
      python "$D/avflow_risk_check.py"
```

Header comment: add one sentence — the job runs the gate script from the TARGET branch (an MR cannot change the checks it is judged by); a change to this YAML itself is still possible on GitLab Free, so the job and `avflow report` name every MR that changes the gate or the pipeline.

- [ ] **Step 1: Write the failing tests**

Helper in the test file: `_gate_repo(tmp_path, target_files: dict[str, str], branch_files: dict[str, str]) -> Path` — a bare `origin.git`, a clone with `develop` holding `target_files`, then a branch `feature` with `branch_files` committed; `_run_job(repo) -> subprocess.CompletedProcess` — loads the YAML with `yaml.safe_load(ir.ci_files(TEAM)[".gitlab-ci.avflow.yml"])`, joins `job["script"][1:]`, runs it with `sh -c` in `repo`, env `CI_MERGE_REQUEST_TARGET_BRANCH_NAME=develop` and `PATH` prefixed by a temp dir holding a `python` link to `sys.executable`. Mark the module's shell tests `pytest.mark.skipif(not shutil.which("sh") or not shutil.which("git"), reason="POSIX shell")`. Fake gate scripts print a word and `os.environ["AVFLOW_GATE_SCRIPT"]`: `PRINT = lambda word: f'import os; print("{word}", os.environ["AVFLOW_GATE_SCRIPT"])'`. Commits use `git -c user.name=t -c user.email=t@t commit`.

```python
def test_job_runs_the_target_branch_gate_script(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": PRINT("TARGET"), "ci/avflow_risk.py": ""},
                      {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    r = _run_job(repo)
    assert r.returncode == 0 and "TARGET target" in r.stdout and "BRANCH" not in r.stdout

def test_job_falls_back_to_the_branch_copy_when_the_target_has_none(tmp_path):
    repo = _gate_repo(tmp_path, {"README.md": "x"}, {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    r = _run_job(repo)
    assert "BRANCH branch" in r.stdout and "develop has no avflow gate script yet" in r.stdout

def test_job_never_mixes_target_and_branch_copies(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": PRINT("TARGET")},
                      {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    assert "BRANCH branch" in _run_job(repo).stdout

def test_job_exit_code_is_the_gate_scripts(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": "raise SystemExit(1)", "ci/avflow_risk.py": ""}, {})
    assert _run_job(repo).returncode == 1

def test_projects_with_the_old_job_are_told_to_update_ci(tmp_path):
    ir.update_ci(tmp_path, TEAM)
    p = tmp_path / ".gitlab-ci.avflow.yml"
    p.write_text(p.read_text().replace('python "$D/avflow_risk_check.py"', "python ci/avflow_risk_check.py"))
    assert ir.stale_ci_files(tmp_path, TEAM) == [".gitlab-ci.avflow.yml"]
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_ci_files.py -q`
Expected: the first three FAIL (the job runs `python ci/avflow_risk_check.py`, the branch copy).

- [ ] **Step 3: Replace the job's `script:`** with the block above and extend the header comment.

- [ ] **Step 4: Run the suite**

Run: `cd package && python3 -m pytest -q`
Expected: all pass (`test_ci_template_has_secret_scan_on_mr_and_develop` still loads the YAML).

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/templates/.gitlab-ci.avflow.yml package/tests/test_ci_files.py
git commit -m "CI: run the target branch's copy of the avflow gate script"
```

---

### Task 6: `avflow init` and `avflow risk check` warn about the gate's coverage and owners

**Files:**
- Modify: `package/src/avflow/init_repo.py` — `init_repo()` warnings (after the stale-CI warning)
- Modify: `package/src/avflow/cli.py` — `cmd_init` *Next* step 1 text; `_risk_generated_warnings()` (after the `preset_drift` loop)
- Test: `package/tests/test_ci_files.py` (init), `package/tests/test_risk_cli.py`

**Interfaces:**
- Consumes: `risk.gate_coverage_gaps` (Task 2), `risk.preset_check_drift`, owners warning in `Profile.warnings` (Task 3).
- Produces (exact message texts, used by the docs and the test plan):
  - `GATE_GAP_WARNING = "No risk area covers the avflow gate files ({files}): an MR could change the pipeline or the gate unflagged — restore the \"Build and CI\" area (see \`avflow init\` presets)"` in `init_repo.py`, formatted with `", ".join(gaps)`; used by both `init_repo()` and `_risk_generated_warnings()`.
  - check drift line in `avflow risk check`: `⚠️  A newer stack preset adds checks to '{area}': {checks} — add them by merge request (code-owner also needs owners).`
  - `init_repo()` result `warnings` also carries the profile's `warnings` (the owners warning) when the profile on disk parses without problems.
  - *Next* step 1 ends with: `Set owners for "Build and CI" — a person approves gate and pipeline changes.`

- [ ] **Step 1: Write the failing tests**

```python
def test_init_warns_that_build_and_ci_needs_owners(tmp_path):
    r = ir.init_repo(tmp_path, cfg=TEAM, stacks=[])
    assert any("Build and CI" in w and "owners" in w for w in r["warnings"])

def test_init_warns_when_the_existing_profile_lost_gate_coverage(tmp_path):
    (tmp_path / ".avflow").mkdir()
    (tmp_path / ".avflow/project.toml").write_text('[[risk.area]]\nname = "A"\npaths = ["src/**"]\nchecks = ["independent-review"]')
    r = ir.init_repo(tmp_path, cfg=TEAM, stacks=[])
    assert any("No risk area covers the avflow gate files" in w and "ci/avflow_risk_check.py" in w for w in r["warnings"])
```
In `test_risk_cli.py`:
```python
def test_risk_check_warns_about_gate_coverage_and_check_drift(tmp_path, capsys):
    write(tmp_path, '[project]\npresets = []\npreset_version = 1\n'
                    '[[risk.area]]\nname = "Build and CI"\npaths = [".gitlab-ci.yml"]\nchecks = ["independent-review"]')
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "No risk area covers the avflow gate files" in out and "adds checks to 'Build and CI': code-owner" in out
```
In `test_ci_files.py`, next to `test_cli_init_update_ci` (same `monkeypatch` of `cli.Config.load`):
```python
def test_cli_init_next_steps_ask_for_build_and_ci_owners(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli.Config, "load", staticmethod(lambda *a, **k: TEAM))
    assert cli.main(["init", "--path", str(tmp_path), "--stack", "python"]) == 0
    out = capsys.readouterr().out
    assert 'Set owners for "Build and CI"' in out and "needs owners" in out
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_ci_files.py tests/test_risk_cli.py -q`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement** in `init_repo.py` and `cli.py` (load the profile after writing it; skip both warnings when the profile has problems — `risk check` already reports those).

- [ ] **Step 4: Run the suite**

Run: `cd package && python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/init_repo.py package/src/avflow/cli.py package/tests/test_ci_files.py package/tests/test_risk_cli.py
git commit -m "init / risk check: warn when the gate files lose coverage or owners"
```

---

### Task 7: `avflow report` lists merged MRs that changed the gate or the pipeline

**Files:**
- Modify: `package/src/avflow/report.py` — new `gate_changes()` and `gate_section()`; `build_report()` calls them after the "Merge requests (GitLab)" block
- Test: `package/tests/test_pm_tools.py`

**Interfaces:**
- Consumes: `risk.gate_files` (Task 2); `gitlab_mrs()` result `(mrs, first_pipeline)`.
- Produces:
  - `MR_CAP = 50` (and `gitlab_mrs` uses it instead of the literal `50`)
  - `gate_changes(mrs: list[dict], runner=st.run) -> list[dict] | None` — for `mrs[:MR_CAP]`: `glab api projects/:fullpath/merge_requests/{iid}/changes`, files = `new_path` and `old_path` of each `changes` entry; returns `[{"iid", "title", "web_url", "files": gate files}]` for MRs with any gate file; an MR whose call fails or is not JSON adds `{"iid", "title", "web_url", "files": None}` (shown as "could not be read"); `None` only when `mrs` is `None`.
  - `gate_section(rows: list[dict] | None, total: int) -> list[str]` — heading `## Changes to the avflow gate and the pipeline (merged MRs)`; rows `- !{iid} {title} — \`f1\`, \`f2\``; `- none`; `- not available (…)` when `rows is None`; `- only the first 50 of {total} merged MRs were checked` when `total > MR_CAP`; one closing hint line: `- The branch cannot hide these: check that each was approved by a code owner.`

- [ ] **Step 1: Write the failing tests**

```python
def _gate_runner(changes_by_iid, mrs):
    def runner(cmd, interactive=False):
        path = cmd[-1]
        if path.endswith("/changes"):
            iid = int(path.split("/")[-2])
            return (0, json.dumps({"changes": changes_by_iid[iid]})) if iid in changes_by_iid else (1, "boom")
        return (0, json.dumps(mrs)) if "pipelines" not in path else (0, "[]")
    return runner

def test_gate_changes_lists_only_mrs_touching_gate_files():
    mrs = [{"iid": 7, "title": "A", "web_url": "u7"}, {"iid": 8, "title": "B", "web_url": "u8"}, {"iid": 9, "title": "C", "web_url": "u9"}]
    runner = _gate_runner({7: [{"new_path": "src/a.py", "old_path": "src/a.py"}],
                           8: [{"new_path": "ci/avflow_risk_check.py", "old_path": "ci/avflow_risk_check.py"},
                               {"new_path": "src/b.py", "old_path": "src/b.py"}]}, mrs)
    rows = report.gate_changes(mrs, runner)
    assert rows == [{"iid": 8, "title": "B", "web_url": "u8", "files": ["ci/avflow_risk_check.py"]},
                    {"iid": 9, "title": "C", "web_url": "u9", "files": None}]

def test_gate_changes_counts_a_deleted_gate_file():
    rows = report.gate_changes([{"iid": 7, "title": "A", "web_url": "u"}],
                               _gate_runner({7: [{"new_path": ".gitlab-ci.avflow.yml", "old_path": ".gitlab-ci.avflow.yml", "deleted_file": True}]}, []))
    assert rows[0]["files"] == [".gitlab-ci.avflow.yml"]

def test_gate_section_text():
    text = "\n".join(report.gate_section([{"iid": 8, "title": "B", "web_url": "u", "files": ["CODEOWNERS"]},
                                          {"iid": 9, "title": "C", "web_url": "u", "files": None}], total=60))
    assert "## Changes to the avflow gate and the pipeline (merged MRs)" in text
    assert "- !8 B — `CODEOWNERS`" in text and "!9 C — could not be read" in text and "first 50 of 60" in text
    assert "- none" in "\n".join(report.gate_section([], total=3))

def test_build_report_has_the_gate_section():
    mrs = [{"iid": 7, "title": "Pipeline", "web_url": "u", "created_at": "2026-11-08T00:00:00Z", "merged_at": "2026-11-08T05:00:00Z"}]
    text = report.build_report(FakeAdapter(), CFG, "shop", 7,
                               runner=_gate_runner({7: [{"new_path": ".gitlab-ci.yml", "old_path": ".gitlab-ci.yml"}]}, mrs),
                               now=datetime(2026, 11, 10, tzinfo=timezone.utc))
    assert "!7 Pipeline — `.gitlab-ci.yml`" in text
```
Also: `test_build_report_end_to_end_without_gitlab` asserts the gate section says `not available`.

- [ ] **Step 2: Run to verify they fail**

Run: `cd package && python3 -m pytest tests/test_pm_tools.py -q`
Expected: the new tests FAIL (`gate_changes` undefined).

- [ ] **Step 3: Implement** `MR_CAP`, `gate_changes`, `gate_section`, the `build_report` call; update the module docstring's metric list.

- [ ] **Step 4: Run the suite**

Run: `cd package && python3 -m pytest -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add package/src/avflow/report.py package/tests/test_pm_tools.py
git commit -m "report: merged MRs that changed the avflow gate or the pipeline"
```

---

### Task 8: Docs, decision, CHANGELOG, current state

**Files:**
- Modify: `CHANGELOG.md` — new top section `## 3.2.0 — unreleased` (upgrading line: run `avflow init --update-ci` in each project and merge it; `avflow risk check` names the "Build and CI" change; set owners), subsections *Changed* (target-branch gate script; preset v2 `code-owner`; `code-owner` without owners is a warning) and *Added* (gate-file line in the job; report section; init / risk check warnings). Also change `## 3.1.0 — unreleased` to `## 3.1.0 — Dec 11, 2026`.
- Modify: `docs/decisions.md` — new top entry `## The CI gate runs from the target branch; a person approves gate changes (Dec 11, 2026)`: decision (approach A + PM decision of Dec 10), why (the script hole; GitLab Free cannot enforce the YAML or CODEOWNERS — so: visible, reported from the PM's machine), the planner's calls listed in this plan's report (gate-file globs, code-owner warning instead of problem, check drift without stacks, `/changes` API), consequences (projects must run `--update-ci`; a profile with `code-owner` and no owners blocks in `fail` mode).
- Modify: `docs/user-guide.md` — *The CI gate* (target-branch script, the "Gate files:" line, owners for "Build and CI"), *For the PM* (the report section; `--update-ci` rollout), *Starting a new project* (set owners).
- Modify: `docs/test-plan.md` (Vietnamese, like the file) — in *Phần B*: B10 target-branch gate script (an MR that edits `ci/avflow_risk_check.py` to pass still gets the target's result; the first MR adding avflow runs the branch copy and says so), B11 the "Gate files:" line and the report section, B12 `avflow risk check` on a preset-v1 profile names `code-owner`; mark them not verifiable here (real GitLab).
- Modify: `docs/WINDOWS_TEST.md` only if it lists `avflow risk check` output (it does not need the shell job).
- Modify: `package/README.md` — `avflow report` row mentions gate/pipeline changes.
- Modify: `INSTALL.md`, `plugin/README.md` — only if they describe the CI job or the "Build and CI" checks (grep first; no change otherwise).
- Modify: `CLAUDE.md` — *Current state*: 3.1.0 released Dec 11, 2026; branch `usage-metrics-gate` builds 3.2.0: Part 2 (this plan) done, Part 1 (usage and delivery metrics, `docs/superpowers/plans/2026-12-11-usage-and-delivery-metrics.md`) next.

**Interfaces:** none (docs).

- [ ] **Step 1: Grep for stale statements**

Run: `grep -rn "independent-review\"\]\|python ci/avflow_risk_check.py\|needs owners\|Build and CI" CHANGELOG.md INSTALL.md docs package/README.md plugin/README.md`
Expected: every hit that describes the old behaviour is on the edit list above.

- [ ] **Step 2: Write the docs listed above.**

- [ ] **Step 3: Full suite and the generic-words check**

Run: `cd package && python3 -m pytest -q`
Expected: all pass, including `tests/test_skill_words.py`.

- [ ] **Step 4: Commit**

```bash
git add CHANGELOG.md CLAUDE.md docs/decisions.md docs/user-guide.md docs/test-plan.md package/README.md
git commit -m "docs: the CI gate's own files (3.2.0)"
```

Not verifiable here (say so in the summary): a real GitLab pipeline running the target-branch script; Windows (the job runs on Linux; `avflow init` / `risk check` messages only).
