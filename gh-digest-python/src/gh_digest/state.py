"""Remembers what earlier runs already handled, in one JSON file."""

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


@dataclass
class Seen:
    """How a thread looked the last time it was handled."""

    updated_at: datetime
    assigned: bool


@dataclass
class State:
    last_run: datetime | None = None
    seen: dict[str, Seen] = field(default_factory=dict)  # by notification id

    @classmethod
    def load(cls, path: Path) -> "State":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        last_run = raw["last_run"]
        return cls(
            datetime.fromisoformat(last_run) if last_run else None,
            {k: Seen(datetime.fromisoformat(v["updated_at"]), v["assigned"]) for k, v in raw["seen"].items()},
        )

    def save(self, path: Path) -> None:
        # No last run yet means the first one is still sending its emails.
        cutoff = self.last_run - timedelta(days=60) if self.last_run else None
        raw = {
            "last_run": self.last_run.isoformat() if self.last_run else None,
            "seen": {
                k: {"updated_at": s.updated_at.isoformat(), "assigned": s.assigned}
                for k, s in self.seen.items()
                if not cutoff or s.updated_at > cutoff
            },
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        os.replace(tmp, path)
