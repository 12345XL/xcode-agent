from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:16]}"


@dataclass(frozen=True)
class RuntimeIds:
    session_id: str
    trace_id: str
    agent_id: str = "orchestrator"

    @classmethod
    def fresh(cls, agent_id: str = "orchestrator") -> RuntimeIds:
        return cls(
            session_id=new_id("ses"),
            trace_id=new_id("trc"),
            agent_id=agent_id,
        )
