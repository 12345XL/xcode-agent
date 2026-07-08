from __future__ import annotations

from enum import StrEnum


class AgentStatus(StrEnum):
    IDLE = "idle"
    INITIALIZING = "initializing"
    ASSEMBLING_CONTEXT = "assembling_context"
    THINKING = "thinking"
    PARSING_ACTION = "parsing_action"
    REQUESTING_TOOL = "requesting_tool"
    EXECUTING_TOOL = "executing_tool"
    OBSERVING_RESULT = "observing_result"
    CHECKPOINTING = "checkpointing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    MAX_STEPS_EXCEEDED = "max_steps_exceeded"


TERMINAL_STATUSES = {
    AgentStatus.COMPLETED,
    AgentStatus.FAILED,
    AgentStatus.CANCELLED,
    AgentStatus.MAX_STEPS_EXCEEDED,
}


ALLOWED_TRANSITIONS: dict[AgentStatus, set[AgentStatus]] = {
    AgentStatus.IDLE: {AgentStatus.INITIALIZING, AgentStatus.CANCELLED},
    AgentStatus.INITIALIZING: {AgentStatus.ASSEMBLING_CONTEXT, AgentStatus.FAILED},
    AgentStatus.ASSEMBLING_CONTEXT: {AgentStatus.THINKING, AgentStatus.FAILED},
    AgentStatus.THINKING: {AgentStatus.PARSING_ACTION, AgentStatus.FAILED},
    AgentStatus.PARSING_ACTION: {
        AgentStatus.REQUESTING_TOOL,
        AgentStatus.COMPLETED,
        AgentStatus.FAILED,
    },
    AgentStatus.REQUESTING_TOOL: {AgentStatus.EXECUTING_TOOL, AgentStatus.FAILED},
    AgentStatus.EXECUTING_TOOL: {AgentStatus.OBSERVING_RESULT, AgentStatus.FAILED},
    AgentStatus.OBSERVING_RESULT: {AgentStatus.CHECKPOINTING, AgentStatus.FAILED},
    AgentStatus.CHECKPOINTING: {
        AgentStatus.THINKING,
        AgentStatus.COMPLETED,
        AgentStatus.FAILED,
        AgentStatus.CANCELLED,
        AgentStatus.MAX_STEPS_EXCEEDED,
    },
    AgentStatus.COMPLETED: set(),
    AgentStatus.FAILED: set(),
    AgentStatus.CANCELLED: set(),
    AgentStatus.MAX_STEPS_EXCEEDED: set(),
}


def is_terminal_status(status: AgentStatus) -> bool:
    return status in TERMINAL_STATUSES


def can_transition(from_status: AgentStatus, to_status: AgentStatus) -> bool:
    return to_status in ALLOWED_TRANSITIONS[from_status]
