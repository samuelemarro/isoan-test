"""Long-term memory utilities for Runner and Optimizer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from torusflow.models import utcnow
from torusflow.storage import JSONFileStore


@dataclass(slots=True)
class MemoryEntry:
    timestamp: str
    content: str
    tags: List[str]

    def to_dict(self) -> Dict[str, object]:
        return {
            "timestamp": self.timestamp,
            "content": self.content,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, object]) -> "MemoryEntry":
        return cls(
            timestamp=str(payload.get("timestamp", utcnow())),
            content=str(payload.get("content", "")),
            tags=list(payload.get("tags") or []),
        )


class LongTermMemory:
    """JSON-backed memory store with append-only semantics."""

    def __init__(self, path: str = "long_term_memory.json") -> None:
        from pathlib import Path

        self._store = JSONFileStore(Path(path).expanduser())

    def append(self, content: str, *, tags: Optional[Iterable[str]] = None) -> MemoryEntry:
        entry = MemoryEntry(timestamp=utcnow(), content=content, tags=list(tags or []))
        payload = self._store.read(default={})
        records = payload.get("entries") or []
        records.append(entry.to_dict())
        payload["entries"] = records
        self._store.write(payload)
        return entry

    def list_entries(self, *, limit: Optional[int] = None) -> List[MemoryEntry]:
        payload = self._store.read(default={})
        records = payload.get("entries") or []
        entries = [MemoryEntry.from_dict(item) for item in records]
        if limit is not None:
            return entries[-limit:]
        return entries

    def clear(self) -> None:
        self._store.write({"entries": []})
