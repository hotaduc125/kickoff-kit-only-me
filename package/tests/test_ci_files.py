"""The avflow-owned CI files of a project (.gitlab-ci.avflow.yml, ci/avflow_*.py): refresh and staleness.

`avflow update` never changes project repositories, so a project set up with an older avflow keeps old CI files
(one set up before 2.6.1 had no AVFLOW_STATUS_* variables and failed to move tickets after a merge).
"""
import importlib.util
from importlib import resources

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
