"""Chạy một kế hoạch bằng AI thật từ dòng lệnh: python tools/run_once.py <mẫu> [số lượt gọi tối đa]"""
import asyncio
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from campus.domain.template import EventTemplate  # noqa: E402
from campus.runtime.client import load_config  # noqa: E402
from campus.runtime.manager import RunManager  # noqa: E402
from campus.storage.db import Database  # noqa: E402


async def main() -> None:
    t = EventTemplate.model_validate(yaml.safe_load((ROOT / "templates" / f"{sys.argv[1]}.yaml").read_text(encoding="utf-8")))
    if len(sys.argv) > 2:
        t.agents.max_calls = int(sys.argv[2])
    config = load_config(ROOT)
    if config.problem:
        sys.exit(config.problem)
    manager = RunManager(Database(ROOT / "data" / "eventlab.db"), config, pace_s=0)
    run_id, _ = manager.create(t)
    print(run_id, flush=True)
    await manager.tasks[run_id]
    run = manager.live[run_id]
    print(run.status, run.agent_stats(), run.journal.events[-1]["payload"])
    await manager.close()


if __name__ == "__main__":
    asyncio.run(main())
