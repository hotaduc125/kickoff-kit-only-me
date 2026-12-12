"""`avflow risk check` and `avflow risk files`."""
from avflow import cli

PROFILE = """
[[risk.area]]
name   = "Machine control"
paths  = ["source/Motion/**"]
owners = ["@q"]
checks = ["plan-confirmation", "code-owner"]

[[risk.area]]
name   = "Payments"
checks = ["independent-review"]

[risk.default]
checks = ["plan-confirmation"]
until  = "2020-01-01"
"""


def write(tmp_path, text=PROFILE):
    (tmp_path / ".avflow").mkdir(exist_ok=True)
    (tmp_path / ".avflow" / "project.toml").write_text(text, encoding="utf-8")


def test_check_ok(tmp_path, capsys):
    write(tmp_path)
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "2 risk areas" in out and "Machine control" in out
    assert "no paths yet" in out                       # Payments: recognised only from tickets
    assert "ended on 2020-01-01" in out                # the strict default no longer applies


def test_check_problems_fail(tmp_path, capsys):
    write(tmp_path, '[[risk.area]]\nname = "A"\nchecks = ["telepathy"]')
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 1
    assert "unknown check" in capsys.readouterr().out


def test_check_shows_the_owners_warning_and_passes(tmp_path, capsys):
    write(tmp_path, '[[risk.area]]\nname = "A"\npaths = ["x/**"]\nchecks = ["code-owner"]')
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 0
    assert "needs owners" in capsys.readouterr().out


def test_check_missing_profile(tmp_path, capsys):
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 1
    assert "avflow init" in capsys.readouterr().out


def test_files_shows_areas_and_checks(tmp_path, capsys):
    write(tmp_path)
    assert cli.main(["risk", "files", "source/Motion/A.cs", "src/ui.cs", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Machine control (files)" in out and "source/Motion/A.cs" in out and "Code owner approval" in out


def test_files_with_ticket_area(tmp_path, capsys):
    write(tmp_path)
    assert cli.main(["risk", "files", "src/billing/x.cs", "--area", "Payments", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Payments (ticket)" in out and "Independent review" in out and "Profile gaps" in out


def test_files_nothing_risky(tmp_path, capsys):
    write(tmp_path)
    assert cli.main(["risk", "files", "src/ui.cs", "--path", str(tmp_path)]) == 0
    assert "standard flow" in capsys.readouterr().out


def test_check_warns_when_ci_would_create_no_pipeline(tmp_path, capsys):
    write(tmp_path)
    (tmp_path / ".gitlab-ci.yml").write_text("include:\n  - local: .gitlab-ci.avflow.yml\n")
    cli.main(["risk", "check", "--path", str(tmp_path)])
    assert "GitLab creates no pipeline" in capsys.readouterr().out
    (tmp_path / ".gitlab-ci.yml").write_text("include:\n  - local: .gitlab-ci.avflow.yml\ntest:\n  script: [pytest]\n")
    cli.main(["risk", "check", "--path", str(tmp_path)])
    assert "GitLab creates no pipeline" not in capsys.readouterr().out


def test_risk_check_warns_about_gate_coverage_and_check_drift(tmp_path, capsys):
    write(tmp_path, '[project]\npresets = []\npreset_version = 1\n'
                    '[[risk.area]]\nname = "Build and CI"\npaths = [".gitlab-ci.yml"]\nchecks = ["independent-review"]')
    assert cli.main(["risk", "check", "--path", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "No risk area covers the avflow gate files" in out and "adds checks to 'Build and CI': code-owner" in out
