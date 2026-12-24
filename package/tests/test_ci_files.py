"""The avflow-owned CI files of a project (.gitlab-ci.avflow.yml, ci/avflow_*.py): refresh and staleness.

`avflow update` never changes project repositories, so a project set up with an older avflow keeps old CI files
(one set up before 2.6.1 had no AVFLOW_STATUS_* variables and failed to move tickets after a merge).
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from importlib import resources

import pytest
import yaml

from avflow import cli, init_repo as ir
from avflow.config import TicketConfig

TEAM = type("C", (), {"tickets": TicketConfig(status_in_review="In Code Review", status_ready_for_test="Ready for testing")})()
OLD_YML = """avflow-ready-for-test:
  stage: .post
  script:
    - python ci/avflow_redmine_update.py
"""


def test_ci_files_are_the_avflow_owned_ones():
    files = ir.ci_files(TEAM)
    assert set(files) == {".gitlab-ci.avflow.yml", "ci/avflow_redmine_update.py", "ci/avflow_risk_check.py", "ci/avflow_risk.py"}
    yml = files[".gitlab-ci.avflow.yml"]
    assert 'AVFLOW_STATUS_READY_FOR_TEST: "Ready for testing"' in yml and 'AVFLOW_STATUS_IN_REVIEW: "In Code Review"' in yml
    assert yml.startswith("# avflow ") and "avflow init --update-ci" in yml.splitlines()[0]


def test_stale_ci_files_are_found(tmp_path):
    assert ir.stale_ci_files(tmp_path, TEAM) == []                       # no avflow CI: nothing to say
    ir.update_ci(tmp_path, TEAM)
    assert ir.stale_ci_files(tmp_path, TEAM) == []
    (tmp_path / ".gitlab-ci.avflow.yml").write_text(OLD_YML)
    (tmp_path / "ci/avflow_risk_check.py").unlink()
    assert ir.stale_ci_files(tmp_path, TEAM) == [".gitlab-ci.avflow.yml", "ci/avflow_risk_check.py"]


def test_the_version_stamp_alone_is_not_stale(tmp_path):
    ir.update_ci(tmp_path, TEAM)
    p = tmp_path / ".gitlab-ci.avflow.yml"
    lines = p.read_text().splitlines(keepends=True)
    p.write_text(lines[0].replace("# avflow ", "# avflow 0.0.1-old ", 1) + "".join(lines[1:]))
    assert ir.stale_ci_files(tmp_path, TEAM) == []


def test_status_names_changed_in_the_team_settings_make_it_stale(tmp_path):
    ir.update_ci(tmp_path, TEAM)
    renamed = type("C", (), {"tickets": TicketConfig(status_in_review="In Code Review", status_ready_for_test="QA")})()
    assert ir.stale_ci_files(tmp_path, renamed) == [".gitlab-ci.avflow.yml"]


def test_update_ci_rewrites_only_the_ci_files(tmp_path):
    ir.init_repo(tmp_path, project="Shop", cfg=TEAM)
    (tmp_path / "CLAUDE.md").write_text("mine")
    (tmp_path / "CODEOWNERS").write_text("mine")
    (tmp_path / ".gitlab-ci.avflow.yml").write_text(OLD_YML)
    r = ir.update_ci(tmp_path, TEAM)
    assert r["updated"] == [".gitlab-ci.avflow.yml"] and "ci/avflow_redmine_update.py" in r["unchanged"]
    assert (tmp_path / "CLAUDE.md").read_text() == "mine" and (tmp_path / "CODEOWNERS").read_text() == "mine"
    assert "Ready for testing" in (tmp_path / ".gitlab-ci.avflow.yml").read_text()


def test_init_without_force_points_to_update_ci(tmp_path):
    ir.init_repo(tmp_path, cfg=TEAM)
    (tmp_path / ".gitlab-ci.avflow.yml").write_text(OLD_YML)
    r = ir.init_repo(tmp_path, cfg=TEAM)
    assert any("--update-ci" in w and ".gitlab-ci.avflow.yml" in w for w in r["warnings"])


def test_cli_init_update_ci(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli.Config, "load", staticmethod(lambda *a, **k: TEAM))
    (tmp_path / "CLAUDE.md").write_text("mine")
    assert cli.main(["init", "--update-ci", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "ci/avflow_redmine_update.py" in out and "merge request" in out
    assert (tmp_path / "CLAUDE.md").read_text() == "mine" and not (tmp_path / "docs").exists()


def test_init_warns_that_build_and_ci_needs_owners(tmp_path):
    r = ir.init_repo(tmp_path, cfg=TEAM, stacks=[])
    assert any("Build and CI" in w and "owners" in w for w in r["warnings"])


def test_init_warns_when_the_existing_profile_lost_gate_coverage(tmp_path):
    (tmp_path / ".avflow").mkdir()
    (tmp_path / ".avflow/project.toml").write_text('[[risk.area]]\nname = "A"\npaths = ["src/**"]\nchecks = ["independent-review"]')
    r = ir.init_repo(tmp_path, cfg=TEAM, stacks=[])
    assert any("No risk area covers the avflow gate files" in w and "ci/avflow_risk_check.py" in w for w in r["warnings"])


def test_cli_init_next_steps_ask_for_build_and_ci_owners(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli.Config, "load", staticmethod(lambda *a, **k: TEAM))
    assert cli.main(["init", "--path", str(tmp_path), "--stack", "python"]) == 0
    out = capsys.readouterr().out
    assert 'Set owners for "Build and CI"' in out and "needs owners" in out


def test_risk_check_warns_about_stale_ci_files_even_without_a_profile(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli.Config, "load", staticmethod(lambda *a, **k: TEAM))
    (tmp_path / ".gitlab-ci.avflow.yml").write_text(OLD_YML)
    cli.main(["risk", "check", "--path", str(tmp_path)])
    out = capsys.readouterr().out
    assert "out of date" in out and "avflow init --update-ci" in out and ".gitlab-ci.avflow.yml" in out


# ---------- the CI script: a missing status explains itself
def _load_update_script():
    path = resources.files("avflow").joinpath("templates/ci/avflow_redmine_update.py")
    spec = importlib.util.spec_from_file_location("avflow_redmine_update", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_script(monkeypatch, capsys, env):
    mod = _load_update_script()
    for k in ("AVFLOW_STATUS_IN_REVIEW", "AVFLOW_STATUS_READY_FOR_TEST"):
        monkeypatch.delenv(k, raising=False)
    for k, v in {"REDMINE_URL": "https://r.test", "REDMINE_CI_API_KEY": "k", "CI_COMMIT_MESSAGE": "Refs #5", **env}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    statuses = [{"id": 1, "name": "In Code Review"}, {"id": 2, "name": "Ready for testing"}]
    puts = []

    def call(url, key, method, path, body=None):
        if path == "/issue_statuses.json":
            return {"issue_statuses": statuses}
        if method == "PUT":
            puts.append(body)
            return None
        return {"issue": {"status": {"name": "In Code Review"}}}
    monkeypatch.setattr(mod, "call", call)
    code = mod.main()
    return code, capsys.readouterr().out, puts


def test_script_lists_statuses_and_points_to_update_ci(monkeypatch, capsys):
    code, out, puts = _run_script(monkeypatch, capsys, {})
    assert code == 1 and puts == []
    assert "In Code Review, Ready for testing" in out and "avflow init --update-ci" in out


def test_script_moves_the_ticket_with_the_team_names(monkeypatch, capsys):
    code, out, puts = _run_script(monkeypatch, capsys, {"AVFLOW_STATUS_IN_REVIEW": "In Code Review",
                                                         "AVFLOW_STATUS_READY_FOR_TEST": "Ready for testing"})
    assert code == 0 and puts[0]["issue"]["status_id"] == 2 and "#5: In Code Review → Ready for testing" in out


# --- the avflow-risk-check job runs the TARGET branch's gate script ---------------------------------------------------

needs_sh = pytest.mark.skipif(not shutil.which("sh") or not shutil.which("git"), reason="POSIX shell")
PRINT = lambda word: f'import os; print("{word}", os.environ["AVFLOW_GATE_SCRIPT"])'
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def _git(cwd, *args):
    subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True)


def _write_commit(repo, files, message):
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)


def _gate_repo(tmp_path, target_files, branch_files):
    """A bare origin, and a clone with `develop` holding target_files and a `feature` branch with branch_files."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "develop", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "develop", str(seed)], check=True)
    _write_commit(seed, target_files or {"README.md": "x"}, "target")
    _git(seed, "push", "-q", str(origin), "develop")
    repo = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    _git(repo, "checkout", "-q", "-b", "feature")
    _write_commit(repo, branch_files, "branch")
    return repo


def _run_job(repo, target="develop"):
    job = yaml.safe_load(ir.ci_files(TEAM)[".gitlab-ci.avflow.yml"])["avflow-risk-check"]
    script = "\n".join(job["script"][1:])
    bindir = repo.parent / "bin"
    bindir.mkdir(exist_ok=True)
    link = bindir / "python"
    if not link.exists():
        link.symlink_to(sys.executable)
    env = {**os.environ, "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": target, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(["sh", "-c", script], cwd=repo, env=env, capture_output=True, text=True)


@needs_sh
def test_job_runs_the_target_branch_gate_script(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": PRINT("TARGET"), "ci/avflow_risk.py": ""},
                      {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    r = _run_job(repo)
    assert r.returncode == 0 and "TARGET target" in r.stdout and "BRANCH" not in r.stdout


@needs_sh
def test_job_falls_back_to_the_branch_copy_when_the_target_has_none(tmp_path):
    repo = _gate_repo(tmp_path, {"README.md": "x"}, {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    r = _run_job(repo)
    assert "BRANCH branch" in r.stdout and "develop has no avflow gate script yet" in r.stdout


@needs_sh
def test_job_fails_closed_when_neither_target_nor_branch_has_the_gate_script(tmp_path):
    repo = _gate_repo(tmp_path, {"README.md": "x"}, {"README.md": "y"})
    assert _run_job(repo).returncode != 0


@needs_sh
def test_job_never_mixes_target_and_branch_copies(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": PRINT("TARGET")},
                      {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    assert "BRANCH branch" in _run_job(repo).stdout


@needs_sh
def test_job_exit_code_is_the_gate_scripts(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": "raise SystemExit(1)", "ci/avflow_risk.py": ""}, {})
    assert _run_job(repo).returncode == 1


@needs_sh
def test_job_says_when_the_target_could_not_be_fetched(tmp_path):
    repo = _gate_repo(tmp_path, {"ci/avflow_risk_check.py": PRINT("TARGET"), "ci/avflow_risk.py": ""},
                      {"ci/avflow_risk_check.py": PRINT("BRANCH"), "ci/avflow_risk.py": ""})
    r = _run_job(repo, target="no-such-branch")
    assert "BRANCH branch-unverified" in r.stdout and "could not fetch no-such-branch" in r.stdout


def test_projects_with_the_old_job_are_told_to_update_ci(tmp_path):
    ir.update_ci(tmp_path, TEAM)
    p = tmp_path / ".gitlab-ci.avflow.yml"
    p.write_text(p.read_text().replace('python "$D/avflow_risk_check.py"', "python ci/avflow_risk_check.py"))
    assert ir.stale_ci_files(tmp_path, TEAM) == [".gitlab-ci.avflow.yml"]
