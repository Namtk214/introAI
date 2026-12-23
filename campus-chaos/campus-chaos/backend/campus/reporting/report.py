"""Báo cáo: số liệu do code tính, nhận định do AI viết và phải gắn bằng chứng."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from campus.domain.template import Effect, EventTemplate, lint_plan, tod
from campus.simulation.engine import Engine, summarize
from campus.simulation.insights import analyze
from campus.simulation.montecarlo import INCIDENT_LABELS, check_plan

if TYPE_CHECKING:
    from campus.runtime.run import Run

CHECK_LABELS = {"on_time": "Đúng giờ", "queue": "Chờ vào cổng", "attendance": "Đủ khách", "demand": "Đủ chỗ", "budget": "Trong ngân sách"}
ORIGIN = {"chaos": "Chaos đặt ra", "scripted": "Kịch bản có sẵn", "manual": "Người dùng thêm", "state": "Tự phát sinh", "sampled": "Rủi ro ngẫu nhiên"}


def replay(t: EventTemplate, scenarios: list[dict[str, Any]]) -> dict[str, Any]:
    """Cùng thế giới, cùng sự cố, nhưng không ai xử lý. Dùng để đối chiếu."""
    e = Engine(t, ticks=False)
    for s in scenarios:
        e.schedule_incident(s["id"], s["title"], "chaos", s["at"], [Effect(**x) for x in s["effects"]], s.get("only_if_running"), s["id"])
    e.run_to_end()
    return summarize(e)


def build(run: "Run") -> dict[str, Any]:
    t, e, events = run.t, run.engine, run.journal.events
    result = summarize(e)
    first: dict[str, int] = {}
    for x in events:
        if x["event_type"] == "INCIDENT_TRIGGERED":
            first[x["payload"]["incident"]] = x["seq"]
    applied = {x["payload"]["action"]: x["sim_s"] for x in events if x["event_type"] == "ACTION_APPLIED"}
    failed = {x["payload"]["action"] for x in events if x["event_type"] == "ACTION_FAILED"}
    submitted = [x for x in events if x["event_type"] == "PROPOSAL_SUBMITTED"]
    refused = {x["payload"]["proposal_id"]: x["payload"] for x in events if x["event_type"] in ("QC_REJECTED", "DECISION_REJECTED")}
    layer1 = check_plan(t, 200)
    seen = {(r["type"], r["target"]): r["frequency"] for r in layer1["risks"]}
    decisions = []
    for x in submitted:
        p = x["payload"]
        no = refused.get(p["proposal_id"])
        decisions.append({"proposal_id": p["proposal_id"], "action_id": p["action_id"], "actor": x.get("source"), "label": p["label"], "params": p["params"], "reason": p["reason"],
                          "cost": p["cost"], "time": t.label(x["sim_s"]), "seq": x["seq"], "discussion": x.get("discussion_id"),
                          "outcome": "applied" if p["action_id"] in applied else "failed" if p["action_id"] in failed else "refused" if no else "scheduled",
                          "note": (no or {}).get("message") or (no or {}).get("reason")})
    incidents = []
    for i in e.incidents.values():
        discussion = next((d for d in run.discussions.values() if d["incident"] == i.id), None)
        incidents.append({
            "id": i.id, "type": i.type, "type_label": INCIDENT_LABELS.get(i.type, i.type), "title": i.title, "origin": i.origin, "origin_label": ORIGIN.get(i.origin, i.origin), "target_name": e.name_of(i.target),
            "time": t.label(i.opened), "status": i.status, "parents": [c for c in i.causes], "minutes_open": round(((i.resolved or e.now) - i.opened) / 60, 1),
            "minutes_to_response": round((i.first_response - i.opened) / 60, 1) if i.first_response is not None else None,
            "seq": first.get(i.id), "messages": len(discussion["messages"]) if discussion else 0, "discussion": discussion["id"] if discussion else None,
            "actions": [d["label"] for d in decisions if discussion and d["discussion"] == discussion["id"] and d["outcome"] in ("applied", "scheduled")],
            "layer1_frequency": seen.get((i.type, i.target)), "why": next((s["reason"] for s in run.scenarios if s["id"] == i.scenario), None),
        })
    # Sự cố gốc thường được xử lý qua các sự cố kéo theo, nên ghi cả hành động ở đó.
    for i in reversed(incidents):
        i["later_actions"] = [a for child in incidents if i["id"] in child["parents"] for a in [*child["actions"], *child.get("later_actions", [])]]
    shocks = [*run.scenarios, *run.scenarios_manual]
    return {
        "run_id": run.id, "name": t.name, "template": t.id, "model": run.model, "seed": t.seed, "chaos_mode": t.chaos.mode, "as_of_seq": run.journal.seq, "parent_run": run.parent_run,
        "source_note": t.source_note, "open": t.open, "prep_days": t.prep_days, "success": t.success.model_dump(), "target": t.audience.target,
        "plan_warnings": lint_plan(t), "result": result,
        "quiet": replay(t.model_copy(update={"incidents": []}), []), "no_reaction": replay(t, shocks),
        "incidents": incidents, "decisions": decisions, "scenarios": [{**s, "triggered": any(i.scenario == s["id"] for i in e.incidents.values())} for s in run.scenarios],
        "unmodelled": run.unmodelled, "tasks": list(run.tasks.values()), "layer1": layer1, "deep": analyze(t), "insight": None, "agents": run.agent_stats(),
    }


def ripples(d: dict[str, Any]) -> list[dict[str, str]]:
    """Hoạt động mất nhiều khách so với lúc không có sự cố. Chỉ nêu nguyên nhân khi lịch thật cho thấy có phiên trễ lấn vào giờ đó."""
    usual, rows = {a["id"]: a for a in d["quiet"]["activities"]}, d["result"]["activities"]
    base = d["prep_days"] * 86400 - tod(d["open"])
    clock = lambda s: f"{(s - base) // 3600 % 24:02d}:{(s - base) % 3600 // 60:02d}"  # noqa: E731
    out = []
    for a in rows:
        was = usual[a["id"]]
        gone = was["attended"] - a["attended"]
        if a["status"] == "cancelled" or a["actual_start"] is None or a["actual_end"] is None or gone < max(15, 0.25 * was["attended"]):
            continue
        shared = lambda s: 0 if None in (s["actual_start"], s["actual_end"]) else min(s["actual_end"], a["actual_end"]) - max(s["actual_start"], a["actual_start"])  # noqa: E731,B023
        late = [s for s in rows if s["kind"] == "session" and s["id"] != a["id"] and (s["delay_s"] or 0) > 0 and shared(s) > (a["actual_end"] - a["actual_start"]) / 3 and shared(s) > shared(usual[s["id"]]) + 60]
        left = f" Còn thừa {a['stock_left']} phần." if a["stock_left"] else ""
        why = "Chưa xác định được nguyên nhân từ lịch chạy."
        if late:
            s = max(late, key=shared)
            why = f"{s['name']} trễ {minutes(s['delay_s']).replace(',0', '')} nên kéo tới {clock(s['actual_end'])}, trùng giờ {a['name']} ({clock(a['actual_start'])}–{clock(a['actual_end'])}). Khi một phiên bị trễ, cần lùi {a['name']} theo."
        out.append((gone, {"kind": "ripple", "big": f"{was['attended']} → {a['attended']} khách", "title": f"{a['name']} mất phần lớn khách" if gone > was["attended"] / 2 else f"{a['name']} mất nhiều khách", "detail": f"Khi không có sự cố có {was['attended']} lượt tham gia, lần này chỉ còn {a['attended']}. {why}{left}"}))
    return [x for _, x in sorted(out, key=lambda x: -x[0])[:2]]


def brief_for_agent(d: dict[str, Any]) -> str:
    keys = ("checked_in", "attendance_ratio", "wait_p95_s", "max_queue", "abandoned", "worst_delay_s", "sessions_cancelled", "unmet", "guest_minutes_lost")
    def pick(source: dict[str, Any]) -> dict[str, Any]:
        return {k: minutes(source[k]) if k.endswith("_s") else source[k] for k in keys}

    r = pick(d["result"])
    return json.dumps({
        "kết quả": r, "đạt tiêu chí": d["result"]["checks"], "nếu không có sự cố": pick(d["quiet"]), "cùng sự cố, không ai xử lý": pick(d["no_reaction"]),
        "sự cố": [{k: i[k] for k in ("id", "title", "origin_label", "time", "status", "minutes_open", "actions", "parents")} for i in d["incidents"][:14]],
        "quyết định": [{k: x[k] for k in ("action_id", "actor", "label", "params", "outcome", "note")} for x in d["decisions"][:16]],
        "lịch thật": [{"tên": a["name"], "tình trạng": a["status"], "trễ": minutes(a["delay_s"]), "lượt tham gia": a["attended"], "lượt khi không có sự cố": b["attended"]} for a, b in zip(d["result"]["activities"], d["quiet"]["activities"])],
        "ảnh hưởng dây chuyền (đã đo)": [f"{x['title']}. {x['detail']}" for x in ripples(d)],
        "phát hiện từ các phép thử (đã đo, đáng tin)": [f"{x['title']}. {x['detail']}" for x in d["deep"]["findings"]],
        "200 lần chạy nhanh": {"tỷ lệ đạt mọi tiêu chí": d["layer1"]["on_plan_rate"], "risks": [{k: x[k] for k in ("label", "target_name", "frequency", "extra_minutes_lost")} for x in d["layer1"]["risks"][:6]]},
    }, ensure_ascii=False)


def minutes(seconds: float | None) -> str:
    return "chưa có" if seconds is None else f"{seconds / 60:.1f} phút".replace(".", ",")


def to_html(title: str, md: str) -> str:
    """Chuyển đúng tập con Markdown mà báo cáo này dùng; mọi văn bản đều được escape."""
    import re
    from html import escape

    def inline(s: str) -> str:
        s = escape(s.replace("&lt;", "<"), quote=True)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        return re.sub(r"\[([^\]]+)\]\((/runs/[\w\-/?=]+)\)", r'<a href="\2">\1</a>', s)

    out, mode = [], ""
    for line in md.splitlines():
        kind = "table" if line.startswith("|") else "ul" if line.startswith("- ") else ""
        if mode and kind != mode:
            out.append(f"</{mode}>")
        if kind and kind != mode:
            out.append(f"<{kind}>")
            header = True
        mode = kind
        if kind == "table":
            if set(line) <= set("|-: "):
                continue
            tag = "th" if header else "td"
            header = False
            out.append("<tr>" + "".join(f"<{tag}>{inline(c.strip())}</{tag}>" for c in line.strip("|").split("|")) + "</tr>")
        elif kind == "ul":
            out.append(f"<li>{inline(line[2:])}</li>")
        elif line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            out.append(f"<h{level}>{inline(line[level + 1:])}</h{level}>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    if mode:
        out.append(f"</{mode}>")
    css = "body{font:16px/1.6 system-ui,sans-serif;max-width:860px;margin:40px auto;padding:0 20px;color:#1b1f24}table{border-collapse:collapse;width:100%;margin:12px 0}td,th{border-bottom:1px solid #d5dae0;padding:8px;text-align:left}td:not(:first-child){font-variant-numeric:tabular-nums}h2{margin-top:36px}"
    return f'<!doctype html><html lang="vi"><meta charset="utf-8"><title>{escape(title)}</title><style>{css}</style><body>{"".join(out)}</body></html>'
