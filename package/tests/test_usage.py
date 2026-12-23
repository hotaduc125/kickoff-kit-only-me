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
