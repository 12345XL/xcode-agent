from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from xcode_agent.core.ids import new_id
from xcode_agent.locks.errors import LockError
from xcode_agent.storage.jsonl_store import JsonlStore
from xcode_agent.workspace.workspace import Workspace


@dataclass(frozen=True)
class LockRecord:
    lock_id: str
    lock_type: str
    workspace_root: str
    owner_pid: int | None
    owner_run_id: str | None
    created_at: str
    expires_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _redact_value(asdict(self))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LockRecord:
        return cls(
            lock_id=str(data["lock_id"]),
            lock_type=str(data["lock_type"]),
            workspace_root=str(data["workspace_root"]),
            owner_pid=data.get("owner_pid"),
            owner_run_id=data.get("owner_run_id"),
            created_at=str(data["created_at"]),
            expires_at=data.get("expires_at"),
            metadata=dict(data.get("metadata", {})),
        )


class LockStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.workspace = Workspace.load(self.root)
        self.locks_dir = self.workspace.layout.state_dir / "locks"
        self.audit_path = self.workspace.layout.audit_dir / "lock_records.jsonl"

    def acquire(
        self,
        lock_type: str,
        *,
        owner_run_id: str | None = None,
        ttl_seconds: int | None = 3600,
        metadata: dict[str, Any] | None = None,
    ) -> LockRecord:
        self.locks_dir.mkdir(parents=True, exist_ok=True)
        path = self.path_for_type(lock_type)
        existing = self.read(lock_type)
        if existing is not None and not self.is_stale(existing):
            raise LockError(
                f"Lock already held: {lock_type}",
                error_code="lock.already_held",
            )
        if existing is not None and self.is_stale(existing):
            self.release(existing.lock_id, reason="replace stale lock")
        now = datetime.now(UTC)
        record = LockRecord(
            lock_id=new_id("lock"),
            lock_type=lock_type,
            workspace_root=str(self.root),
            owner_pid=os.getpid(),
            owner_run_id=owner_run_id,
            created_at=now.isoformat(),
            expires_at=(now + timedelta(seconds=ttl_seconds)).isoformat()
            if ttl_seconds is not None
            else None,
            metadata=metadata or {},
        )
        try:
            with path.open("x", encoding="utf-8") as f:
                json.dump(record.to_dict(), f, ensure_ascii=False, indent=2)
        except FileExistsError as exc:
            raise LockError(
                f"Lock already held: {lock_type}",
                error_code="lock.already_held",
            ) from exc
        self._audit("lock.acquired", record)
        return record

    @contextmanager
    def hold(self, lock_type: str, **kwargs: Any):
        record = self.acquire(lock_type, **kwargs)
        try:
            yield record
        finally:
            self.release(record.lock_id, reason="context exit")

    def list(self) -> list[dict[str, Any]]:
        if not self.locks_dir.exists():
            return []
        records = []
        for path in sorted(self.locks_dir.glob("*.json")):
            try:
                record = LockRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
            item = record.to_dict()
            item["stale"] = self.is_stale(record)
            records.append(item)
        return records

    def read(self, lock_type: str) -> LockRecord | None:
        path = self.path_for_type(lock_type)
        if not path.exists():
            return None
        try:
            return LockRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None

    def release(self, lock_id: str, *, reason: str = "released") -> bool:
        for path in self.locks_dir.glob("*.json"):
            try:
                record = LockRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
            if record.lock_id != lock_id:
                continue
            path.unlink(missing_ok=True)
            self._audit("lock.released", record, {"reason": reason})
            return True
        return False

    def release_stale(self) -> list[dict[str, Any]]:
        released = []
        for item in list(self.list()):
            record = LockRecord.from_dict(item)
            if not self.is_stale(record):
                continue
            if self.release(record.lock_id, reason="stale"):
                released.append(record.to_dict())
        return released

    def release_for_owner(self, owner_run_id: str, *, lock_type: str | None = None) -> int:
        released = 0
        for item in list(self.list()):
            record = LockRecord.from_dict(item)
            if record.owner_run_id != owner_run_id:
                continue
            if lock_type is not None and record.lock_type != lock_type:
                continue
            if self.release(record.lock_id, reason="owner finished"):
                released += 1
        return released

    def is_stale(self, record: LockRecord) -> bool:
        if record.owner_pid is not None and _pid_alive(record.owner_pid):
            return False
        if record.expires_at is None:
            return record.owner_pid is not None and not _pid_alive(record.owner_pid)
        try:
            return datetime.fromisoformat(record.expires_at) < datetime.now(UTC)
        except ValueError:
            return True

    def path_for_type(self, lock_type: str) -> Path:
        safe = lock_type.replace(".", "_")
        return self.locks_dir / f"{safe}.json"

    def _audit(
        self,
        event_type: str,
        record: LockRecord,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        JsonlStore(self.audit_path).append(
            {
                "event_type": event_type,
                "lock": record.to_dict(),
                "timestamp": datetime.now(UTC).isoformat(),
                "metadata": _redact_value(metadata or {}),
            }
        )


def _pid_alive(pid: int) -> bool:
    return pid == os.getpid()


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if _sensitive_key(str(key)) else _redact_value(child)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str) and value.lower().startswith("bearer "):
        return "[REDACTED]"
    return value


def _sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return any(
        part in lowered
        for part in ("api_key", "authorization", "password", "secret", "token")
    )
