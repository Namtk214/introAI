import os
import sys
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("CAMPUS_INSIGHT_RUNS", "4")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from campus.domain.template import EventTemplate  # noqa: E402

CORE = [("director", "leadership"), ("finance", "finance"), ("hr", "staffing"), ("logistics", "operations")]


def queue_12(spare_busy: bool = False) -> dict:
    """Bộ dữ liệu mục 11.1: 12 khách cùng đến lúc 08:00, 60 giây mỗi lượt, không ai bỏ hàng."""
    acts = [dict(id="checkin", name="Check-in", kind="queue", start="08:00", end="10:00", venue="lobby", appeal=1, staff=["s1"],
                 is_gate=True, max_desks=2, service_seconds=60, service_jitter=0, setup_seconds=300, alert_threshold=10)]
    if spare_busy:
        acts.append(dict(id="workshop", name="Workshop", kind="session", start="08:00", end="09:30", venue="room", staff=["s2"], staff_needed=1))
    return dict(
        id="queue_12", name="Queue 12", open="08:00", close="10:00",
        audience=dict(potential=12, target=12, expected_registrations=8000, show_rate=1, arrival_peak="08:00", arrival_spread_min=0, patience_min=600),
        budget=dict(cap_vnd=1000000), venues=[dict(id="lobby", name="Lobby", capacity=50), dict(id="room", name="Room", capacity=50)],
        staff=[dict(id="s1", name="S1"), dict(id="s2", name="S2")], activities=acts,
        departments=[dict(id=i, name=i.title(), capabilities=[c]) for i, c in CORE], chaos=dict(mode="off"),
    )


@pytest.fixture
def q12():
    return lambda **k: EventTemplate.model_validate(queue_12(**k))


def load(name: str) -> EventTemplate:
    return EventTemplate.model_validate(yaml.safe_load((ROOT / "templates" / f"{name}.yaml").read_text()))


@pytest.fixture(params=sorted(p.stem for p in (ROOT / "templates").glob("*.yaml")))
def any_template(request):
    return load(request.param)


@pytest.fixture
def lab():
    return load("campus_devfest_lab")
