"""submit_for_review writes the private usage note, and usage never blocks the submit."""
from datetime import datetime, timezone

import httpx
import pytest

from avflow import risk
from avflow.config import TicketConfig
from avflow.tickets.adapters.redmine import RedmineAdapter
from avflow.tickets.audit import Audit
from avflow.tickets.core import TicketTools, ToolError
from fake_redmine import FakeRedmine, issue
from fake_repo import FakeRepo

MR = "https://gitlab.com/enclave/x/-/merge_requests/87"


class StubRecorder:
    def __init__(self, fail=None):
        self.fail, self.calls = fail, []

    def note(self, ticket, started, until, branch, previous):
        self.calls.append((ticket, started, branch, previous))
        if self.fail:
            raise self.fail
        return risk.USAGE + '{"v": 1}\n### avflow — usage for this ticket (counts only)'


def make_reviewed(tmp_path, usage=None, extra_notes=()):
    i = issue(1, status="In progress")
    j = lambda text, at: {"notes": text, "private_notes": True, "created_on": at}
    i["journals"] = [j(risk.required_line("start", {}, []), "2026-12-11T09:00:00Z"),
                     j(risk.required_line("review", {}, []), "2026-12-11T10:00:00Z")]
    i["journals"] += [j(n, "2026-12-11T10:30:00Z") for n in extra_notes]
    fake = FakeRedmine([i])
    client = httpx.Client(base_url="https://redmine.test", transport=httpx.MockTransport(fake.handler))
    cfg = TicketConfig(url="https://redmine.test")
    tools = TicketTools(RedmineAdapter(cfg, "k", client=client), Audit(tmp_path / "audit.log"),
                        repo=FakeRepo(files=["src/a.py"]), usage=usage)
    return tools, fake


def test_submit_writes_a_private_usage_note_after_the_status(tmp_path):
    rec = StubRecorder()
    t, fake = make_reviewed(tmp_path, usage=rec)
    r = t.submit_for_review(1, MR)
    j = fake.issues[1]["journals"]
    assert r["usage"] == "recorded" and j[-1]["notes"].startswith(risk.USAGE) and j[-1]["private_notes"] is True
    assert fake.issues[1]["status"]["name"] == "In review"
    assert rec.calls[0][1] == datetime(2026, 12, 11, 9, tzinfo=timezone.utc) and rec.calls[0][2] == "feature/12-pause"


def test_usage_failure_never_blocks_the_submit(tmp_path):
    t, fake = make_reviewed(tmp_path, usage=StubRecorder(fail=OSError("disk")))
    r = t.submit_for_review(1, MR)
    assert r["status"] == "In review" and r["usage"] == "not recorded: disk"
    assert not any(x["notes"].startswith(risk.USAGE) for x in fake.issues[1]["journals"])


def test_resubmit_passes_the_previous_note(tmp_path):
    rec = StubRecorder()
    t, fake = make_reviewed(tmp_path, usage=rec, extra_notes=[risk.USAGE + '{"v": 1, "sessions": 4}'])
    t.submit_for_review(1, MR)
    assert rec.calls[0][3]["sessions"] == 4


def test_agent_cannot_forge_a_usage_note(tmp_path):
    t, _ = make_reviewed(tmp_path)
    with pytest.raises(ToolError):
        t.add_private_note(1, risk.USAGE + '{"v": 1}')


def test_no_recorder_no_usage_key(tmp_path):
    t, _ = make_reviewed(tmp_path)
    assert "usage" not in t.submit_for_review(1, MR)


def test_empty_failure_reason_names_the_exception_type(tmp_path):
    t, _ = make_reviewed(tmp_path, usage=StubRecorder(fail=Exception()))
    assert t.submit_for_review(1, MR)["usage"] == "not recorded: Exception"
