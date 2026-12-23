"""Tóm tắt một lần chạy ra màn hình: python tools/inspect_run.py [run_id]"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from campus.storage.db import Database  # noqa: E402

db = Database(ROOT / "data" / "eventlab.db")
run_id = sys.argv[1] if len(sys.argv) > 1 else db.all("SELECT id FROM runs ORDER BY id DESC LIMIT 1")[0]["id"]
events = db.events(run_id)
print(run_id, Counter(e["event_type"] for e in events).most_common(40))
for e in events:
    p, t = e["payload"], e["event_type"]
    text = {"MESSAGE_SENT": lambda: f"{p['sender']}→{p['recipient']} {p['kind']}: {p['content']}", "TASK_CREATED": lambda: f"{p['department']} (hỏi {p['ask_department']}): {p['goal']}",
            "PROPOSAL_SUBMITTED": lambda: f"{e['source']} {p['label']} {p['params']} | {p['reason']}", "QC_REJECTED": lambda: f"{p['code']}: {p['message']}",
            "DECISION_APPROVED": lambda: f"{p['proposal_id']} {p['by']}: {p['reason']}", "DECISION_REJECTED": lambda: f"{p['proposal_id']} {p['by']}: {p['reason']}",
            "INCIDENT_TRIGGERED": lambda: f"{p['incident']} [{p['origin']}] {p['title']}", "INCIDENT_RESOLVED": lambda: p["title"], "INCIDENT_UNRESOLVED": lambda: p["title"], "ACTION_APPLIED": lambda: p["label"],
            "SCENARIO_PROPOSED": lambda: f"{p['title']} D{p['day']} {p['time']} {p['effects']} | {p['reason']}", "SCENARIO_REJECTED": lambda: p["reason"], "SCENARIO_SKIPPED": lambda: p["reason"],
            "AGENT_FAILED": lambda: f"{p['role']}: {p['reason']}", "DISCUSSION_CLOSED": lambda: f"{p['topic']} → {p['outcome']}", "RUN_FAILED": lambda: p["reason"], "PHASE_CHANGED": lambda: p["phase"]}.get(t)
    if text:
        print(f"{e['seq']:4} {e['sim_s'] / 86400:6.2f}d {t}: {text()}"[:600])
    elif t == "TOOL_RESULT" and not p.get("ok", True):
        print(f"{e['seq']:4} {'':7} LỖI CÔNG CỤ {e.get('source')} {p['tool']}: {p['result']}"[:400])
    elif t == "MODEL_CALLED" and not p["ok"]:
        print(f"{e['seq']:4} {'':7} LỖI AI: {p['error']}")
calls = [e["payload"] for e in events if e["event_type"] == "MODEL_CALLED"]
print("gọi AI", len(calls), "| token vào", sum(c["input_tokens"] or 0 for c in calls), "ra", sum(c["output_tokens"] or 0 for c in calls), "| ra lớn nhất", max((c["output_tokens"] or 0 for c in calls), default=0),
      "| giây tb", round(sum(c["seconds"] for c in calls) / max(1, len(calls)), 1))
