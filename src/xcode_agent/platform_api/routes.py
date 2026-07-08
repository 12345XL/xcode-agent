from __future__ import annotations

from pathlib import Path
from typing import Any

from xcode_agent.agent import AgentRuntime, CheckpointStore
from xcode_agent.approval import ApprovalDecision, ApprovalPolicy, ApprovalStore
from xcode_agent.commands import build_command_registry, default_command_registry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events.event import Event
from xcode_agent.events.event_bus import EventBus
from xcode_agent.llm.client import LLMClient
from xcode_agent.llm.runtime import resolve_llm
from xcode_agent.planning import LLMPlanner, Planner, PlanRequest
from xcode_agent.platform.config import PlatformConfig
from xcode_agent.platform_api.errors import PlatformAPIError
from xcode_agent.platform_api.schemas import (
    APIResponse,
    PatchApprovalRequest,
    RunCreateRequest,
)
from xcode_agent.skills import default_skill_registry
from xcode_agent.workspace.manager import WorkspaceManager


class _MemoryEventSink:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def handle(self, event: Event) -> None:
        self.events.append(event)


class PlatformRoutes:
    def __init__(
        self,
        workspace_root: str | Path,
        *,
        config: PlatformConfig | None = None,
        llm_client: LLMClient | None = None,
        planner: Planner | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root)
        self.config = config or PlatformConfig.default()
        self.llm_client = llm_client
        self.planner = planner
        self.workspace_manager = WorkspaceManager.for_root(self.workspace_root)
        self.runs: dict[str, dict] = {}
        self.run_events: dict[str, list[dict[str, Any]]] = {}
        self.plans: dict[str, dict] = {}
        self.approval_policy = ApprovalPolicy()
        self.approval_store = ApprovalStore(self.workspace_root / ".xcode" / "approval")

    def create_run(self, payload: dict) -> APIResponse:
        request = RunCreateRequest.from_mapping(payload)
        event_sink = _MemoryEventSink()
        event_bus = EventBus([event_sink])
        if self.llm_client is None:
            resolved = resolve_llm(
                self.workspace_root,
                profile_name=request.model_profile or self.config.model_profile,
            )
            llm_client = resolved.client
            model = resolved.profile.model
            model_profile = resolved.profile.name
        else:
            llm_client = self.llm_client
            model = None
            model_profile = request.model_profile or self.config.model_profile
        runtime = AgentRuntime(
            llm_client=llm_client,
            session_runtime=SessionRuntime(
                build_command_registry(self.workspace_root),
                event_bus=event_bus,
            ),
            model=model,
            model_profile=model_profile,
        )
        if request.plan:
            kwargs = {
                "workspace": request.workspace,
                "cwd": request.workspace,
            }
            if self.planner is not None:
                kwargs["planner"] = self.planner
            result = runtime.run_planned(request.task, **kwargs)
        else:
            result = runtime.run(request.task, workspace=request.workspace, cwd=request.workspace)
        self.runs[result.run_id] = result.to_dict()
        self.run_events[result.run_id] = self._normalized_events(event_sink.events)
        return APIResponse(ok=result.status == "ok", content=result.to_dict())

    def get_run(self, run_id: str) -> APIResponse:
        run = self.runs.get(run_id)
        return APIResponse(
            ok=run is not None,
            content=run,
            metadata={} if run else {"error_code": "run.not_found"},
        )

    def get_run_events(self, run_id: str) -> APIResponse:
        if run_id not in self.runs:
            return APIResponse(
                ok=False,
                metadata={"error_code": "platform_api.run_not_found", "run_id": run_id},
            )
        return APIResponse(
            ok=True,
            content={"run_id": run_id, "events": self.run_events.get(run_id, [])},
        )

    def get_run_checkpoints(self, run_id: str) -> APIResponse:
        checkpoint = CheckpointStore(self.workspace_root).load_latest(run_id)
        return APIResponse(
            ok=checkpoint is not None,
            content=checkpoint.to_dict() if checkpoint else None,
            metadata={} if checkpoint else {"error_code": "checkpoint.not_found"},
        )

    def create_plan(self, payload: dict) -> APIResponse:
        from xcode_agent.agent import AgentTask

        task = AgentTask.create(str(payload["task"]), workspace=payload.get("workspace", "."))
        skills = default_skill_registry().match(task.text)
        available = [command.name for command in build_command_registry(self.workspace_root).list()]
        planner = self.planner
        if planner is None:
            profile_name = payload.get("model_profile") or self.config.model_profile
            if self.llm_client is None:
                resolved = resolve_llm(self.workspace_root, profile_name=profile_name)
                llm_client = resolved.client
                model = resolved.profile.model
            else:
                llm_client = self.llm_client
                model = None
            planner = LLMPlanner(llm_client, model=model)
        response = planner.create_plan(
            PlanRequest.create(task=task, available_commands=available, selected_skills=skills)
        )
        plan_dict = response.plan.to_dict() if response.plan else None
        if plan_dict is not None:
            self.plans[response.plan.plan_id] = plan_dict
        return APIResponse(ok=response.status == "ok", content=plan_dict)

    def get_plan(self, plan_id: str) -> APIResponse:
        plan = self.plans.get(plan_id)
        return APIResponse(
            ok=plan is not None,
            content=plan,
            metadata={} if plan else {"error_code": "plan.not_found"},
        )

    def list_skills(self) -> APIResponse:
        return APIResponse(
            ok=True,
            content=[skill.to_dict() for skill in default_skill_registry().list()],
        )

    def get_skill(self, skill_id_or_name: str) -> APIResponse:
        for skill in default_skill_registry().list():
            if skill.skill_id == skill_id_or_name or skill.name == skill_id_or_name:
                return APIResponse(ok=True, content=skill.to_dict())
        return APIResponse(ok=False, metadata={"error_code": "skill.not_found"})

    def list_workspaces(self) -> APIResponse:
        return APIResponse(
            ok=True,
            content=[record.to_dict() for record in self.workspace_manager.list()],
        )

    def register_workspace(self, payload: dict) -> APIResponse:
        record = self.workspace_manager.register(payload.get("root", self.workspace_root))
        return APIResponse(ok=True, content=record.to_dict())

    def approve_patch(self, patch_id: str, payload: dict[str, Any] | None = None) -> APIResponse:
        request = PatchApprovalRequest.from_mapping(payload or {})
        workspace = self._workspace_for_request(request)
        event_sink = _MemoryEventSink()
        runtime = SessionRuntime(
            default_command_registry(),
            event_bus=EventBus([event_sink]),
        )
        preview = runtime.run(
            "patch.preview",
            {"patch_id": patch_id},
            workspace=workspace,
            cwd=workspace,
        )
        if not preview.ok:
            return APIResponse(ok=False, content=preview.content, metadata=preview.metadata)

        policy_result = self.approval_policy.evaluate(
            operation="patch.apply",
            command_name="patch.apply",
            risk_level="high",
            patch_id=patch_id,
        )
        if policy_result.status == "denied":
            return APIResponse(
                ok=False,
                metadata={"error_code": policy_result.error_code or "approval.denied"},
            )
        approval_request = policy_result.approval_request
        if approval_request is None:
            approval_request = self.approval_policy.evaluate(
                operation="patch.apply",
                command_name="patch.apply",
                risk_level="high",
                patch_id=patch_id,
            ).approval_request
        if approval_request is None:
            raise PlatformAPIError(
                "Patch approval request could not be created.",
                error_code="platform_api.approval_request_missing",
            )
        approval_request = self.approval_store.save_request(approval_request)
        decision = self.approval_store.save_decision(
            ApprovalDecision.create(
                approval_request.approval_id,
                "approved",
                reason=request.reason or "Approved through Platform API.",
                metadata={"patch_id": patch_id, "workspace": str(workspace)},
            )
        )
        tool_result = None
        if request.apply:
            tool_result = runtime.run(
                "patch.apply",
                {"patch_id": patch_id},
                workspace=workspace,
                cwd=workspace,
                metadata={
                    "approval_id": approval_request.approval_id,
                    "approval_decision": decision.decision,
                    "approved_by": "platform_api",
                },
            )
            if not tool_result.ok:
                return APIResponse(
                    ok=False,
                    content={
                        "patch_id": patch_id,
                        "approval_id": approval_request.approval_id,
                        "decision": decision.decision,
                        "applied": False,
                        "tool_result": tool_result.content,
                    },
                    metadata=tool_result.metadata,
                )
        return APIResponse(
            ok=True,
            content={
                "patch_id": patch_id,
                "approval_id": approval_request.approval_id,
                "decision": decision.decision,
                "applied": bool(tool_result and tool_result.ok),
                "tool_result": (
                    {
                        "ok": tool_result.ok,
                        "command_name": tool_result.name,
                        "content": tool_result.content,
                        "metadata": tool_result.metadata,
                    }
                    if tool_result is not None
                    else None
                ),
                "events": self._normalized_events(event_sink.events),
            },
        )

    def rollback_patch(self, patch_id: str) -> APIResponse:
        runtime = SessionRuntime(default_command_registry())
        result = runtime.run(
            "patch.rollback",
            {"patch_id": patch_id},
            workspace=self.workspace_root,
            cwd=self.workspace_root,
        )
        return APIResponse(ok=result.ok, content=result.content, metadata=result.metadata)

    def _workspace_for_request(self, request: PatchApprovalRequest) -> Path:
        if request.workspace_id:
            record = self.workspace_manager.registry.get(request.workspace_id)
            if record is None:
                raise PlatformAPIError(
                    f"Workspace not found: {request.workspace_id}",
                    error_code="workspace.not_found",
                )
            return record.root
        if request.workspace:
            return Path(request.workspace).resolve()
        return self.workspace_root.resolve()

    def _normalized_events(self, events: list[Event]) -> list[dict[str, Any]]:
        return [
            {
                "event_type": event.type,
                "timestamp": event.timestamp.isoformat(),
                "metadata": {"event_id": event.event_id, "source": event.source},
                "payload": event.payload,
                "turn_id": event.turn_id,
            }
            for event in events
        ]
