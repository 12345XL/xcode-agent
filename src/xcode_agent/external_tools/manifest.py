from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from xcode_agent.external_tools.errors import ExternalToolError


@dataclass(frozen=True)
class ExternalToolManifest:
    name: str
    command_name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    permissions: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        name: str,
        command_name: str,
        description: str,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        permissions: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ExternalToolManifest:
        if not command_name.startswith("external."):
            raise ExternalToolError(
                "External tool command names must start with external.",
                error_code="external_tool.invalid_manifest",
            )
        return cls(
            name=name,
            command_name=command_name,
            description=description,
            input_schema=input_schema or {},
            output_schema=output_schema or {},
            permissions=permissions or [],
            metadata=metadata or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command_name": self.command_name,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "permissions": self.permissions,
            "metadata": self.metadata,
        }

