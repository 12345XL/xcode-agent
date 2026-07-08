from xcode_agent.planning.errors import PlanningError
from xcode_agent.planning.executor import PlanExecutor
from xcode_agent.planning.models import (
    PlanError,
    PlanResult,
    PlanStatus,
    PlanStep,
    PlanStepKind,
    PlanStepStatus,
    TaskPlan,
)
from xcode_agent.planning.parser import PlanParser
from xcode_agent.planning.planner import FakePlanner, LLMPlanner, Planner, PlanRequest, PlanResponse

__all__ = [
    "FakePlanner",
    "DagExecutionResult",
    "DagPlanExecutor",
    "LLMPlanner",
    "PlanError",
    "PlanExecutor",
    "PlanParser",
    "PlanRequest",
    "PlanResponse",
    "PlanResult",
    "PlanStatus",
    "PlanStep",
    "PlanStepKind",
    "PlanStepStatus",
    "Planner",
    "PlanningError",
    "TaskPlan",
]


def __getattr__(name: str):
    if name in {"DagExecutionResult", "DagPlanExecutor"}:
        from xcode_agent.planning.dag_executor import DagExecutionResult, DagPlanExecutor

        return {
            "DagExecutionResult": DagExecutionResult,
            "DagPlanExecutor": DagPlanExecutor,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
