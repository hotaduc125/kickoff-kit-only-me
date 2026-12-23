from datetime import datetime, timedelta, timezone

from avflow import usage
from fake_transcript import command, reply, result, tool, write_session

T0 = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)


def at(m):
    return T0 + timedelta(minutes=m)


def test_repeated_message_ids_count_once_with_the_largest_usage(tmp_path):
    p = write_session(tmp_path, "s1", [reply("m1", at(1), inp=10, out=5), reply("m1", at(1), inp=10, out=40),
                                       reply("m2", at(2), inp=20, out=1, cr=100, cc=7)])
    s = usage.scan(p)
    assert set(s.replies) == {"m1", "m2"} and s.replies["m1"].tokens == {"in": 10, "out": 40, "cr": 0, "cc": 0}
    assert s.replies["m2"].tokens == {"in": 20, "out": 1, "cr": 100, "cc": 7}
    assert s.replies["m2"].time == at(2) and s.replies["m2"].model == "claude-sonnet-x"


def test_scan_skips_bad_lines(tmp_path):
    p = write_session(tmp_path, "s1", [reply("m1", at(1), inp=1)])
    p.write_text(p.read_text() + "not json\n[1, 2]\n{\"type\": \"assistant\", \"message\": {\"id\": \"m2\"\n", encoding="utf-8")
    s = usage.scan(p)
    assert s.readable and list(s.replies) == ["m1"]
    assert usage.scan(tmp_path / "gone.jsonl").readable is False
    assert usage.scan(None).readable is False


def test_odd_shapes_are_skipped(tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_text('{"type": "assistant", "message": {"id": "a", "usage": {"input_tokens": "x"}, "content": "s"}}\n'
                 '{"type": "assistant", "message": "nope"}\n{"type": "user", "message": {"content": 5}}\n'
                 '{"type": "assistant", "timestamp": 7, "message": {"id": "b", "usage": {"output_tokens": 2}}}\n',
                 encoding="utf-8")
    s = usage.scan(p)
    assert s.readable and s.replies["b"].time is None and s.replies["b"].tokens["out"] == 2


def test_skills_questions_and_commands(tmp_path):
    p = write_session(tmp_path, "s1", [
        command(at(0), "/avflow:next-ticket"),
        reply("m1", at(1), tools=[tool("t1", "Skill", skill="avflow:workflow"), tool("t2", "AskUserQuestion", questions=[])]),
        reply("m1", at(1), tools=[tool("t1", "Skill", skill="avflow:workflow")])])
    s = usage.scan(p)
    assert [n for _, n in s.skills] == ["/avflow:next-ticket", "avflow:workflow"] and len(s.questions) == 1
    assert s.skills[1][0] == at(1) and s.questions == [at(1)]


def test_a_refused_start_of_another_ticket_does_not_switch(tmp_path):
    p = write_session(tmp_path, "s1", [
        reply("m1", at(1), tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)]),
        result("a", '{"required_checks": []}'),
        reply("m2", at(5), tools=[tool("b", "mcp__avflow-tickets__start_ticket", ticket_id=13)]),
        result("b", "BLOCKED by avflow: This session is working on #12", error=True)])
    s = usage.scan(p)
    assert s.starts == [(at(1), "12")] and usage.ticket_at(s.starts, at(9)) == "12" and usage.ticket_at(s.starts, at(0)) is None


def test_start_without_result_or_with_bad_ticket_is_ignored(tmp_path):
    p = write_session(tmp_path, "s1", [
        reply("m1", at(1), tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)]),
        reply("m2", at(2), tools=[tool("b", "mcp__avflow-tickets__start_ticket", ticket_id="x")]),
        result("b", '{"required_checks": []}'),
        reply("m3", at(3), tools=[tool("c", "mcp__avflow-tickets__start_ticket", ticket_id="14")]),
        result("c", "no checks here")])
    assert usage.scan(p).starts == []


def test_slash_without_prefix_and_ticket_at_picks_latest(tmp_path):
    p = write_session(tmp_path, "s1", [command(at(0), "avflow:check")])
    assert [n for _, n in usage.scan(p).skills] == ["/avflow:check"]
    starts = [(at(1), "1"), (at(5), "2")]
    assert usage.ticket_at(starts, at(5)) == "2" and usage.ticket_at(starts, at(4)) == "1" and usage.ticket_at(starts, None) is None


def test_naive_time_is_read_as_utc():
    t = usage._time("2026-12-11T09:00:00")
    assert t == T0 and t.tzinfo is not None


def test_read_log_skips_bad_lines_and_a_missing_file(tmp_path):
    assert usage.read_log(tmp_path) == []
    (tmp_path / "usage.log").write_text('{"time": "x", "event": "Stop"}\nnope\n[1]\n{"event": "Stop"}\n', encoding="utf-8")
    assert usage.read_log(tmp_path) == [{"time": "x", "event": "Stop"}]


def test_start_ticket_sessions_link_with_their_transcript():
    sessions = {"s1": {"ticket": "13", "tickets": ["12", "13"], "time": "…", "transcript_path": "/t/s1.jsonl"},
                "s2": {"ticket": "12", "time": "…"}}
    log = [{"time": at(3).isoformat(), "session": "s2", "agent": "main", "event": "Stop", "transcript": "/t/s2.jsonl"}]
    links = usage.link_sessions("12", sessions, log, None, [], at(0))
    assert links["s1"]["via"] == "start_ticket" and links["s1"]["transcript"] == "/t/s1.jsonl"
    assert links["s2"]["transcript"] == "/t/s2.jsonl"


def test_branch_links_only_after_the_start():
    log = [{"time": at(-5).isoformat(), "session": "old", "agent": "main", "branch": "feature/12", "transcript": "a"},
           {"time": at(5).isoformat(), "session": "new", "agent": "main", "branch": "feature/12", "transcript": "b"}]
    assert list(usage.link_sessions("12", {}, log, "feature/12", ["develop"], at(0))) == ["new"]


def test_protected_branch_never_links():
    log = [{"time": at(5).isoformat(), "session": "s", "agent": "main", "branch": "develop", "transcript": "b"}]
    assert usage.link_sessions("12", {}, log, "develop", ["main", "develop", "release/*"], at(0)) == {}


def test_link_subagents_and_defensive_entries():
    sessions = {"s1": {"ticket": "12", "transcript_path": ""}, "bad": "x", "s3": {"ticket": "12", "tickets": "12"}}
    log = [{"time": at(1).isoformat(), "session": "s1", "agent": "main", "transcript": "m1"},
           {"time": at(2).isoformat(), "session": "s1", "agent": "main", "transcript": None},
           {"time": at(2).isoformat(), "session": "s1", "event": "SubagentStop", "transcript": "a1"},
           {"time": at(3).isoformat(), "session": "s1", "event": "SubagentStop", "transcript": "a1"},
           {"time": at(3).isoformat(), "session": "s1", "event": "SubagentStop", "transcript": None}]
    links = usage.link_sessions("12", sessions, log, None, [], None)
    assert links["s1"] == {"via": "start_ticket", "transcript": "m1", "subagents": ["a1"]}
    assert "bad" not in links and links["s3"]["transcript"] is None


def test_subagent_role_comes_from_meta(tmp_path):
    p = write_session(tmp_path, "s1", [], subagents={"a1": ("avflow-reviewer", []), "a2": (None, [])})
    assert sorted(r for r, _ in usage.subagent_files(p, [])) == ["avflow-reviewer", "subagent"]
    logged = str(tmp_path / "s1" / "subagents" / "agent-a1.jsonl")
    assert len(usage.subagent_files(p, [logged, str(tmp_path / "elsewhere.jsonl")])) == 3


def test_count_keeps_only_the_tickets_part(tmp_path):
    main = usage.scan(write_session(tmp_path, "s1", [
        reply("m0", at(-1), inp=999),
        reply("m1", at(1), inp=10, out=2, tools=[tool("a", "mcp__avflow-tickets__start_ticket", ticket_id=12)]),
        result("a", '{"required_checks": []}'),
        reply("m2", at(2), inp=5, out=1, tools=[tool("k", "Skill", skill="avflow:workflow")]),
        reply("m3", at(3), tools=[tool("b", "mcp__avflow-tickets__start_ticket", ticket_id=13)]),
        result("b", '{"required_checks": []}'),
        reply("m4", at(4), inp=777)]))
    sub = usage.scan(write_session(tmp_path, "s9", [reply("r1", at(2), model="claude-opus-x", inp=3, out=3)]))
    log = [{"time": at(2).isoformat(), "event": "UserPromptSubmit", "agent": "main", "level": "warn", "context_tokens": 160000},
           {"time": at(5).isoformat(), "event": "UserPromptSubmit", "agent": "main", "level": "critical", "context_tokens": 900000},
           {"time": at(2).isoformat(), "event": "UserPromptSubmit", "agent": "reviewer", "level": "critical", "context_tokens": 5}]
    c = usage.count(main, [("avflow-reviewer", sub)], log, "12", at(0), at(10))
    assert c["tokens"]["main|claude-sonnet-x"] == {"in": 15, "out": 3, "cr": 0, "cc": 0, "replies": 2}
    assert c["tokens"]["avflow-reviewer|claude-opus-x"]["replies"] == 1
    assert c["skills"] == {"avflow:workflow": "main"} and c["hits"] == {"warn": 1, "critical": 0} and c["peak"] == 160000
    assert c["questions"] == 0
