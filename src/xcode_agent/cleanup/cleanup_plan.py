from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CleanupItem:
    path: str
    category: str
    size: int
    reason: str
    protected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def item_for(path: Path, *, category: str, reason: str, protected: bool = False) -> CleanupItem:
    return CleanupItem(
        path=str(path),
        category=category,
        size=path.stat().st_size if path.exists() else 0,
        reason=reason,
        protected=protected,
    )
