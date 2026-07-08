from __future__ import annotations

from pathlib import Path

from xcode_agent.agent import CheckpointStore
from xcode_agent.observability.errors import ObservabilityError


class CheckpointInspector:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def inspect_latest(self, run_id: str) -> dict:
        checkpoint = CheckpointStore(self.root).load_latest(run_id)
        if checkpoint is None:
            raise ObservabilityError(
                "Checkpoint not found.",
                error_code="checkpoint.not_found",
            )
        return checkpoint.to_dict()

