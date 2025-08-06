"""Persistent storage utilities for TorusFlow."""

from __future__ import annotations

import json
import os
import random
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, Iterable, Iterator, List, Optional

from torusflow.models import ConversationRecord, FeedbackRecord, SharedAgentState

_DEFAULT_DATA_DIR = Path(os.environ.get("TORUSFLOW_DATA_DIR", "./.torusflow")).expanduser()
_STATE_FILENAME = "shared_state.json"
_CONVERSATION_DIRNAME = "conversations"


class FileLock:
    """Simple cross-platform advisory file lock."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        lock_path = self._path
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR)
        try:
            if os.name == "posix":
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
            else:  # pragma: no cover - Windows environments
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        except Exception:
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            if os.name == "posix":
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
            else:  # pragma: no cover - Windows environments
                import msvcrt

                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


@contextmanager
def locked_file(path: Path) -> Iterator[None]:
    lock = FileLock(path.with_suffix(".lock"))
    lock.acquire()
    try:
        yield
    finally:
        lock.release()


class JSONFileStore:
    """Provides atomic read/write operations for a JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock_path = self._path.with_suffix(self._path.suffix + ".lock")

    def read(self, *, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with FileLock(self._lock_path):
            if not self._path.exists():
                return dict(default or {})
            with self._path.open("r", encoding="utf-8") as stream:
                return json.load(stream)

    def write(self, payload: Dict[str, Any]) -> None:
        with FileLock(self._lock_path):
            with NamedTemporaryFile("w", delete=False, dir=str(self._path.parent), encoding="utf-8") as tmp:
                json.dump(payload, tmp, indent=2, sort_keys=True)
                tmp.flush()
                os.fsync(tmp.fileno())
                temp_name = tmp.name
            os.replace(temp_name, self._path)


class SharedStateRepository:
    """Persistence layer for the shared agent state."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self._base_dir = (base_dir or _DEFAULT_DATA_DIR).expanduser()
        self._store = JSONFileStore(self._base_dir / _STATE_FILENAME)

    @property
    def path(self) -> Path:
        return self._store._path

    def load(self) -> SharedAgentState:
        raw = self._store.read(default={})
        return SharedAgentState.from_dict(raw)

    def save(self, state: SharedAgentState) -> None:
        self._store.write(state.to_dict())

    def has_state(self) -> bool:
        path = self._store._path
        if not path.exists():
            return False
        try:
            data = self._store.read(default={})
        except (OSError, json.JSONDecodeError):
            return False
        return bool(data and any(data.values()))


class ConversationRepository:
    """Manages conversation trace persistence."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self._base_dir = (base_dir or _DEFAULT_DATA_DIR).expanduser()
        self._dir = self._base_dir / _CONVERSATION_DIRNAME
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, conversation_id: str) -> Path:
        return self._dir / f"{conversation_id}.json"

    def save(self, record: ConversationRecord) -> None:
        path = self._path_for(record.conversation_id)
        store = JSONFileStore(path)
        store.write(record.to_dict())

    def load(self, conversation_id: str) -> Optional[ConversationRecord]:
        path = self._path_for(conversation_id)
        if not path.exists():
            return None
        store = JSONFileStore(path)
        raw = store.read(default={})
        if not raw:
            return None
        return ConversationRecord.from_dict(raw)

    def upsert(self, conversation_id: str, mutate) -> ConversationRecord:
        record = self.load(conversation_id)
        if record is None:
            record = ConversationRecord(conversation_id=conversation_id, request={})
        mutate(record)
        self.save(record)
        return record

    def list_conversations(self) -> Iterable[str]:
        if not self._dir.exists():
            return []
        return [path.stem for path in self._dir.glob("*.json")]

    def append_feedback(self, conversation_id: str, feedback: FeedbackRecord) -> ConversationRecord:
        def mutate(record: ConversationRecord) -> None:
            record.add_feedback(feedback)

        return self.upsert(conversation_id, mutate)

    def find_conversations(self, query: str, *, limit: int = 5) -> List[Dict[str, Any]]:
        query_lower = query.lower()
        results: List[Dict[str, Any]] = []
        for conversation_id in sorted(self.list_conversations(), reverse=True):
            record = self.load(conversation_id)
            if not record:
                continue
            payload = record.to_dict()
            if query_lower in json.dumps(payload).lower():
                results.append(
                    {
                        "conversation_id": conversation_id,
                        "created_at": payload.get("created_at"),
                        "updated_at": payload.get("updated_at"),
                        "request": payload.get("request"),
                    }
                )
            if len(results) >= limit:
                break
        return results

    def sample_conversations(self, count: int = 3) -> List[Dict[str, Any]]:
        conversations = list(self.list_conversations())
        if not conversations:
            return []
        chosen = random.sample(conversations, k=min(count, len(conversations)))
        samples: List[Dict[str, Any]] = []
        for conversation_id in chosen:
            record = self.load(conversation_id)
            if not record:
                continue
            samples.append(record.to_dict())
        return samples

    def annotate_conversation(self, conversation_id: str, annotation: Dict[str, Any]) -> ConversationRecord:
        def mutate(record: ConversationRecord) -> None:
            record.add_annotation(annotation)

        return self.upsert(conversation_id, mutate)
