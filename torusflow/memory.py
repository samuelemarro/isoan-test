"""Long-term memory utilities for Runner and Optimizer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from torusflow.models import utcnow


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
    """In-memory long-term memory keyed by path identifier."""

    _STORES: Dict[str, List[Dict[str, object]]] = {}

    def __init__(self, path: str = "long_term_memory") -> None:
        self._key = path or "long_term_memory"
        self._records = self._STORES.setdefault(self._key, [])

    def append(self, content: str, *, tags: Optional[Iterable[str]] = None) -> MemoryEntry:
        entry = MemoryEntry(timestamp=utcnow(), content=content, tags=list(tags or []))
        self._records.append(entry.to_dict())
        return entry

    def list_entries(self, *, limit: Optional[int] = None) -> List[MemoryEntry]:
        entries = [MemoryEntry.from_dict(item) for item in self._records]
        if limit is not None:
            return entries[-limit:]
        return entries

    def clear(self) -> None:
        self._records.clear()
