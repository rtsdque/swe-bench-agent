"""JSONL trajectory writer/reader.

One line per event: `{ts, type, ...fields}`. Every raw request/response field the
loop hands us is written verbatim (not summarized) so a trajectory can be replayed
and audited after the fact — this is the source of truth for analysis/taxonomy.py
and for the HTML viewer.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class TrajectoryWriter:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a", encoding="utf-8")

    def log(self, event_type: str, **fields) -> None:
        event = {"ts": datetime.now(timezone.utc).isoformat(), "type": event_type, **fields}
        self._fh.write(json.dumps(event, default=str) + "\n")
        self._fh.flush()

    def close(self) -> None:
        self._fh.close()

    def __enter__(self) -> "TrajectoryWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_trajectory(path: str | Path) -> list[dict]:
    events = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events
