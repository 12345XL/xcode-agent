from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path


def backup_state_file(path: str | Path) -> Path:
    source = Path(path)
    timestamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    backup = source.with_name(f"{source.name}.{timestamp}.bak")
    shutil.copy2(source, backup)
    return backup
