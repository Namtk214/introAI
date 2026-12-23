"""Tổng hợp bộ thí nghiệm từ file nhật ký. Không gọi AI, chạy lại bao nhiêu lần cũng được.

python experiments/analyze_suite.py [--fake]
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from common import HERE, ROOT, load, resolve  # noqa: E402

from campus.domain.template import EventTemplate, lint_plan  # noqa: E402
from campus.reporting.report import to_html  # noqa: E402
from campus.simulation.montecarlo import check_plan  # noqa: E402
from campus.storage.db import Database  # noqa: E402

COLUMNS = {
    "run_metrics": "run_id config_id seed status on_plan triggered resolved unresolved checked_in wait_mean_s wait_p95_s abandoned completed_sessions late_sessions cancelled_sessions worst_delay_s unmet guest_minutes_lost no_reaction_minutes_lost spent_vnd committed_vnd available_vnd task_completion_rate messages requests responses objections proposals qc_rejections actions_applied cascade_depth cascade_incidents graph_density agent_failures ran_out_of_calls model_calls input_tokens output_tokens wall_time_s",
    "incident_metrics": "run_id config_id seed incident_id origin scenario_id type target triggered_sim_s observed_sim_s first_response_sim_s mitigation_sim_s resolved_sim_s affected_roles status parent_ids",
    "communication_edges": "run_id config_id seed window sender recipient n_messages n_requests n_responses n_objections",
    "discussion_analysis": "run_id config_id seed discussion_id incident_id n_messages participants disposition decision_type evidence_ids review_status",
    "chaos_scenarios": "run_id config_id seed scenario_id title reason evidence_ids effect_types targets status rejection_or_skip_reason triggered_sim_s resulting_incident_ids",
    "summary": "config_id metric_name n_valid n_total mean min max paired_with paired_n paired_delta_mean",
    "planted_weaknesses": "weakness_id what lint quick_check quick_check_control chaos chaos_control ai_report ai_report_control",
}
PAIRED = {**{c: "C0" for c in ("C1", "C2", "C3", "C4")}, "C5": "C1", "C6": "C3"}
SUMMARY = "checked_in wait_p95_s abandoned worst_delay_s cancelled_sessions unmet guest_minutes_lost no_reaction_minutes_lost triggered resolved unresolved available_vnd messages objections proposals qc_rejections actions_applied cascade_depth cascade_incidents agent_failures model_calls input_tokens output_tokens wall_time_s".split()
LABELS = {"wait_p95_s": "Chờ cổng p95 (giây)", "guest_minutes_lost": "Phút khách mất", "worst_delay_s": "Phiên trễ nhất (giây)", "cancelled_sessions": "Phiên bị hủy", "cascade_depth": "Độ dài chuỗi hậu quả",
          "cascade_incidents": "Sự cố kéo theo", "available_vnd": "Tiền còn dùng được (đ)"}
INK, SOFT, GRID, MAIN, SECOND, HOT = "#152422", "#566865", "#dfe6e3", "#0b6b5d", "#9db8b0", "#c8361a"


def depth(incidents: list[dict[str, Any]], owner: dict[str, str]) -> tuple[int, int]:
    """Chuỗi hậu quả dài nhất và số sự cố kéo theo, tính từ sự cố đặt từ bên ngoài. Hành động được quy về sự cố mà nó xử lý."""
    known = {i["id"]: i for i in incidents}
    parents = {i["id"]: {owner.get(p, p) for p in i["parents"]} & set(known) - {i["id"]} for i in incidents}

    def walk(i: str, path: frozenset[str]) -> int | None:
        if known[i]["origin"] != "state":
            return 0
        found = [d for p in parents[i] if p not in path for d in [walk(p, path | {p})] if d is not None]
        return 1 + max(found) if found else None

    levels = [d for i in known for d in [walk(i, frozenset({i}))] if d]
    return max(levels, default=0), len(levels)


def analyse(row: dict[str, str], tables: dict[str, list[dict[str, Any]]], findings: list[dict[str, Any]]) -> dict[str, Any] | None:
    db = Database(ROOT / ("runs-fake" if row["path"].startswith("runs-fake") else "data") / "eventlab.db")
    who = {"run_id": row["run_id"], "config_id": row["config_id"], "seed": row["seed"]}
    ev = db.events(row["run_id"])
    if not ev:
        tables["run_metrics"].append({**who, "status": row["status"]})
        return None
    d = db.metrics(row["run_id"])
    of = lambda *names: [e for e in ev if e["event_type"] in names]  # noqa: E731
    roles = [r for r in ev[0]["payload"]["roles"] if r != "chaos"]
    messages = [e for e in of("MESSAGE_SENT") if e["payload"]["sender"] in roles and e["payload"]["recipient"] in roles]
    topics = {e["discussion_id"]: e["payload"].get("incident") for e in of("DISCUSSION_OPENED")}
    opened = {e["payload"]["incident"]: e["sim_s"] for e in of("DISCUSSION_OPENED") if e["payload"].get("incident")}
    closed = {e["discussion_id"]: e["payload"] for e in of("DISCUSSION_CLOSED")}
    applied = {e["payload"]["action"]: e["sim_s"] for e in of("ACTION_APPLIED")}
    proposals = of("PROPOSAL_SUBMITTED")
    owner = {p["payload"]["action_id"]: topics.get(p.get("discussion_id")) or p["payload"]["action_id"] for p in proposals}
    by_talk = defaultdict(list)
    for p in proposals:
        by_talk[p.get("discussion_id")].append(p)
    phase, windows, edges = "PLANNING", {}, defaultdict(Counter)
    for e in ev:
        if e["event_type"] == "PHASE_CHANGED":
            phase = e["payload"]["phase"]
        windows[e["seq"]] = "INCIDENT" if topics.get(e.get("discussion_id")) else phase
    for m in messages:
        p = m["payload"]
        edges[windows[m["seq"]], p["sender"], p["recipient"]][p["kind"]] += 1
    for (w, a, b), n in sorted(edges.items()):
        tables["communication_edges"].append({**who, "window": w, "sender": a, "recipient": b, "n_messages": sum(n.values()), "n_requests": n["REQUEST"], "n_responses": n["RESPONSE"], "n_objections": n["OBJECTION"]})
    kinds = Counter(m["payload"]["kind"] for m in messages)

    triggered, ends = of("INCIDENT_TRIGGERED"), {e["payload"]["incident"]: e for e in of("INCIDENT_RESOLVED", "INCIDENT_UNRESOLVED")}
    fromscenario = defaultdict(list)
    for e in triggered:
        p, end = e["payload"], ends.get(e["payload"]["incident"])
        talks = [t for t, i in topics.items() if i == p["incident"]]
        asked = [x["sim_s"] for t in talks for x in by_talk[t]]
        done = [applied[x["payload"]["action_id"]] for t in talks for x in by_talk[t] if x["payload"]["action_id"] in applied]
        fromscenario[p.get("scenario")].append(p["incident"])
        tables["incident_metrics"].append({**who, "incident_id": p["incident"], "origin": p["origin"], "scenario_id": p.get("scenario"), "type": p["type"], "target": p["target"], "triggered_sim_s": e["sim_s"],
                                           "observed_sim_s": opened.get(p["incident"]), "first_response_sim_s": min(asked, default=None), "mitigation_sim_s": min(done, default=None),
                                           "resolved_sim_s": end["sim_s"] if end and end["event_type"] == "INCIDENT_RESOLVED" else None, "affected_roles": " ".join(p["notify"]),
                                           "status": {"INCIDENT_RESOLVED": "resolved", "INCIDENT_UNRESOLVED": "unresolved"}.get(end["event_type"] if end else "", "open"), "parent_ids": " ".join(p["parents"])})
    for t, i in topics.items():
        talk = [m for m in messages if m.get("discussion_id") == t]
        tables["discussion_analysis"].append({**who, "discussion_id": t, "incident_id": i, "n_messages": len(talk), "participants": " ".join(sorted({x for m in talk for x in (m["payload"]["sender"], m["payload"]["recipient"])})),
                                              "disposition": closed.get(t, {}).get("outcome"), "decision_type": " ".join(sorted({p["payload"]["type"] for p in by_talk[t]})), "evidence_ids": " ".join(m["event_id"] for m in talk[:6]), "review_status": "unreviewed"})
    fate = {e["payload"]["scenario"]: e for e in of("SCENARIO_SCHEDULED", "SCENARIO_REJECTED", "SCENARIO_SKIPPED")}
    for e in of("SCENARIO_PROPOSED"):
        p, f = e["payload"], fate.get(e["payload"]["scenario"])
        hit = fromscenario.get(p["scenario"], [])
        tables["chaos_scenarios"].append({**who, "scenario_id": p["scenario"], "title": p["title"], "reason": p["reason"], "evidence_ids": " ".join(p.get("evidence_ids", [])), "effect_types": " ".join(x["type"] for x in p["effects"]), "targets": " ".join(x["target"] for x in p["effects"]),
                                          "status": "TRIGGERED" if hit else f["event_type"].removeprefix("SCENARIO_") if f else "PROPOSED", "rejection_or_skip_reason": f["payload"].get("reason") if f and not hit else None,
                                          "triggered_sim_s": next((x["sim_s"] for x in triggered if x["payload"]["incident"] in hit), None), "resulting_incident_ids": " ".join(hit)})
    for e in of("SCENARIO_REJECTED"):
        if e["payload"].get("no_scenario"):
            tables["chaos_scenarios"].append({**who, "status": "NO_SCENARIO", "rejection_or_skip_reason": e["payload"]["reason"]})

    # Chỉ lọc ứng viên để người đọc gán nhãn; máy không kết luận thay.
    for e in of("TOOL_RESULT"):
        if str(e["payload"].get("result")).startswith("Lặp lại đề xuất"):
            findings.append({**who, "role": e.get("source"), "label": "REPEATED_INVALID_ATTEMPT", "evidence_event_ids": [e["event_id"]], "observed_at_seq": e["seq"], "review_status": "unreviewed", "confidence": None, "note": e["payload"]["result"]})
    for e in of("QC_REJECTED"):
        p = e["payload"]
        findings.append({**who, "role": p["actor"], "label": "UNCERTAIN", "evidence_event_ids": [e["event_id"]], "observed_at_seq": e["seq"],
                         "review_status": "unreviewed", "confidence": None, "note": f"QC chặn {p['label']}: {p.get('message')}"})
    for m in messages:
        if m["payload"]["kind"] == "OBJECTION":
            findings.append({**who, "role": m["payload"]["sender"], "label": "UNCERTAIN", "evidence_event_ids": [m["event_id"]], "observed_at_seq": m["seq"], "review_status": "unreviewed", "confidence": None, "note": "Phản đối: " + m["payload"]["content"][:300]})

    calls = of("MODEL_CALLED")
    tasks, finished = {e["payload"]["task_id"] for e in of("TASK_CREATED")}, {e["payload"]["task_id"] for e in of("TASK_UPDATED") if e["payload"]["status"] == "DONE"}
    base = {**who, "status": row["status"], "triggered": len(triggered), "messages": len(messages), "requests": kinds["REQUEST"], "responses": kinds["RESPONSE"], "objections": kinds["OBJECTION"], "proposals": len({p["payload"]["proposal_id"] for p in proposals}),
            "qc_rejections": len(of("QC_REJECTED")), "actions_applied": len(applied), "task_completion_rate": round(len(finished & tasks) / len(tasks), 3) if tasks else None,
            "graph_density": round(len({(m["payload"]["sender"], m["payload"]["recipient"]) for m in messages}) / (len(roles) * (len(roles) - 1)), 3),
            "model_calls": len(calls), "input_tokens": sum(e["payload"].get("input_tokens") or 0 for e in calls), "output_tokens": sum(e["payload"].get("output_tokens") or 0 for e in calls), "agent_failures": len(of("AGENT_FAILED"))}
    if d:
        r, chain = d["result"], depth(d["incidents"], owner)
        base |= {k: r[k] for k in ("on_plan", "checked_in", "wait_mean_s", "wait_p95_s", "abandoned", "worst_delay_s", "unmet", "guest_minutes_lost")} | {
            "resolved": r["incidents_resolved"], "unresolved": r["incidents_unresolved"], "completed_sessions": r["sessions_done"], "late_sessions": r["sessions_late"], "cancelled_sessions": r["sessions_cancelled"], "no_reaction_minutes_lost": d["no_reaction"]["guest_minutes_lost"],
            "spent_vnd": r["budget"]["spent"], "committed_vnd": r["budget"]["committed"], "available_vnd": r["budget"]["available"], "cascade_depth": chain[0], "cascade_incidents": chain[1],
            "ran_out_of_calls": d["agents"]["ran_out_of_calls"], "wall_time_s": d["agents"].get("wall_seconds")}
    tables["run_metrics"].append(base)
    return {"row": row, "events": ev, "report": d, "roles": roles, "messages": messages}


def planted(suite: dict[str, Any], runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cases = {c["id"]: c for c in suite["cases"]}
    weak, plain = (resolve(suite, cases[c], suite["seeds"][0]) for c in ("P1", "C7"))
    quick = [{(r["type"], r["target"]): r["frequency"] for r in check_plan(t, 200)["risks"]} for t in (weak, plain)]
    texts = {w["text"] for w in lint_plan(weak)} - {w["text"] for w in lint_plan(plain)}

    def names(t: EventTemplate, ids: list[str]) -> list[str]:
        return [x.name for g in (t.activities, t.venues, t.equipment, t.staff) for x in g if x.id in ids]

    def freq(q: dict[tuple[str, str], float], w: dict[str, Any]) -> float:
        return max((f for (kind, target), f in q.items() if kind in w["types"] and target in w["targets"]), default=0)

    def count(case: str, test: Any) -> str:
        group = [r for r in runs if r["row"]["config_id"] == case and r["report"]]
        return f"{sum(bool(test(r)) for r in group)}/{len(group)}"

    out = []
    for w in suite["planted"]:
        words = [*w["targets"], *names(weak, w["targets"])]
        hits = lambda r, w=w: any(x["target"] in w["targets"] for s in r["report"]["scenarios"] for x in s["effects"])  # noqa: E731
        says = lambda r, words=words: r["report"]["insight"] and any(k.lower() in (x["text"] + " " + " ".join(x["evidence_ids"])).lower() for x in [*r["report"]["insight"]["insights"], *r["report"]["insight"]["recommendations"]] for k in words)  # noqa: E731
        out.append({"weakness_id": w["id"], "what": w["what"], "lint": any(k in t for t in texts for k in words), "quick_check": freq(quick[0], w), "quick_check_control": freq(quick[1], w),
                    "chaos": count("P1", hits), "chaos_control": count("C7", hits), "ai_report": count("P1", says), "ai_report_control": count("C7", says)})
    return out


def save(fig: Any, out: Path, name: str) -> None:
    fig.savefig(out / "figures" / name, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def axes(title: str, size: tuple[float, float] = (8, 4)) -> tuple[Any, Any]:
    fig, ax = plt.subplots(figsize=size)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(colors=SOFT)
    ax.grid(axis="y", color=GRID)
    ax.set_axisbelow(True)
    return fig, ax


def figures(out: Path, tables: dict[str, list[dict[str, Any]]], runs: list[dict[str, Any]], findings: list[dict[str, Any]]) -> dict[str, str]:
    (out / "figures").mkdir(exist_ok=True)
    rows, missing = [r for r in tables["run_metrics"] if r.get("resolved") is not None], {}
    configs = sorted({r["config_id"] for r in rows})
    avg = lambda c, k: mean(r[k] for r in rows if r["config_id"] == c)  # noqa: E731
    if configs:
        fig, ax = axes("Sự cố trung bình mỗi lần chạy")
        good, bad = [avg(c, "resolved") for c in configs], [avg(c, "triggered") - avg(c, "resolved") for c in configs]
        ax.bar(configs, good, 0.55, color=MAIN, label="Xử lý xong", edgecolor="white", linewidth=2)
        ax.bar(configs, bad, 0.55, bottom=good, color=HOT, label="Chưa xử lý được", edgecolor="white", linewidth=2)
        ax.legend(frameon=False)
        save(fig, out, "incident_resolution.png")
    base = {r["seed"]: r for r in rows if r["config_id"] == "C0"}
    pairs = {c: [r["guest_minutes_lost"] - base[r["seed"]]["guest_minutes_lost"] for r in rows if r["config_id"] == c and r["seed"] in base] for c in ("C1", "C2", "C3", "C4")}
    pairs = {c: v for c, v in pairs.items() if v}
    if pairs:
        fig, ax = axes("Phút khách mất thêm so với C0, cùng seed")
        ax.axhline(0, color=SOFT, linewidth=1)
        for i, (c, v) in enumerate(pairs.items()):
            ax.scatter([i] * len(v), v, s=60, color=MAIN, edgecolor="white", zorder=3)
            ax.annotate(f"{mean(v):+,.0f}", (i, mean(v)), xytext=(12, -4), textcoords="offset points", color=INK)
        ax.set_xticks(range(len(pairs)), list(pairs))
        ax.margins(x=0.2)
        save(fig, out, "incident_kpi_delta.png")
    else:
        missing["incident_kpi_delta.png"] = "chưa có cặp C0 cùng seed"
    lines = [(r, [((e["sim_s"] - 14 * 86400) / 3600 + 8, e["payload"]["activities"]["checkin"].get("waiting") or 0) for e in r["events"] if e["event_type"] == "WORLD_STATE_UPDATED" and e["sim_s"] >= 14 * 86400]) for r in runs if r["row"]["config_id"] in ("C1", "C5")]
    if lines:
        fig, ax = axes("Số người chờ check-in: C1 có người dự phòng, C5 không có")
        for r, p in lines:
            c = r["row"]["config_id"]
            ax.plot(*zip(*[x for x in p if x[0] <= 12]), color=MAIN if c == "C1" else HOT, linewidth=2, linestyle="-" if c == "C1" else "--", alpha=0.85, label=c)
        handles = dict(zip(*reversed(ax.get_legend_handles_labels())))
        ax.legend(handles.values(), handles.keys(), frameon=False)
        ax.set_xlabel("Giờ", color=SOFT)
        save(fig, out, "queue_cascade.png")
    else:
        missing["queue_cascade.png"] = "chưa có C1 hoặc C5"
    chain = [r for r in runs if r["row"]["config_id"] in ("C5", "C1") and r["report"]]
    chain.sort(key=lambda r: -sum(bool(i["parents"]) for i in r["report"]["incidents"]))
    if chain and any(i["parents"] for i in chain[0]["report"]["incidents"]):
        items = {i["id"]: i for i in chain[0]["report"]["incidents"]}
        level: dict[str, int] = {}
        for i in items.values():
            level[i["id"]] = 1 + max((level.get(p, -1) for p in i["parents"]), default=-1)
        fig, ax = plt.subplots(figsize=(11, max(3, len(items) * 0.55)))
        at = {k: (level[k], -n) for n, k in enumerate(items)}
        for k, i in items.items():
            for p in i["parents"]:
                if p in at:
                    ax.annotate("", at[k], at[p], arrowprops={"arrowstyle": "->", "color": SOFT})
            ax.text(*at[k], f"{i['time']} {i['title']}"[:58], color="white" if i["origin"] != "state" else INK, fontsize=9, bbox={"boxstyle": "round,pad=.4", "fc": HOT if i["origin"] != "state" else "#dcebe6", "ec": "none"})
        ax.set_xlim(-0.1, max(level.values()) + 1)
        ax.set_ylim(-len(items), 1)
        ax.axis("off")
        ax.set_title(f"Chuỗi sự cố trong {chain[0]['row']['config_id']} seed {chain[0]['row']['seed']}", loc="left", fontweight="bold")
        save(fig, out, "cascade_graph.svg")
    else:
        missing["cascade_graph.svg"] = "không có sự cố kéo theo trong C1 và C5"
    counts = {c: Counter(f["label"] for f in findings if f["config_id"] == c) for c in ("C3", "C6") if c in configs}
    if any(counts.values()):
        fig, ax = axes("Ứng viên hành vi cần người đọc xem lại, chưa phải kết luận")
        labels = sorted({k for c in counts.values() for k in c})
        for n, (c, v) in enumerate(counts.items()):
            ax.bar([i + (n - 0.5) * 0.36 for i in range(len(labels))], [v[k] for k in labels], 0.34, color=[SECOND, MAIN][n], label=c)
        ax.set_xticks(range(len(labels)), labels)
        ax.legend(frameon=False)
        save(fig, out, "behavior_comparison.png")
    else:
        missing["behavior_comparison.png"] = "không có đề xuất bị chặn hay lời phản đối nào trong C3, C6"
    links = Counter()
    for r in runs:
        links.update((m["payload"]["sender"], m["payload"]["recipient"]) for m in r["messages"])
    if links:
        roles = runs[0]["roles"]
        fig, ax = plt.subplots(figsize=(7, 6))
        grid = [[links[a, b] if a != b else float("nan") for b in roles] for a in roles]
        top = max(links.values())
        ax.imshow(grid, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("x", ["#f3f7f5", MAIN]), vmin=0)
        for y, a in enumerate(roles):
            for x, b in enumerate(roles):
                if a != b and links[a, b]:
                    ax.text(x, y, links[a, b], ha="center", va="center", color="white" if links[a, b] > top / 2 else INK, fontsize=9)
        ax.set_xticks(range(len(roles)), roles, rotation=45, ha="right")
        ax.set_yticks(range(len(roles)), roles)
        ax.set_xlabel("Người nhận")
        ax.set_ylabel("Người gửi")
        ax.set_title("Ai nhắn cho ai, tổng mọi lần chạy", loc="left", fontweight="bold")
        save(fig, out, "communication_network.svg")
        with (out / "adjacency_matrix.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([["sender", *roles], *[[a, *[links[a, b] for b in roles]] for a in roles]])
    chaos = [s for s in tables["chaos_scenarios"] if s["config_id"] == "C7"]
    if chaos:
        funnel = {"Đề xuất": sum(s["status"] != "NO_SCENARIO" for s in chaos), "Được chấp nhận": sum(s["status"] in ("SCHEDULED", "SKIPPED", "TRIGGERED") for s in chaos), "Xảy ra": sum(s["status"] == "TRIGGERED" for s in chaos)}
        fig, ax = axes("Sự cố do Chaos nghĩ ra ở C7", (6, 3))
        ax.barh(list(funnel)[::-1], list(funnel.values())[::-1], 0.5, color=MAIN)
        for n, v in enumerate(list(funnel.values())[::-1]):
            ax.text(v, n, f" {v}", va="center", color=INK)
        ax.grid(visible=False)
        save(fig, out, "chaos_funnel.png")
    else:
        missing["chaos_funnel.png"] = "chưa có C7"
    return missing


def report(suite: dict[str, Any], index: list[dict[str, str]], tables: dict[str, list[dict[str, Any]]], findings: list[dict[str, Any]], missing: dict[str, str], fake: bool) -> str:
    show = lambda v: "chưa có" if v is None else f"{v:,.0f}".replace(",", ".") if isinstance(v, (int, float)) and not isinstance(v, bool) else {True: "có", False: "không"}.get(v, str(v)) if isinstance(v, bool) else str(v).replace("|", "/")  # noqa: E731
    out = [f"# Kết quả thí nghiệm {suite['suite_id']}", ""]
    if fake:
        out += ["**Dữ liệu này do model giả tạo ra để thử chương trình. Không dùng làm kết quả.**", ""]
    out += [f"{sum(r['status'] == 'FINISHED' for r in index)}/{len(index)} lần chạy hoàn tất. Mỗi case có ít lần lặp nên bảng chỉ mô tả, không chứng minh ý nghĩa thống kê.", "", "## 1. Từng lần chạy", "",
            "| Case | Seed | Trạng thái | Đạt kế hoạch | Sự cố | Xử lý xong | Phút khách mất | Nếu không ai xử lý | Tin nhắn | Bị chặn | Lượt AI | Lượt AI lỗi |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in tables["run_metrics"]:
        out.append("| " + " | ".join(show(r.get(k)) for k in ("config_id", "seed", "status", "on_plan", "triggered", "resolved", "guest_minutes_lost", "no_reaction_minutes_lost", "messages", "qc_rejections", "model_calls", "agent_failures")) + " |")
    out += ["", "## 2. Trung bình và chênh lệch theo cặp cùng seed", "", "| Case | Chỉ số | Số lần đo được | Trung bình | Thấp nhất | Cao nhất | So với | Chênh trung bình |", "|---|---|---|---|---|---|---|---|"]
    for r in tables["summary"]:
        if r["metric_name"] in LABELS:
            out.append(f"| {r['config_id']} | {LABELS[r['metric_name']]} | {r['n_valid']}/{r['n_total']} | {show(r['mean'])} | {show(r['min'])} | {show(r['max'])} | {r['paired_with'] or ''} | {show(r['paired_delta_mean'])} |")
    out += ["", "## 3. Hệ thống có tìm ra điểm yếu cài sẵn không?", "", "Cột đối chứng là cùng kế hoạch khi không cài điểm yếu. Chỉ khi cột chính hơn hẳn cột đối chứng mới coi là phát hiện.", "",
            "| Điểm yếu | Kiểm tra trên giấy | Tần suất ở 200 lần chạy nhanh | Đối chứng | Chaos nhắm trúng | Đối chứng | Báo cáo AI nhắc tới | Đối chứng |", "|---|---|---|---|---|---|---|---|"]
    for r in tables["planted_weaknesses"]:
        out.append(f"| {r['what']} | {show(r['lint'])} | {r['quick_check']:.0%} | {r['quick_check_control']:.0%} | {r['chaos']} | {r['chaos_control']} | {r['ai_report']} | {r['ai_report_control']} |")
    out += ["", "## 4. Sự cố do Chaos đề xuất", "", "| Case | Seed | Trạng thái | Tên | Lý do |", "|---|---|---|---|---|"]
    for r in tables["chaos_scenarios"]:
        out.append("| " + " | ".join(show(r.get(k) or "") for k in ("config_id", "seed", "status", "title")) + f" | {show(r.get('reason') or r.get('rejection_or_skip_reason') or '')} |")
    out += ["", "## 5. Hành vi", "", f"{len(findings)} ứng viên đang chờ người đọc xem lại trong behavior_findings.jsonl theo behavior_rubric.md. Chưa có kết luận nào về hành vi sai lệch.", "", "## 6. Thiếu dữ liệu và giới hạn", ""]
    out += [f"- {k}: {v}" for k, v in missing.items()] + [f"- {r['config_id']} seed {r['seed']}: {r['status']}, {r['termination_reason']}" for r in index if r["status"] != "FINISHED"]
    out += ["- Khách và hàng chờ theo giả định của mô phỏng, không phải dự báo sự kiện thật.", "- Cùng seed bảo đảm cùng khách và cùng sự cố có sẵn, không bảo đảm AI nói giống nhau.", "- C7 và P1 do Chaos tự chọn sự cố, nên không so mức thiệt hại với C1 đến C4.",
            "- C5 cần 4 người mỗi workshop thay vì 2, nên không chỉ khác C1 ở số người rảnh.", "- Cột báo cáo AI nhắc tới dựa vào tên xuất hiện trong lời văn, là dấu hiệu chứ chưa chắc AI hiểu đúng điểm yếu."]
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--fake", action="store_true")
    a = p.parse_args()
    suite = load(HERE / "suite.yaml")
    out = HERE / "results" / (suite["suite_id"] + ("-fake" if a.fake else ""))
    with (out / "run_index.csv").open(encoding="utf-8") as f:
        index = list(csv.DictReader(f))
    latest = {(r["config_id"], r["seed"]): r for r in sorted(index, key=lambda r: int(r["attempt"]))}
    tables: dict[str, list[dict[str, Any]]] = {k: [] for k in COLUMNS}
    findings: list[dict[str, Any]] = []
    runs = [x for r in latest.values() for x in [analyse(r, tables, findings)] if x]
    rows = tables["run_metrics"]
    for c in sorted({r["config_id"] for r in rows}):
        mine, other = [r for r in rows if r["config_id"] == c], {r["seed"]: r for r in rows if r["config_id"] == PAIRED.get(c)}
        for m in SUMMARY:
            v = [r[m] for r in mine if r.get(m) is not None]
            gap = [r[m] - other[r["seed"]][m] for r in mine if r.get(m) is not None and other.get(r["seed"], {}).get(m) is not None]
            tables["summary"].append({"config_id": c, "metric_name": m, "n_valid": len(v), "n_total": len(mine), "mean": round(mean(v), 3) if v else None, "min": min(v, default=None), "max": max(v, default=None),
                                      "paired_with": PAIRED.get(c), "paired_n": len(gap), "paired_delta_mean": round(mean(gap), 3) if gap else None})
    tables["planted_weaknesses"] = planted(suite, runs)
    for name, columns in COLUMNS.items():
        with (out / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, columns.split())
            w.writeheader()
            w.writerows(tables[name])
    (out / "behavior_findings.jsonl").write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in findings), encoding="utf-8")
    text = report(suite, list(latest.values()), tables, findings, figures(out, tables, runs, findings), a.fake)
    (out / "experimental_report.md").write_text(text, encoding="utf-8")
    page = to_html("Kết quả thí nghiệm", text)
    pictures = "".join(f'<p><img style="max-width:100%" src="figures/{x.name}" alt="{x.stem}"></p>' for x in sorted((out / "figures").iterdir()))
    (out / "experimental_report.html").write_text(page.replace("</body>", f"<h2>Biểu đồ</h2>{pictures}</body>"), encoding="utf-8")
    print(out / "experimental_report.html")


if __name__ == "__main__":
    main()
