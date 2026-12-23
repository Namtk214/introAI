"""Ghép kế hoạch cho từng case và kiểm tra trước khi chạy. Không gọi AI."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

from campus.domain.template import EventTemplate  # noqa: E402
from campus.simulation.engine import Engine  # noqa: E402


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """Ghép theo khóa; danh sách có id ghép theo id; '+khóa' là nối thêm chữ. Id lạ là lỗi."""
    out = dict(base)
    for key, value in over.items():
        if key.startswith("+"):
            out[key[1:]] = out[key[1:]] + value
        elif isinstance(value, dict) and isinstance(out.get(key), list):
            unknown = set(value) - {x["id"] for x in out[key]}
            if unknown:
                raise ValueError(f"{key}: không có {sorted(unknown)}")
            out[key] = [merge(x, value.get(x["id"], {})) for x in out[key]]
        elif isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def resolve(suite: dict[str, Any], case: dict[str, Any], seed: int) -> EventTemplate:
    plan = merge(load(ROOT / suite["base_config"]), suite["base_override"])
    if case.get("override_file"):
        plan = merge(plan, load(HERE / case["override_file"]))
    plan["incidents"] = load(HERE / case["incident_file"]) if case.get("incident_file") else []
    plan["chaos"] = {**plan.get("chaos", {}), "mode": case["chaos_mode"]}
    plan["agents"] = {**plan.get("agents", {}), "max_calls": suite["model_calls_per_run"]}
    plan["seed"] = seed
    return EventTemplate.model_validate(plan)


def digest(t: EventTemplate) -> str:
    return hashlib.sha256(t.model_dump_json().encode()).hexdigest()[:16]


def preflight(t: EventTemplate, expected: int) -> None:
    """Chạy thế giới không có AI để chắc chắn sự cố đã khai báo thật sự xảy ra."""
    e = Engine(t, ticks=False)
    e.run_to_end()
    fired = [i for i in e.incidents.values() if i.origin == "scripted"]
    if len(fired) != expected:
        raise ValueError(f"Khai báo {expected} sự cố nhưng chỉ {len(fired)} sự cố xảy ra")
