"""PM-only skills: `release`, `triage` and `ticket-writer` ship in a second plugin, avflow-pm, published to a private
marketplace only PMs can read. GitHub's access control is the gate; avflow only installs the plugin when the
person can read that marketplace, and removes it when they no longer can (see docs/decisions.md, Nov 30, 2026)."""
import json
import re
from pathlib import Path

import pytest

from avflow import __version__, cli, integrity
from avflow import setup_steps as st
from avflow.config import Config, TicketConfig

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "plugin/plugins/avflow"
PM = ROOT / "plugin-pm/plugins/avflow-pm"
PM_SKILLS = ("release", "triage", "ticket-writer")
PUBLIC_URL = "https://github.com/o/avflow-marketplace.git"
PM_URL = "https://github.com/o/avflow-pm-marketplace.git"


# ---------- layout of the two plugins
@pytest.mark.parametrize("name", PM_SKILLS)
def test_pm_skill_lives_only_in_the_pm_plugin(name):
    assert (PM / "skills" / name / "SKILL.md").exists()
    assert not (SHARED / "skills" / name).exists()


def test_pm_marketplace_and_plugin_names_and_version():
    market = json.loads((ROOT / "plugin-pm/.claude-plugin/marketplace.json").read_text())
    assert market["name"] == "avflow-pm" and [p["name"] for p in market["plugins"]] == ["avflow-pm"]
    plugin = json.loads((PM / ".claude-plugin/plugin.json").read_text())
    shared = json.loads((SHARED / ".claude-plugin/plugin.json").read_text())
    assert plugin["name"] == "avflow-pm" and plugin["version"] == shared["version"] == __version__
    assert st.PM_PLUGIN == "avflow-pm@avflow-pm" and integrity.PM_PLUGIN_NAME == "avflow-pm"


# Everything a member gets must not send the agent to a skill the member does not have.
MEMBER_FILES = sorted([*SHARED.rglob("*.md"), *(ROOT / "package/src/avflow/agents").glob("*.md"),
                       ROOT / "package/src/avflow/templates/CLAUDE.md"])
PM_SKILL_REF = r"`(?:avflow:)?(?:triage|ticket-writer|release)`(?! *(?:branch|candidate|notes|checklist))|avflow:(?:triage|ticket-writer|release)\b"


@pytest.mark.parametrize("path", MEMBER_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_member_files_do_not_name_pm_skills(path):
    text = path.read_text(encoding="utf-8")
    hits = [f"line {text.count(chr(10), 0, m.start()) + 1}: {m.group(0)!r}" for m in re.finditer(PM_SKILL_REF, text)]
    assert not hits, "\n".join(hits)


# ---------- configuration
def test_pm_marketplace_comes_from_the_team_settings(tmp_path):
    team = {"marketplace": PUBLIC_URL, "pm_marketplace": PM_URL, "tickets": {"url": "https://r.test"}}
    p = tmp_path / "c.toml"
    Config.team(team).save(p, team=team)
    assert "pm_marketplace" not in p.read_text()            # a team value is not copied into the personal file
    assert Config.load(p, team=team).pm_marketplace == PM_URL


def test_old_config_without_pm_marketplace_loads(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('marketplace = "https://g/m.git"\n[tickets]\nurl = "https://r.test"\n')
    c = Config.load(p, team={})
    assert c.pm_marketplace == "" and c.marketplace == "https://g/m.git"


def test_personal_pm_marketplace_override_roundtrip(tmp_path):
    p = tmp_path / "c.toml"
    c = Config(TicketConfig(url="https://r.test"), pm_marketplace="https://g/pm.git")
    c.save(p, team={})
    assert Config.load(p, team={}).pm_marketplace == "https://g/pm.git"


# ---------- installing, keeping and removing the PM plugin
def fake_runner(readable: set, calls: list, install_out=(0, "")):
    def runner(cmd, interactive=False):
        calls.append(cmd)
        if cmd[:2] == ["git", "ls-remote"]:
            return (0, "") if cmd[-1] in readable else (128, "fatal: repository not found")
        if cmd[:3] == ["claude", "plugin", "install"]:
            return install_out
        return 0, ""
    return runner


def test_sync_off_when_the_team_has_no_pm_marketplace():
    calls = []
    assert st.sync_pm_plugin("", PUBLIC_URL, runner=fake_runner(set(), calls))[0] == "off"
    assert calls == []


def test_sync_installs_for_a_pm():
    calls = []
    status, _ = st.sync_pm_plugin(PM_URL, PUBLIC_URL, runner=fake_runner({PM_URL, PUBLIC_URL}, calls))
    assert status == "installed"
    assert ["claude", "plugin", "marketplace", "add", PM_URL] in calls
    assert ["claude", "plugin", "install", "avflow-pm@avflow-pm", "--scope", "user"] in calls


def test_sync_updates_an_installed_pm_plugin():
    calls = []
    status, _ = st.sync_pm_plugin(PM_URL, PUBLIC_URL, update=True,
                                  runner=fake_runner({PM_URL, PUBLIC_URL}, calls, install_out=(1, "already installed")))
    assert status == "installed"
    assert calls[-2:] == [["claude", "plugin", "marketplace", "update", "avflow-pm"],
                          ["claude", "plugin", "update", "avflow-pm@avflow-pm"]]


def test_sync_removes_the_plugin_from_a_member():
    calls = []
    status, _ = st.sync_pm_plugin(PM_URL, PUBLIC_URL, runner=fake_runner({PUBLIC_URL}, calls))
    assert status == "no-access"
    assert ["claude", "plugin", "uninstall", "avflow-pm@avflow-pm"] in calls
    assert ["claude", "plugin", "marketplace", "remove", "avflow-pm"] in calls
    assert not any(c[:3] == ["claude", "plugin", "install"] for c in calls)


def test_sync_offline_keeps_the_plugin():
    """Neither marketplace readable: the network is down, not the access — never remove a PM's skills then."""
    calls = []
    status, _ = st.sync_pm_plugin(PM_URL, PUBLIC_URL, runner=fake_runner(set(), calls))
    assert status == "offline"
    assert all(c[0] == "git" for c in calls)


def test_sync_reports_a_failed_install():
    calls = []
    status, detail = st.sync_pm_plugin(PM_URL, PUBLIC_URL, runner=fake_runner({PM_URL, PUBLIC_URL}, calls,
                                                                               install_out=(1, "boom")))
    assert status == "failed" and "boom" in detail


@pytest.fixture
def no_settings_steps(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "HOME", tmp_path)
    for n in ("merge_permissions", "set_monitor", "set_git_guard", "set_session_guard"):
        monkeypatch.setattr(st, n, lambda *a, **k: None)
    monkeypatch.setattr(st, "install_agents", lambda models: [])


@pytest.mark.parametrize("status,shown,failed", [
    ("installed", "avflow-pm plugin (PM skills)", 0),
    ("no-access", "PM skills: not installed", 0),
    ("offline", "PM skills: cannot reach", 0),
    ("failed", "avflow-pm plugin", 1),
])
def test_apply_settings_syncs_the_pm_plugin(no_settings_steps, monkeypatch, capsys, status, shown, failed):
    """apply_settings runs in setup, `setup --apply` and the first `avflow check` after an update — so a PM updating
    from 3.0.x gets the plugin, and a member who loses access loses it, without answering any question."""
    seen = {}
    def sync(pm_url, public_url, update=False, runner=None):
        seen.update(pm=pm_url, public=public_url, update=update)
        return status, "boom" if status == "failed" else ""
    monkeypatch.setattr(st, "sync_pm_plugin", sync)
    cfg = Config(TicketConfig(url="https://r.test"), marketplace=PUBLIC_URL, pm_marketplace=PM_URL)
    assert cli.apply_settings(cfg) == failed
    assert seen == {"pm": PM_URL, "public": PUBLIC_URL, "update": True}
    assert shown in capsys.readouterr().out


def test_apply_settings_says_nothing_without_a_pm_marketplace(no_settings_steps, monkeypatch, capsys):
    monkeypatch.setattr(st, "sync_pm_plugin", lambda *a, **k: ("off", ""))
    assert cli.apply_settings(Config(TicketConfig(url="https://r.test"))) == 0
    assert "PM" not in capsys.readouterr().out


def test_sync_runs_without_mocks():
    """The real function with a fake runner — catches undefined names that mocks would hide."""
    calls = []
    st.sync_pm_plugin(PM_URL, PUBLIC_URL, update=True, runner=fake_runner({PM_URL, PUBLIC_URL}, calls))
    st.sync_pm_plugin(PM_URL, PUBLIC_URL, runner=fake_runner({PUBLIC_URL}, calls))


# ---------- integrity of the PM plugin
def make_pm_plugin(root, version="3.1.0"):
    d = root / "plugins" / "cache" / "avflow-pm" / "avflow-pm" / version
    (d / ".claude-plugin").mkdir(parents=True)
    (d / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "avflow-pm", "version": version}))
    (d / "skills" / "triage").mkdir(parents=True)
    (d / "skills" / "triage" / "SKILL.md").write_text("triage\n")
    return d


def test_find_installed_tells_the_two_plugins_apart(tmp_path):
    d = make_pm_plugin(tmp_path)
    assert integrity.find_installed(tmp_path) == []
    assert integrity.find_installed(tmp_path, integrity.PM_PLUGIN_NAME) == [d]


def test_shipped_pm_manifest_is_a_dev_placeholder_in_the_repository():
    assert integrity.shipped_manifest(integrity.PM_PLUGIN_NAME) == {"version": "dev", "files": {}}


def test_pm_integrity_reports_an_edit(tmp_path, monkeypatch, capsys):
    d = make_pm_plugin(tmp_path)
    man = integrity.compute_manifest(d, "3.1.0")
    monkeypatch.setattr(st, "CLAUDE_HOME", tmp_path)
    monkeypatch.setattr(integrity, "shipped_manifest", lambda name=integrity.PLUGIN_NAME: man)
    assert cli.check_integrity(integrity.PM_PLUGIN_NAME) == 0
    (d / "skills" / "triage" / "SKILL.md").write_text("tampered\n")
    assert cli.check_integrity(integrity.PM_PLUGIN_NAME) == 1
    out = capsys.readouterr().out
    assert "avflow-pm plugin integrity" in out and "avflow-pm@avflow-pm" in out


def test_check_pm_plugin_member_sees_one_neutral_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(st, "CLAUDE_HOME", tmp_path)
    cfg = Config(TicketConfig(url="https://r.test"), pm_marketplace=PM_URL)
    assert cli.check_pm_plugin(cfg) == 0
    assert "PM skills (avflow-pm): not installed" in capsys.readouterr().out


def test_check_pm_plugin_silent_without_a_pm_marketplace(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(st, "CLAUDE_HOME", tmp_path)
    assert cli.check_pm_plugin(Config(TicketConfig(url="https://r.test"))) == 0
    assert capsys.readouterr().out == ""


def test_check_pm_plugin_verifies_an_installed_plugin(tmp_path, monkeypatch, capsys):
    d = make_pm_plugin(tmp_path)
    man = integrity.compute_manifest(d, "3.1.0")
    monkeypatch.setattr(st, "CLAUDE_HOME", tmp_path)
    monkeypatch.setattr(integrity, "shipped_manifest", lambda name=integrity.PLUGIN_NAME: man)
    cfg = Config(TicketConfig(url="https://r.test"), pm_marketplace=PM_URL)
    assert cli.check_pm_plugin(cfg) == 0
    assert "avflow-pm plugin integrity: v3.1.0 unchanged" in capsys.readouterr().out
