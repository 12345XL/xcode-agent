from xcode_agent.editing.audit import PatchAuditStore, PatchRecord
from xcode_agent.editing.diff_preview import build_unified_diff
from xcode_agent.editing.patch import Patch, PatchStore
from xcode_agent.editing.snapshot import FileSnapshot, SnapshotReadMode
from xcode_agent.editing.transaction import PatchOperationResult, PatchTransaction

__all__ = [
    "FileSnapshot",
    "Patch",
    "PatchAuditStore",
    "PatchOperationResult",
    "PatchRecord",
    "PatchStore",
    "PatchTransaction",
    "SnapshotReadMode",
    "build_unified_diff",
]
