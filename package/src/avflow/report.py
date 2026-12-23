"""avflow report: weekly PM metrics from the ticket system (and GitLab, when glab works in the repository).

Read-only. Metrics follow the team's working model: progress per release, tickets over estimate,
reopened tickets, merge-request flow and first-pipeline success, and (3.0) the risk of the reviewed changes —
taken from the private '[avflow] required' notes that start_ticket, assess_plan and review_requirements write,
and the merged MRs that changed the avflow gate or the pipeline files (GitLab Free cannot block those changes).
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from . import risk
from . import setup_steps as st
from .usage import _time

BUCKETS = ["New / Ready", "In progress", "In review", "Ready for test", "Done"]


def bucket(status: str, cfg) -> str:
    s = status.lower()
    if s == cfg.status_in_progress.lower():
        return "In progress"
    if s == cfg.status_in_review.lower():
        return "In review"
    if s == cfg.status_ready_for_test.lower():
        return "Ready for test"
    if s in ("resolved", "closed", "rejected"):
        return "Done"
    return "New / Ready"


def progress_by_version(issues: list[dict], cfg) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for i in issues:
        v = (i.get("fixed_version") or {}).get("name") or "(no version)"
        out[v][bucket(i["status"]["name"], cfg)] += 1
    return dict(out)


def over_estimate(issues: list[dict], spent: dict[int, float], threshold: float = 0.5) -> list[dict]:
    rows = []
    for i in issues:
        est = i.get("estimated_hours")
        if est and spent.get(i["id"], 0) > est * (1 + threshold):
            rows.append({"id": i["id"], "subject": i["subject"], "estimated": est, "spent": round(spent[i["id"]], 1)})
    return sorted(rows, key=lambda r: r["spent"] / r["estimated"], reverse=True)


def reopened(journals_by_issue: dict[int, list[dict]], done_ids: set[str], since: datetime) -> list[int]:
    out = []
    for iid, journals in journals_by_issue.items():
        for j in journals:
            when = _dt(j.get("created_on"))
            if when and when < since:
                continue
            for d in j.get("details", []) or []:
                if d.get("name") == "status_id" and str(d.get("old_value")) in done_ids and str(d.get("new_value")) not in done_ids:
                    out.append(iid)
                    break
    return sorted(set(out))


def mr_metrics(mrs: list[dict], first_pipeline: dict[int, str]) -> dict:
    hours = [(_dt(m["merged_at"]) - _dt(m["created_at"])).total_seconds() / 3600
             for m in mrs if m.get("merged_at") and m.get("created_at")]
    known = [s for s in first_pipeline.values() if s]
    return {"merged": len(mrs),
            "median_hours_to_merge": round(statistics.median(hours), 1) if hours else None,
            "first_pipeline_green": f"{sum(s == 'success' for s in known)}/{len(known)}" if known else None}


def risk_summary(journals_by_issue: dict[int, list[dict]], since: datetime) -> dict:
    """Tickets whose review_requirements ran in the period, from their PRIVATE '[avflow] required' notes.

    Public notes are ignored (anyone, including the customer, can write one). Each area keeps where it was first found:
    "ticket" (the ticket named it), "plan" (planned files) or "review" (only in the diff — the plan missed it).
    """
    out: dict = {"reviewed": [], "high_risk": [], "default_only": [], "areas": {}, "missed_at_plan": {}, "gaps": {}}
    for iid in sorted(journals_by_issue):
        private = [j for j in journals_by_issue[iid] if j.get("private_notes")]
        reviewed = any((j.get("notes") or "").startswith(risk.REQUIRED) and '"stage": "review"' in (j.get("notes") or "")
                       and (_dt(j.get("created_on")) or since) >= since for j in private)
        if not reviewed:
            continue
        req = risk.required_from_notes([j.get("notes") or "" for j in private])
        out["reviewed"].append(iid)
        if req["areas"]:
            out["high_risk"].append(iid)
        elif req["checks"]:
            out["default_only"].append(iid)
        for area, src in req["areas"].items():
            row = out["areas"].setdefault(area, {"ticket": [], "plan": [], "review": []})
            row[src if src in row else "ticket"].append(iid)
        missed = [a for a, src in req["areas"].items() if src == "review"]
        if missed:
            out["missed_at_plan"][iid] = missed
        if req["gaps"]:
            out["gaps"][iid] = req["gaps"]
    return out


def risk_section(s: dict) -> list[str]:
    n = len(s["reviewed"])
    lines = [f"## Risk ({n} ticket{'' if n == 1 else 's'} reviewed in the period)", ""]
    if not n:
        return lines + ["- No ticket reached review_requirements in the period.", ""]
    hr = len(s["high_risk"])
    lines.append(f"- High-risk changes: {hr} of {n} ({round(100 * hr / n)}%)"
                 + (f" · strict default only: {len(s['default_only'])}" if s["default_only"] else ""))
    if s["areas"]:
        lines += ["", "| Risk area | Tickets | From the ticket | Found at plan | Found only at review |", "|---|---|---|---|---|"]
        for area, row in sorted(s["areas"].items(), key=lambda kv: (-sum(map(len, kv[1].values())), kv[0])):
            lines.append(f"| {area} | {sum(map(len, row.values()))} | {len(row['ticket'])} | {len(row['plan'])} | {len(row['review'])} |")
    lines += ["", f"### Found only at review — the ticket and the plan missed them ({len(s['missed_at_plan'])})", ""]
    lines += [f"- #{i}: {', '.join(a)}" for i, a in s["missed_at_plan"].items()] or ["- none"]
    lines += ["", f"### Profile gaps — files of high-risk tickets outside every area ({len(s['gaps'])})", ""]
    lines += [f"- #{i}: " + ", ".join(f"`{g}`" for g in gs) for i, gs in s["gaps"].items()] or ["- none"]
    if s["gaps"]:
        lines.append("- Run `avflow risk suggest` in the project repository for the paths to add.")
    lines.append("")
    return lines


def _status_changes(journals) -> list[tuple[datetime, str, str]]:
    """(time, old status id, new status id) of every readable status change, oldest first."""
    out = []
    for j in journals if isinstance(journals, list) else []:
        if not isinstance(j, dict):
            continue
        when = _time(j.get("created_on"))
        details = j.get("details")
        if when is None or not isinstance(details, list):
            continue
        for d in details:
            if isinstance(d, dict) and d.get("name") == "status_id":
                out.append((when, str(d.get("old_value")), str(d.get("new_value"))))
    return sorted(out, key=lambda c: c[0])


def delivery(journals_by_issue: dict, statuses: list[dict], cfg, since: datetime) -> dict:
    """Lead times, review round trips and plan stops of the tickets that reached In review or Ready for test in the period.

    Hours run from the first change to In progress to the first change to In review / Ready for test. Round trips
    (In review back to In progress) and plan stops count over the ticket's whole history. Never raises on odd journals.
    """
    names = {}
    for s in statuses or []:
        if isinstance(s, dict) and s.get("id") is not None and isinstance(s.get("name"), str):
            names[str(s["id"])] = s["name"].lower()
    prog, rev, test = (str(n).lower() for n in (cfg.status_in_progress, cfg.status_in_review, cfg.status_ready_for_test))
    out: dict = {"tickets": [], "to_review": {}, "to_test": {}, "round_trips": {}, "plan_stops": {}}
    for iid in sorted(k for k in journals_by_issue if isinstance(k, int)):
        journals = journals_by_issue[iid]
        changes = [(w, names.get(o), names.get(n)) for w, o, n in _status_changes(journals)]
        if not any(n in (rev, test) and w >= since for w, _, n in changes):
            continue
        out["tickets"].append(iid)
        start = next((w for w, _, n in changes if n == prog), None)
        for key, target in (("to_review", rev), ("to_test", test)):
            end = next((w for w, _, n in changes if n == target), None)
            if start and end and end >= start:
                out[key][iid] = round((end - start).total_seconds() / 3600, 1)
        trips = sum(1 for _, o, n in changes if o == rev and n == prog)
        if trips:
            out["round_trips"][iid] = trips
        stops = 0
        for j in journals if isinstance(journals, list) else []:
            if not isinstance(j, dict) or not j.get("private_notes"):
                continue
            text = j.get("notes")
            if not isinstance(text, str) or not text.startswith(risk.REQUIRED) or "Decision: STOP" not in text:
                continue
            if risk.required_from_notes([text.splitlines()[0]])["stages"] == ["plan"]:
                stops += 1
        if stops:
            out["plan_stops"][iid] = stops
    return out


def _lead_line(label: str, hours: dict) -> str:
    if not hours:
        return f"- Lead time to {label}: —"
    slowest = min(hours, key=lambda i: (-hours[i], i))
    return f"- Lead time to {label}: median {statistics.median(hours.values()):.1f} h · slowest #{slowest} {hours[slowest]:.1f} h"


def delivery_section(d: dict, reopened: list[int]) -> list[str]:
    n = len(d["tickets"])
    lines = [f"## Delivery ({n} ticket{'' if n == 1 else 's'} reached In review or Ready for test)", ""]
    if not n:
        return lines + ["- No ticket reached In review or Ready for test in the period."]
    return lines + [_lead_line("In review", d["to_review"]), _lead_line("Ready for test", d["to_test"]),
                    f"- Review round trips: {sum(d['round_trips'].values())} on {len(d['round_trips'])} tickets",
                    f"- Plan stops: {sum(d['plan_stops'].values())} on {len(d['plan_stops'])} tickets",
                    f"- Reopened: {len(reopened)}"]


def _dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


MR_CAP = 50  # merge requests looked up one by one (pipelines, changed files)


# ---------- collection
def gitlab_mrs(since: datetime, cwd: str | None, runner=st.run) -> tuple[list[dict], dict[int, str]] | None:
    code, out = runner(["glab", "api", f"projects/:fullpath/merge_requests?state=merged&updated_after={quote(since.isoformat(), safe='')}&per_page=100"])
    if code != 0:
        return None
    try:
        mrs = [m for m in json.loads(out) if _dt(m.get("merged_at")) and _dt(m["merged_at"]) >= since]
    except ValueError:
        return None
    first = {}
    for m in mrs[:MR_CAP]:
        c, o = runner(["glab", "api", f"projects/:fullpath/merge_requests/{m['iid']}/pipelines"])
        try:
            pipes = json.loads(o) if c == 0 else []
            first[m["iid"]] = pipes[-1]["status"] if pipes else None
        except (ValueError, KeyError, IndexError):
            first[m["iid"]] = None
    return mrs, first


def gate_changes(mrs: list[dict] | None, runner=st.run) -> list[dict] | None:
    """Merged MRs whose changes touch the gate files; an unreadable MR gets files=None."""
    if mrs is None:
        return None
    rows = []
    for m in mrs[:MR_CAP]:
        row = {"iid": m["iid"], "title": m.get("title", ""), "web_url": m.get("web_url", "")}
        try:
            c, o = runner(["glab", "api", f"projects/:fullpath/merge_requests/{m['iid']}/changes"])
            if c != 0:
                raise ValueError("glab failed")
            files = []
            for ch in json.loads(o)["changes"]:
                files += [ch.get("new_path"), ch.get("old_path")]
            hit = risk.gate_files([f for f in files if f])
        except (ValueError, KeyError, TypeError, AttributeError):
            rows.append({**row, "files": None})
            continue
        if hit:
            rows.append({**row, "files": hit})
    return rows


def gate_section(rows: list[dict] | None, total: int) -> list[str]:
    lines = ["## Changes to the avflow gate and the pipeline (merged MRs)", ""]
    if rows is None:
        return lines + ["- not available (run in the project repository with glab signed in)"]
    for r in rows:
        what = "could not be read" if r["files"] is None else ", ".join(f"`{f}`" for f in r["files"])
        lines.append(f"- !{r['iid']} {r['title']} — {what}")
    if not rows:
        lines.append("- none")
    if total > MR_CAP:
        lines.append(f"- only the first {MR_CAP} of {total} merged MRs were checked")
    lines.append("- The branch cannot hide these: check that each was approved by a code owner.")
    return lines


def build_report(adapter, cfg, project: str, days: int = 7, runner=st.run, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    t = cfg
    issues = adapter.list_issues(project_id=project, status_id="*")
    spent: dict[int, float] = defaultdict(float)
    for e in adapter.time_entries(project_id=project):
        if e.get("issue"):
            spent[e["issue"]["id"]] += float(e.get("hours") or 0)
    statuses = adapter.statuses()
    done_names = {n.lower() for n in t.blocker_done} | {s["name"].lower() for s in statuses if s.get("is_closed")}
    done_ids = {str(s["id"]) for s in statuses if s["name"].lower() in done_names}
    recent = [i for i in issues if _dt(i.get("updated_on")) and _dt(i["updated_on"]) >= since][:200]
    journals = {i["id"]: adapter.issue_raw(i["id"], include="journals").get("journals", []) for i in recent}

    lines = [f"# Weekly report — {project}", f"Period: last {days} days (to {now.date()})", ""]
    lines += ["## Progress by release", "", "| Version | " + " | ".join(BUCKETS) + " | Total |", "|---" * (len(BUCKETS) + 2) + "|"]
    for v, c in sorted(progress_by_version(issues, t).items()):
        lines.append(f"| {v} | " + " | ".join(str(c.get(b, 0)) for b in BUCKETS) + f" | {sum(c.values())} |")
    over = over_estimate(issues, spent)
    lines += ["", f"## Tickets over estimate by more than 50% ({len(over)})", ""]
    lines += [f"- #{r['id']} {r['subject']} — estimated {r['estimated']} h, spent {r['spent']} h" for r in over] or ["- none"]
    re_ids = reopened(journals, done_ids, since)
    lines += ["", f"## Reopened in the period ({len(re_ids)})", ""]
    lines += [f"- #{i}" for i in re_ids] or ["- none"]
    deliv = delivery(journals, statuses, t, since)  # also used for the usage section
    lines += ["", *delivery_section(deliv, re_ids)]
    lines += ["", *risk_section(risk_summary(journals, since))][:-1]
    g = gitlab_mrs(since, None, runner)
    lines += ["", "## Merge requests (GitLab)", ""]
    if g is None:
        lines.append("- not available (run in the project repository with glab signed in)")
    else:
        m = mr_metrics(*g)
        lines += [f"- Merged: {m['merged']}",
                  f"- Median time from open to merge: {m['median_hours_to_merge']} h" if m["median_hours_to_merge"] is not None else "- Median time from open to merge: —",
                  f"- First pipeline green: {m['first_pipeline_green']}" if m["first_pipeline_green"] else "- First pipeline green: —"]
    lines += ["", *gate_section(gate_changes(g[0] if g else None, runner), len(g[0]) if g else 0)]
    lines.append("")
    return "\n".join(lines)
