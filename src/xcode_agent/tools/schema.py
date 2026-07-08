from __future__ import annotations

from typing import Any

from xcode_agent.core.errors import ToolValidationError

_TYPE_CHECKS = {
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: (isinstance(value, int | float) and not isinstance(value, bool)),
    "boolean": lambda value: isinstance(value, bool),
    "array": lambda value: isinstance(value, list),
    "object": lambda value: isinstance(value, dict),
}


def validate_schema(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Validate a small JSON Schema subset used by Phase A tools."""
    if not schema:
        return

    schema_type = schema.get("type")
    if schema_type is not None:
        allowed = schema_type if isinstance(schema_type, list) else [schema_type]
        if not any(_matches_type(value, item) for item in allowed):
            expected = " or ".join(str(item) for item in allowed)
            raise ToolValidationError(f"{path} must be {expected}")

    if schema_type == "object" or isinstance(value, dict):
        _validate_object(value, schema, path)

    if schema_type == "array" or isinstance(value, list):
        _validate_array(value, schema, path)


def _matches_type(value: Any, schema_type: str) -> bool:
    check = _TYPE_CHECKS.get(schema_type)
    if check is None:
        return True
    return check(value)


def _validate_object(value: Any, schema: dict[str, Any], path: str) -> None:
    if not isinstance(value, dict):
        return

    properties = schema.get("properties", {})
    required = schema.get("required", [])
    for key in required:
        if key not in value:
            raise ToolValidationError(f"{path}.{key} is required")

    if schema.get("additionalProperties") is False:
        unknown = sorted(set(value) - set(properties))
        if unknown:
            raise ToolValidationError(f"{path} has unknown field(s): {', '.join(unknown)}")

    for key, child_schema in properties.items():
        if key in value and isinstance(child_schema, dict):
            validate_schema(value[key], child_schema, f"{path}.{key}")


def _validate_array(value: Any, schema: dict[str, Any], path: str) -> None:
    if not isinstance(value, list):
        return

    item_schema = schema.get("items")
    if not isinstance(item_schema, dict):
        return

    for idx, item in enumerate(value):
        validate_schema(item, item_schema, f"{path}[{idx}]")
