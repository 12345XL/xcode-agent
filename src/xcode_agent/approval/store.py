from __future__ import annotations

import json
from pathlib import Path

from xcode_agent.approval.models import ApprovalDecision, ApprovalRequest


class ApprovalStore:
    def __init__(self, state_dir: str | Path) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.requests_path = self.state_dir / "approval_requests.json"
        self.decisions_path = self.state_dir / "approval_decisions.json"

    def save_request(self, request: ApprovalRequest) -> ApprovalRequest:
        items = self._read(self.requests_path)
        items = [item for item in items if item.get("approval_id") != request.approval_id]
        items.append(request.to_dict())
        self._write(self.requests_path, items)
        return request

    def save_decision(self, decision: ApprovalDecision) -> ApprovalDecision:
        items = self._read(self.decisions_path)
        items = [item for item in items if item.get("approval_id") != decision.approval_id]
        items.append(decision.to_dict())
        self._write(self.decisions_path, items)
        return decision

    def list_requests(self) -> list[ApprovalRequest]:
        return [ApprovalRequest.from_dict(item) for item in self._read(self.requests_path)]

    def list_decisions(self) -> list[ApprovalDecision]:
        return [ApprovalDecision.from_dict(item) for item in self._read(self.decisions_path)]

    def get_request(self, approval_id: str) -> ApprovalRequest | None:
        for request in self.list_requests():
            if request.approval_id == approval_id:
                return request
        return None

    def get_decision(self, approval_id: str) -> ApprovalDecision | None:
        for decision in self.list_decisions():
            if decision.approval_id == approval_id:
                return decision
        return None

    def _read(self, path: Path) -> list[dict]:
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    def _write(self, path: Path, items: list[dict]) -> None:
        path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
