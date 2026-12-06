"""Append-only cost records (usage.jsonl): one line per model call or timed step.

    log = UsageLog(storage.usage_log_path("261206_1700-full--capture-261206_1430-FloorPlan1"))
    with log.timed(stage="s04_describe", scene="FloorPlan1", task="describe",
                   condition=dict(view="v1"), model=dict(name="qwen-vl")) as record:
        response = model.chat(...)
        record.update(input_tokens=..., output_tokens=..., images=1)
"""

from contextlib import contextmanager
import json
from pathlib import Path
import time

from scene_graph.core.manifest import now
from scene_graph.core.schemas import validate

USAGE_SCHEMA = "usage/v1"


class UsageLog:
    def __init__(self, path):
        self.path = Path(path)

    def append(self, record):
        record = dict(record)
        record.setdefault("schema", USAGE_SCHEMA)
        validate("usage", record)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
        return record

    @contextmanager
    def timed(self, *, stage, scene, task, condition=None, method=None, model=None, attempt=1):
        """Measure wall-clock time; the record is written even when the block fails."""
        record = dict(stage=stage, scene=scene, task=task, method=method, model=model,
                      condition=condition or {}, attempt=attempt, started_at=now(),
                      input_tokens=None, output_tokens=None, thinking_tokens=None, images=0, cost_usd=None,
                      shared_with=[], status="ok", note=None)
        start = time.perf_counter()
        try:
            yield record
        except BaseException as exc:
            record.update(status="failed", note=record.get("note") or f"{type(exc).__name__}: {exc}")
            raise
        finally:
            record.update(finished_at=now(), wall_seconds=time.perf_counter() - start)
            self.append(record)

    def read(self):
        if not self.path.is_file():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]
