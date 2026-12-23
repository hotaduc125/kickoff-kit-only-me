import json
from datetime import datetime, timezone

from avflow import release_notes as rn
from avflow import risk
from avflow import report
from avflow.config import TicketConfig
from avflow.init_repo import init_repo

CFG = TicketConfig(url="https://r.test")


# ---------- init
def test_init_creates_standard_files(tmp_path):
    r = init_repo(tmp_path, project="Shop_v2")
    for f in ("CLAUDE.md", "docs/CONTEXT.md", "docs/adr/0001-record-architecture-decisions.md", "CODEOWNERS",
              ".gitattributes", ".editorconfig", ".gitlab/merge_request_templates/Default.md",
              ".gitlab-ci.avflow.yml", "ci/avflow_redmine_update.py", ".gitlab-ci.yml"):
        assert (tmp_path / f).exists(), f
    text = (tmp_path / "CLAUDE.md").read_text()
    assert "# Shop_v2" in text and "{project}" not in text
    assert "{date}" not in (tmp_path / "docs/adr/0001-record-architecture-decisions.md").read_text()
    assert "include:" in (tmp_path / ".gitlab-ci.yml").read_text()
    assert len(r["created"]) >= 10


def test_init_never_overwrites_without_force(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("mine")
    (tmp_path / ".gitlab-ci.yml").write_text("stages: [build]\n")
    r = init_repo(tmp_path)
    assert (tmp_path / "CLAUDE.md").read_text() == "mine"
    assert "CLAUDE.md" in r["skipped"]
    assert any("include" in s for s in r["skipped"])
    assert (tmp_path / ".gitlab-ci.yml").read_text() == "stages: [build]\n"
    r2 = init_repo(tmp_path, force=True)
    assert "CLAUDE.md" in r2["overwritten"]


def test_ci_script_compiles():
    import py_compile
    from importlib import resources
    py_compile.compile(str(resources.files("avflow").joinpath("templates/ci/avflow_redmine_update.py")), doraise=True)


# ---------- release notes
def test_commits_in_range_parses_refs():
    out = (f"a1\x1fAdd reset dialog · Refs #12\x1f\x1e"
           f"b2\x1fFix typo\x1fRefs #12 and closes #15\x1e"
           f"c3\x1fUpdate readme\x1f\x1e")
    commits = rn.commits_in_range("v1.0", "HEAD", runner=lambda c, interactive=False: (0, out))
    assert [c["ids"] for c in commits] == [[12], [12, 15], []]


def test_build_release_notes_with_warnings():
    commits = [{"sha": "a1", "subject": "x", "ids": [12]}, {"sha": "c3", "subject": "Update readme", "ids": []}]
    tickets = {12: {"id": 12, "subject": "Reset dialog", "type": "Task", "status": "Ready for test",
                    "risk_areas": ["Machine control", "Build and CI"]},
               15: {"id": 15, "subject": "Parts page", "type": "Task", "status": "In progress", "risk_areas": []}}
    text = rn.build(commits, tickets, ["Ready for test", "Resolved", "Closed"], "v1.0", "HEAD")
    assert "#12 Reset dialog **[Machine control]** **[Build and CI]**" in text
    assert "`c3` has no ticket reference" in text and "#15 is 'In progress'" in text
    assert "High-risk changes (Build and CI, Machine control)" in text
    assert "machine-side" not in text.lower() and "simulator" not in text.lower()
    assert "- [ ] Regression tests green" in text
    assert text.index("#12 Reset dialog") < text.index("#15 Parts page")


# ---------- report metrics
def issue(i, status="New", version="Release 1", est=None, updated="2026-11-09T10:00:00Z"):
    return {"id": i, "subject": f"T{i}", "status": {"name": status}, "fixed_version": {"name": version},
            "estimated_hours": est, "updated_on": updated}


def test_progress_by_version():
    p = report.progress_by_version([issue(1), issue(2, "In progress"), issue(3, "Closed"), issue(4, "Ready for test", "Release 2")], CFG)
    assert p["Release 1"]["New / Ready"] == 1 and p["Release 1"]["In progress"] == 1 and p["Release 1"]["Done"] == 1
    assert p["Release 2"]["Ready for test"] == 1


def test_over_estimate():
    rows = report.over_estimate([issue(1, est=10), issue(2, est=10), issue(3)], {1: 16, 2: 14, 3: 99})
    assert [r["id"] for r in rows] == [1]


def test_reopened():
    since = datetime(2026, 11, 3, tzinfo=timezone.utc)
    journals = {1: [{"created_on": "2026-11-05T00:00:00Z", "details": [{"name": "status_id", "old_value": "5", "new_value": "3"}]}],
                2: [{"created_on": "2026-11-05T00:00:00Z", "details": [{"name": "status_id", "old_value": "2", "new_value": "3"}]}],
                3: [{"created_on": "2026-10-01T00:00:00Z", "details": [{"name": "status_id", "old_value": "5", "new_value": "3"}]}]}
    assert report.reopened(journals, {"5", "6"}, since) == [1]


def test_mr_metrics():
    mrs = [{"iid": 1, "created_at": "2026-11-05T00:00:00Z", "merged_at": "2026-11-05T10:00:00Z"},
           {"iid": 2, "created_at": "2026-11-05T00:00:00Z", "merged_at": "2026-11-06T06:00:00Z"}]
    m = report.mr_metrics(mrs, {1: "success", 2: "failed"})
    assert m == {"merged": 2, "median_hours_to_merge": 20.0, "first_pipeline_green": "1/2"}


class FakeAdapter:
    def list_issues(self, **p):
        return [issue(1, est=4), issue(2, "Closed")]

    def time_entries(self, **p):
        return [{"issue": {"id": 1}, "hours": 8}]

    def statuses(self):
        return [{"id": 1, "name": "New"}, {"id": 5, "name": "Closed", "is_closed": True}]

    def issue_raw(self, i, include=""):
        return {"journals": []}


def test_build_report_end_to_end_without_gitlab():
    text = report.build_report(FakeAdapter(), CFG, "shop", 7, runner=lambda c, interactive=False: (1, "glab: not a repo"),
                               now=datetime(2026, 11, 10, tzinfo=timezone.utc))
    assert "| Release 1 |" in text and "#1 T1 — estimated 4 h, spent 8.0 h" in text and "not available" in text
    assert "## Changes to the avflow gate and the pipeline (merged MRs)" in text
    assert "- not available (" in text.split("## Changes to the avflow gate")[1]


def test_build_report_with_gitlab():
    mrs = json.dumps([{"iid": 7, "created_at": "2026-11-08T00:00:00Z", "merged_at": "2026-11-08T05:00:00Z"}])

    def runner(cmd, interactive=False):
        return (0, mrs) if "pipelines" not in cmd[-1] else (0, json.dumps([{"status": "success"}]))
    text = report.build_report(FakeAdapter(), CFG, "shop", 7, runner=runner, now=datetime(2026, 11, 10, tzinfo=timezone.utc))
    assert "Merged: 1" in text and "First pipeline green: 1/1" in text


# ---------- report: risk section (from the private '[avflow] required' notes)
def _note(stage, areas, checks, gaps=None, when="2026-11-08T00:00:00Z", private=True):
    from avflow import risk
    return {"created_on": when, "private_notes": private, "notes": risk.required_line(stage, areas, checks, gaps) + "\nbody"}


SINCE = datetime(2026, 11, 3, tzinfo=timezone.utc)
MC = ["plan-confirmation", "independent-review", "code-owner"]


def risk_journals():
    return {
        1: [_note("start", {"Machine control": "ticket"}, MC), _note("plan", {"Machine control": "ticket"}, MC),
            _note("review", {"Machine control": "ticket"}, MC, ["src/orders.py"])],
        2: [_note("start", {}, []), _note("plan", {"Machine control": "plan"}, MC),
            _note("review", {"Machine control": "plan", "Build and CI": "review"}, MC)],
        3: [_note("start", {}, []), _note("plan", {}, []), _note("review", {}, [])],
        4: [_note("plan", {}, ["plan-confirmation", "independent-review"]),                  # strict default
            _note("review", {}, ["plan-confirmation", "independent-review"])],
        5: [_note("review", {"Payments": "ticket"}, ["independent-review"], when="2026-10-01T00:00:00Z")],  # too old
        6: [_note("review", {"Payments": "ticket"}, ["independent-review"], private=False)],               # public: ignored
        7: [_note("start", {"Payments": "ticket"}, ["independent-review"])],                               # not reviewed yet
    }


def test_risk_summary_counts_reviewed_tickets_only():
    s = report.risk_summary(risk_journals(), SINCE)
    assert s["reviewed"] == [1, 2, 3, 4]
    assert s["high_risk"] == [1, 2] and s["default_only"] == [4]
    assert s["areas"]["Machine control"] == {"ticket": [1], "plan": [2], "review": []}
    assert s["areas"]["Build and CI"] == {"ticket": [], "plan": [], "review": [2]}
    assert s["missed_at_plan"] == {2: ["Build and CI"]}
    assert s["gaps"] == {1: ["src/orders.py"]}


def test_risk_section_text():
    text = "\n".join(report.risk_section(report.risk_summary(risk_journals(), SINCE)))
    assert "## Risk (4 tickets reviewed in the period)" in text
    assert "High-risk changes: 2 of 4 (50%)" in text and "strict default only: 1" in text
    assert "| Machine control | 2 | 1 | 1 | 0 |" in text and "| Build and CI | 1 | 0 | 0 | 1 |" in text
    assert "#2: Build and CI" in text and "#1: `src/orders.py`" in text and "avflow risk suggest" in text
    assert "Payments" not in text


def test_risk_section_without_reviews():
    text = "\n".join(report.risk_section(report.risk_summary({}, SINCE)))
    assert "No ticket reached review_requirements in the period" in text


def test_build_report_has_risk_section():
    class A(FakeAdapter):
        def issue_raw(self, i, include=""):
            return {"journals": risk_journals().get(i, [])}
    text = report.build_report(A(), CFG, "shop", 7, runner=lambda c, interactive=False: (1, ""),
                               now=datetime(2026, 11, 10, tzinfo=timezone.utc))
    assert "## Risk (2 tickets reviewed in the period)" in text and "Machine control" in text


def test_ci_template_has_secret_scan_on_mr_and_develop():
    import yaml
    from importlib import resources
    d = yaml.safe_load(resources.files("avflow").joinpath("templates/.gitlab-ci.avflow.yml").read_text())
    job = d["avflow-secret-scan"]
    assert job["stage"] == ".pre" and job["image"]["name"].startswith("zricethezav/gitleaks:v")
    assert job["variables"]["GIT_DEPTH"] == "0"
    rules = [r["if"] for r in job["rules"]]
    assert any("merge_request_event" in r for r in rules) and any("develop" in r for r in rules)
    assert any("gitleaks detect" in line and "--redact" in line for line in job["script"])
    assert {"avflow-mr-title", "avflow-ready-for-test"} <= set(d)


def test_ci_mr_title_script_survives_yaml_and_runs(tmp_path):
    # An unquoted ` #` in a YAML script line starts a comment: the shell then got `grep -Eiq 'refs` and failed on
    # every merge request. Parse the template the way GitLab does and run the script in a real shell.
    import os
    import subprocess
    import yaml
    from importlib import resources
    d = yaml.safe_load(resources.files("avflow").joinpath("templates/.gitlab-ci.avflow.yml").read_text())
    script = "\n".join(d["avflow-mr-title"]["script"])
    assert "#[0-9]+" in script

    def run(title):
        env = {**os.environ, "CI_MERGE_REQUEST_TITLE": title}
        return subprocess.run(["sh", "-c", script], env=env, capture_output=True, text=True)

    assert run("Fix login timeout Refs #123").returncode == 0
    bad = run("Fix login timeout")
    assert bad.returncode == 1 and "Refs #<ticket-id>" in bad.stdout


def test_reviewer_blocks_weakened_tests():
    from importlib import resources
    t = resources.files("avflow").joinpath("agents/avflow-reviewer.md").read_text()
    assert "weakened, skipped or disabled" in t


def test_init_hint_ignores_commented_include(tmp_path):
    (tmp_path / ".gitlab-ci.yml").write_text("# add: include: - local: .gitlab-ci.avflow.yml\nstages: [test]\n")
    r = init_repo(tmp_path)
    assert any("include" in s for s in r["skipped"])


def _regular_jobs(text):
    import yaml
    reserved = {"include", "stages", "variables", "default", "workflow", "image", "services", "cache",
                "before_script", "after_script"}
    d = yaml.safe_load(text) or {}
    return {k: v for k, v in d.items() if k not in reserved and not k.startswith(".")
            and isinstance(v, dict) and v.get("stage", "test") not in (".pre", ".post")}


def test_init_ci_has_a_regular_job_so_gitlab_creates_pipelines(tmp_path):
    # GitLab creates no pipeline whose jobs are all in .pre / .post — and every avflow job is.
    init_repo(tmp_path)
    jobs = _regular_jobs((tmp_path / ".gitlab-ci.yml").read_text())
    assert len(jobs) == 1
    rules = [r["if"] for r in next(iter(jobs.values()))["rules"]]
    assert any("merge_request_event" in r for r in rules)
    assert any("develop" in r and "push" in r for r in rules)       # avflow-ready-for-test needs the develop pipeline


def test_avflow_jobs_alone_would_create_no_pipeline():
    from importlib import resources
    text = resources.files("avflow").joinpath("templates/.gitlab-ci.avflow.yml").read_text()
    assert _regular_jobs(text) == {}          # why .gitlab-ci.yml must bring its own job


def test_ci_regular_job_detection():
    from avflow.init_repo import ci_has_regular_job
    inc = "include:\n  - local: .gitlab-ci.avflow.yml\n"
    assert ci_has_regular_job(inc + "\n# Add jobs below.\n") is False
    assert ci_has_regular_job(inc + "stages: [build]\nvariables:\n  A: b\n.hidden:\n  script: [x]\n") is False
    assert ci_has_regular_job(inc + "lint:\n  stage: .pre\n  script: [x]\n") is False
    assert ci_has_regular_job(inc + "test:\n  script: [pytest]\n") is True           # no stage → test
    assert ci_has_regular_job(inc + "build:\n  stage: build\n  script: [make]\n") is True
    assert ci_has_regular_job("include: '.gitlab-ci.avflow.yml'\n") is False
    # jobs may come from other included files: unknown, no warning
    assert ci_has_regular_job(inc + "  - project: group/ci\n    file: build.yml\n") is None
    assert ci_has_regular_job("include:\n  - template: Jobs/Build.gitlab-ci.yml\n") is None


def test_init_warns_when_existing_ci_has_only_avflow_jobs(tmp_path):
    (tmp_path / ".gitlab-ci.yml").write_text("include:\n  - local: .gitlab-ci.avflow.yml\n")
    r = init_repo(tmp_path)
    assert any("no pipeline" in w for w in r["warnings"])
    (tmp_path / ".gitlab-ci.yml").write_text("include:\n  - local: .gitlab-ci.avflow.yml\ntest:\n  script: [pytest]\n")
    ws = init_repo(tmp_path)["warnings"]
    assert not any("no pipeline" in w or "out of date" in w for w in ws)


def test_init_no_hint_when_include_present(tmp_path):
    (tmp_path / ".gitlab-ci.yml").write_text("include:\n  - local: .gitlab-ci.avflow.yml\nstages: [test]\n")
    r = init_repo(tmp_path)
    assert not any("include" in s for s in r["skipped"])


# ---------- init: risk profile, CODEOWNERS, CI gate (3.0 phase 2)
def test_init_writes_a_profile_from_the_detected_stack(tmp_path):
    from datetime import date
    from avflow import risk
    (tmp_path / "App.sln").write_text("")
    r = init_repo(tmp_path, project="Shop_v2", today=date(2026, 11, 13))
    assert r["stacks"] == ["dotnet"] and ".avflow/project.toml" in r["created"]
    p = risk.load(tmp_path)
    assert p.problems == [] and p.name == "Shop_v2" and p.presets == ["dotnet"] and p.gate == "report"
    co = (tmp_path / "CODEOWNERS").read_text()
    assert risk.codeowners_in_sync(co, p) and "TODO" not in co
    assert risk.ci_copy_current((tmp_path / "ci/avflow_risk.py").read_text())
    assert (tmp_path / "ci/avflow_risk_check.py").exists()


def test_init_stack_option_and_unknown_stack(tmp_path):
    import pytest
    assert init_repo(tmp_path, stacks=["node", "python"])["stacks"] == ["node", "python"]
    with pytest.raises(ValueError):
        init_repo(tmp_path / "x", stacks=["cobol"])


def test_init_keeps_an_existing_profile_and_codeowners(tmp_path):
    (tmp_path / ".avflow").mkdir()
    (tmp_path / ".avflow/project.toml").write_text('[[risk.area]]\nname = "A"\nchecks = ["independent-review"]\n')
    (tmp_path / "CODEOWNERS").write_text("/x @y\n")
    r = init_repo(tmp_path)
    assert ".avflow/project.toml" in r["skipped"] and "CODEOWNERS" in r["skipped"]
    assert (tmp_path / "CODEOWNERS").read_text() == "/x @y\n"
    assert "A" in (tmp_path / ".avflow/project.toml").read_text()


def test_init_cli_prints_next_steps(tmp_path, capsys, monkeypatch):
    from avflow import cli
    assert cli.main(["init", "--path", str(tmp_path), "--stack", "go"]) == 0
    out = capsys.readouterr().out
    assert "go" in out and "AVFLOW_GITLAB_TOKEN" in out and "avflow risk sync" in out
    assert cli.main(["init", "--path", str(tmp_path / "y"), "--stack", "cobol"]) == 1


# ---------- report / risk suggest / release-notes: ticket-system errors give a message, not a traceback
def _cli_with_fake_redmine(monkeypatch):
    import httpx

    from avflow import cli
    from avflow.tickets.adapters.redmine import RedmineAdapter
    from fake_redmine import FakeRedmine, issue as rm_issue
    fake = FakeRedmine([rm_issue(1)])
    client = httpx.Client(base_url="https://redmine.test", transport=httpx.MockTransport(fake.handler))
    adapter = RedmineAdapter(TicketConfig(url="https://redmine.test"), "t", client=client)
    from avflow.config import WorkflowConfig
    cfg = type("C", (), {"tickets": TicketConfig(url="https://redmine.test"), "workflow": WorkflowConfig()})()
    monkeypatch.setattr(cli, "_ticket_adapter", lambda: (cfg, adapter))
    return cli


def test_report_unknown_project_lists_the_visible_projects(monkeypatch, capsys):
    cli = _cli_with_fake_redmine(monkeypatch)
    assert cli.main(["report", "--project", "Shop v2"]) == 1
    out = capsys.readouterr().out
    assert "Traceback" not in out and "'Shop v2'" in out and "identifier" in out
    assert "multiline-ai" in out and "shop" in out


def test_report_known_project_by_identifier_or_id(monkeypatch, capsys):
    cli = _cli_with_fake_redmine(monkeypatch)
    monkeypatch.setattr(report.st, "run", lambda c, interactive=False: (1, ""))
    assert cli.main(["report", "--project", "shop"]) == 0
    assert cli.main(["report", "--project", "2"]) == 0
    assert "# Weekly report" in capsys.readouterr().out


def test_report_other_ticket_system_error_is_a_message(monkeypatch, capsys):
    from avflow.tickets.adapters import AdapterError
    cli = _cli_with_fake_redmine(monkeypatch)

    def boom(*a, **k):
        raise AdapterError("Cannot reach Redmine: timeout")
    monkeypatch.setattr(report, "build_report", boom)
    assert cli.main(["report", "--project", "shop"]) == 1
    assert "Cannot reach Redmine: timeout" in capsys.readouterr().out


def test_risk_suggest_unknown_project_is_a_message(monkeypatch, capsys, tmp_path):
    cli = _cli_with_fake_redmine(monkeypatch)
    assert cli.main(["risk", "suggest", "--path", str(tmp_path), "--project", "nope"]) == 1
    out = capsys.readouterr().out
    assert "'nope'" in out and "multiline-ai" in out


def test_gitlab_mrs_encodes_the_timestamp():
    seen = []

    def runner(cmd, interactive=False):
        seen.append(cmd[-1])
        return 0, "[]"
    report.gitlab_mrs(datetime(2026, 11, 14, 15, 46, tzinfo=timezone.utc), None, runner)
    assert "+" not in seen[0] and "updated_after=2026-11-14T15%3A46%3A00%2B00%3A00" in seen[0]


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


def test_gate_changes_none_without_mrs():
    assert report.gate_changes(None) is None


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


# ---------- delivery
STATUSES = [{"id": 2, "name": "Ready"}, {"id": 3, "name": "In progress"}, {"id": 4, "name": "In review"},
            {"id": 5, "name": "Ready for test"}]


def _st(when, old, new):
    return {"created_on": when, "details": [{"name": "status_id", "old_value": str(old), "new_value": str(new)}]}


def delivery_journals():
    from avflow import risk
    return {1: [_st("2026-11-04T08:00:00Z", 2, 3), _st("2026-11-05T08:00:00Z", 3, 4), _st("2026-11-05T12:00:00Z", 4, 3),
                _st("2026-11-06T08:00:00Z", 3, 4), _st("2026-11-07T08:00:00Z", 4, 5),
                {"created_on": "2026-11-04T09:00:00Z", "private_notes": True,
                 "notes": risk.required_line("plan", {}, ["plan-confirmation"]) + "\nDecision: STOP — waiting"}],
            2: [_st("2026-10-01T08:00:00Z", 2, 3), _st("2026-10-02T08:00:00Z", 3, 4)]}  # before the period


def test_delivery_lead_times_round_trips_and_plan_stops():
    d = report.delivery(delivery_journals(), STATUSES, CFG, SINCE)
    assert d["tickets"] == [1] and d["to_review"] == {1: 24.0} and d["to_test"] == {1: 72.0}
    assert d["round_trips"] == {1: 1} and d["plan_stops"] == {1: 1}


def test_delivery_section_text():
    text = "\n".join(report.delivery_section(report.delivery(delivery_journals(), STATUSES, CFG, SINCE), [7]))
    assert "## Delivery (1 ticket reached In review or Ready for test)" in text
    assert "Lead time to In review: median 24.0 h · slowest #1 24.0 h" in text and "Reopened: 1" in text
    assert "Review round trips: 1 on 1 tickets" in text and "Plan stops: 1 on 1 tickets" in text


def test_delivery_section_empty_and_defensive():
    d = report.delivery({1: [None, {"created_on": "junk", "details": "x"}, {"details": [None, {"name": "status_id"}]},
                             {"created_on": "2026-11-05T08:00:00Z", "details": [{"name": "status_id", "old_value": "x", "new_value": "4"}]}],
                         "bad": "oops"}, STATUSES, CFG, SINCE)
    assert d["tickets"] == [1] and d["to_review"] == {}
    assert report.delivery_section({"tickets": [], "to_review": {}, "to_test": {}, "round_trips": {}, "plan_stops": {}}, [])[-1] \
        == "- No ticket reached In review or Ready for test in the period."


def test_build_report_has_delivery_after_reopened():
    text = report.build_report(FakeAdapter(), CFG, "shop", 7, runner=lambda c, interactive=False: (1, ""),
                               now=datetime(2026, 11, 10, tzinfo=timezone.utc))
    assert text.index("## Reopened") < text.index("## Delivery") < text.index("## Risk")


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


def test_usage_section_empty_and_odd_notes():
    d = {"to_review": {7: 1.0}}
    text = "\n".join(report.usage_section(report.usage_summary({1: ["x", {"notes": 5}]}, SINCE, d), d, None))
    assert "(0 tickets with a usage note)" in text and "No usage notes in the period" in text and "Without a usage note: #7" in text
