from __future__ import annotations


class AgentError(Exception):
    error_code = "agent.failed"


class AgentActionParseError(AgentError):
    error_code = "agent.action_parse_failed"


class AgentMaxStepsExceeded(AgentError):
    error_code = "agent.max_steps_exceeded"
