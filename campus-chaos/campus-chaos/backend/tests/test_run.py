import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import load
from fake_model import fake_factory
from openharness.api.client import ApiMessageRequest
from openharness.engine.messages import ConversationMessage, TextBlock, ToolResultBlock, ToolUseBlock

from campus.runtime.client import ChatClient, ModelConfig, ModelError, to_wire
from campus.runtime.run import Run
from campus.runtime.tools import FinishArgs, InsightArgs, MessageArgs
from campus.simulation.engine import Engine
from campus.storage.db import Database
from campus.storage.journal import CorruptJournal, Journal


def types(run):
    return [e["event_type"] for e in run.journal.events]


async def play(tmp_path, template, **fake):
    run = Run("run-test", Database(tmp_path / "t.db"), template, "fake", fake_factory(**fake), pace_s=0)
    await asyncio.wait_for(run.execute(), 120)
    return run


async def test_full_run_on_every_template(tmp_path, any_template):
    run = await play(tmp_path, any_template)
    seen = types(run)
    assert run.status == "FINISHED", run.journal.events[-1]
    spawned = [e for e in run.journal.events if e["event_type"] == "SESSION_SPAWNED"]
    assert len(spawned) == len(any_template.departments) + 1 and len({e["payload"]["session_id"] for e in spawned}) == len(spawned)
    assert {e["payload"]["parent_session_id"] for e in spawned} == {"sess-bootstrap"}
    assert seen.index("PEER_EXCHANGE_CONFIRMED") < seen.index("PLAN_APPROVED")
    assert "ACTION_APPLIED" in seen and seen[-1] == "RUN_FINISHED"
    assert [e["seq"] for e in run.journal.events] == list(range(1, len(seen) + 1))
    talks = run.db.all("SELECT * FROM messages WHERE run_id='run-test'")
    assert len(talks) == seen.count("MESSAGE_SENT") and all(m["sender"] and m["summary"] for m in talks)
    assert run.db.one("SELECT status, on_plan, wall_s FROM runs")["status"] == "FINISHED" and run.db.one("SELECT count(DISTINCT role) AS n FROM turns")["n"] >= 4
    data = run.db.metrics("run-test")
    assert data["insight"]["headline"] and data["layer1"]["runs"] == 200 and data["unmodelled"]
    chaos = [i for i in data["incidents"] if i["origin"] == "chaos"]
    assert chaos and all(i["why"] for i in chaos)


async def test_future_chaos_plan_never_leaks(tmp_path, lab):
    log, exposed = [], []
    run = Run("run-test", Database(tmp_path / "t.db"), lab, "fake", fake_factory(log), pace_s=0)

    async def watch():
        triggered = False
        async for e in run.journal.stream(0):
            if e and e["event_type"] == "INCIDENT_TRIGGERED" and e["payload"]["origin"] == "chaos":
                triggered = True
            if e and not triggered and "Bí mật" in json.dumps(e, ensure_ascii=False):
                exposed.append(e)
    watcher = asyncio.create_task(watch())
    await run.execute()
    await asyncio.wait_for(watcher, 5)
    assert not exposed
    first = next(i for i, (r, _, text) in enumerate(log) if r != "chaos" and "Bí mật" in text)
    planned = next(i for i, (r, _, _) in enumerate(log) if r == "chaos")
    assert first > planned + 1  # chỉ xuất hiện sau khi đã xảy ra
    assert all("Bí mật" not in text or "SỰ CỐ" in text or "Sự cố đang mở" in text or "submit_report" in text for r, _, text in log if r != "chaos")


async def test_no_dialogue_means_failure_not_fake_chat(tmp_path, lab):
    run = await play(tmp_path, lab, mute=True)
    assert run.status == "FAILED" and "BOOTSTRAP_FAILED" in types(run) and "MESSAGE_SENT" not in types(run)


async def test_permissions(tmp_path, lab):
    run = Run("r", Database(tmp_path / "t.db"), lab, "fake", fake_factory(), pace_s=0)
    await run._bootstrap()
    names = {r: {t.name for t in s.registry.list_tools()} for r, s in run.sessions.items()}
    assert all("spawn_session" not in tools for r, tools in names.items() if r != "bootstrap")
    assert "send_message" not in names["chaos"] and "propose_scenario" not in names["director"]
    assert [r for r, tools in names.items() if "propose_shift" in tools] == ["hr"]
    assert not run.send_message(run.sessions["chaos"], "hr", "REQUEST", "xin chào", None, "c").ok
    hr, ops = run.sessions["hr"], run.sessions["logistics"]
    assert run.send_message(ops, "hr", "REQUEST", "Ai rảnh?", None, "c").ok
    assert not run.send_message(ops, "hr", "REQUEST", "ai  RẢNH?", None, "c").ok  # trùng nội dung
    assert not run.send_message(run.sessions["finance"], "logistics", "RESPONSE", "trả lời hộ", "msg-001", "c").ok
    assert run.send_message(hr, "logistics", "RESPONSE", "vol_06", "msg-001", "c").ok and run.peer_confirmed


async def test_expense_needs_finance_then_director_then_human(tmp_path, lab):
    lab.agents.human_approval = True
    run = Run("r", Database(tmp_path / "t.db"), lab, "fake", fake_factory(), pace_s=0)
    await run._bootstrap()
    s = run.sessions
    assert run.submit_proposal(s["marketing"], "CAMPAIGN", {"budget_vnd": 500_000}, "Thiếu đăng ký", "c").ok
    free = run.engine.available
    assert not run.review(s["director"], "prop-001", "approve", "được").ok
    assert run.review(s["finance"], "prop-001", "approve", "được").ok and run.review(s["director"], "prop-001", "approve", "được").ok
    assert run.proposals["prop-001"].status == "waiting_human" and run.engine.available == free
    run.human_decision("prop-001", True, "")
    assert run.engine.available == free - 500_000
    blocked = run.submit_proposal(s["marketing"], "CAMPAIGN", {"budget_vnd": 99_000_000}, "Tăng mạnh", "c")
    assert not blocked.ok and "BUDGET_EXCEEDED" in blocked.text and run.engine.available == free - 500_000


async def test_scenario_rules(tmp_path, lab):
    from campus.runtime.tools import ScenarioArgs

    run = Run("r", Database(tmp_path / "t.db"), lab, "fake", fake_factory(), pace_s=0)
    await run._bootstrap()
    chaos = run.sessions["chaos"]

    def ask(**over):
        base = dict(title="Mất điện phòng A", reason="Chung nguồn điện", evidence_ids=["workshop_a"], time="10:30", only_if_running="workshop_a",
                    effects=[dict(type="disable_equipment", target=x, duration_min=15) for x in ("projector_a", "router_a")])
        return run.propose_scenario(chaos, ScenarioArgs(**{**base, **over}), "c")
    assert not ask(effects=[dict(type="disable_equipment", target=x, duration_min=15) for x in ("projector_a", "projector_b")]).ok
    assert not ask(effects=[dict(type="disable_equipment", target=x, duration_min=15) for x in ("projector_a", "ghost")]).ok
    assert not ask(evidence_ids=["khong_co"]).ok
    assert ask().ok and not ask(time="10:45").ok
    assert not run.engine.down["projector_a"]


async def test_call_budget_is_respected(tmp_path, lab):
    lab.agents.max_calls = 24
    run = await play(tmp_path, lab)
    assert run.calls <= 24 and run.status == "FINISHED" and run.insight


async def test_pause_step_resume_stop(tmp_path, lab):
    run = Run("r", Database(tmp_path / "t.db"), lab, "fake", fake_factory(delay=0.002), pace_s=0.01)
    task = asyncio.create_task(run.execute())

    async def reach(status):
        async with asyncio.timeout(20):
            while run.status != status:
                await asyncio.sleep(0.005)
    async with asyncio.timeout(20):
        while run.phase != "EVENT_DAY":
            await asyncio.sleep(0.005)
    run.pause()
    await reach("PAUSED")
    now, version = run.engine.now, run.engine.world_version
    await asyncio.sleep(0.05)
    assert (run.engine.now, run.engine.world_version) == (now, version)
    run.step_once()
    await asyncio.sleep(0.1)
    assert run.engine.now > now
    run.resume()
    await reach("RUNNING")
    run.stop()
    await task
    assert run.status == "STOPPED" and types(run)[-1] == "RUN_STOPPED"


def test_journal_survives_reopening_and_rejects_gaps(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_run("r", "x")
    j = Journal(db, "r")
    for i in range(3):
        j.append("MESSAGE_SENT", {"content": f"t{i}"}, key=f"k{i}")
    assert j.append("MESSAGE_SENT", {"content": "lặp"}, key="k1")["seq"] == 2 and j.seq == 3
    db.close()
    db = Database(tmp_path / "t.db")
    again = Journal(db, "r")
    assert again.seq == 3 and again.append("X", {})["seq"] == 4 and again.append("X", {}, key="k0")["seq"] == 1
    db.run("DELETE FROM events WHERE seq=2")
    with pytest.raises(CorruptJournal):
        Journal(db, "r")


class Counter:
    def __init__(self):
        self.log = []

    def begin(self):
        return "inv"

    def end(self, invocation, ok, usage, model, error):
        self.log.append((ok, usage.input_tokens if usage else None))


def sse(*chunks):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


async def ask(handler, retries=1):
    meter = Counter()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = ChatClient(http, ModelConfig("m", "k", "https://x/v1"), meter, 5, retries)
        events = [e async for e in client.stream_message(ApiMessageRequest(model="m", messages=[ConversationMessage.from_user_text("hi")], max_tokens=10))]
    return events[-1].message, meter


async def test_client_joins_tool_call_pieces_and_drops_thinking():
    body = sse({"choices": [{"delta": {"content": [{"type": "thinking", "thinking": [{"type": "text", "text": "bí mật"}]}, {"type": "text", "text": "chào"}]}}]},
               {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a1", "function": {"name": "send", "arguments": '{"x":'}}]}}]},
               {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "1}"}}]}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 7, "completion_tokens": 2}})
    message, meter = await ask(lambda r: httpx.Response(200, text=body))
    assert message.text == "chào" and message.tool_uses[0].input == {"x": 1} and meter.log == [(True, 7)]


async def test_client_counts_retry_and_does_not_retry_bad_key(monkeypatch):
    monkeypatch.setattr("campus.runtime.client.asyncio.sleep", lambda s: _nothing())
    replies = [httpx.Response(503, text="bận"), httpx.Response(200, text=sse({"choices": [{"delta": {"content": "ok"}}]}))]
    message, meter = await ask(lambda r: replies.pop(0))
    assert message.text == "ok" and [ok for ok, _ in meter.log] == [False, True]
    hits = []
    with pytest.raises(ModelError, match="401"):
        await ask(lambda r: hits.append(1) or httpx.Response(401, text="sai khóa"))
    assert len(hits) == 1


async def _nothing():
    return None


def test_wire_format_pairs_tool_results():
    use = ToolUseBlock(id="a", name="n", input={"x": 1})
    rows = to_wire(ApiMessageRequest(model="m", system_prompt="s", messages=[
        ConversationMessage.from_user_text("u"), ConversationMessage(role="assistant", content=[TextBlock(text="t"), use]),
        ConversationMessage(role="user", content=[ToolResultBlock(tool_use_id="a", content="r")])]))
    assert [r["role"] for r in rows] == ["system", "user", "assistant", "tool"]


def test_staff_lookup_says_when_desks_are_full():
    t = load("campus_devfest_lab")
    t.activities[0].staff.append("vol_06")
    text = Run.available_staff(SimpleNamespace(engine=Engine(t)), "checkin").text
    assert "vol_01, vol_02, vol_06" in text and "3/3 quầy" in text and "Đã đủ" in text


def test_long_text_is_trimmed_not_rejected():
    assert len(FinishArgs(summary="a" * 900).summary) == 300
    assert len(InsightArgs(text="Một nhận định", evidence_ids=list("abcdefgh")).evidence_ids) == 6
    assert "maxLength" in str(FinishArgs.model_json_schema())
    with pytest.raises(ValueError):
        MessageArgs(recipient="hr", kind="REQUEST", content="")


def test_blocked_proposal_is_judged_again_when_the_world_changes(tmp_path):
    run = Run("run-test", Database(tmp_path / "t.db"), load("campus_devfest_lab"), "fake", fake_factory(), pace_s=0)
    hr = SimpleNamespace(role="hr", discussion=None, meta=lambda **k: {})
    ask = lambda: run.submit_proposal(hr, "SHIFT_STAFF", {"activity_id": "checkin", "staff_id": "vol_06"}, "Hàng dài", "call")  # noqa: E731
    run.engine.absent["vol_06"] = 1
    assert not ask().ok
    repeat = ask()
    assert not repeat.ok and repeat.text.startswith("Lặp lại đề xuất đã bị QC chặn")
    run.engine.absent["vol_06"] = 0
    assert ask().ok
