from __future__ import annotations

import json
import re
import shlex
from collections import Counter
from typing import Any

from xcode_agent.core.runtime_types import ToolResult

DEFAULT_MAX_CHARS = 48_000
SECTION_TAIL_CHARS = 8_000
SMALL_TEXT_CHARS = 16_000


def compress_tool_result(result: ToolResult, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Create a model-facing summary that preserves debugging facts.

    The full ToolResult remains available in checkpoints/reports. This function
    is only for the text injected back into the LLM conversation.
    """

    status = "ok" if result.ok else "error"
    header = [f"{result.name} returned {status}"]
    error_code = result.metadata.get("error_code")
    if error_code:
        header.append(f"error_code: {error_code}")

    body = _compress_content(result)
    return _limit_preserving_tail("\n".join([*header, body]).strip(), max_chars)


def _compress_content(result: ToolResult) -> str:
    content = result.content
    if isinstance(content, dict):
        if _looks_like_command_result(content):
            return _compress_command_result(result.name, result.ok, content)
        if _contains_diff(content):
            return _compress_mapping_with_diff(content, result.metadata)
        return _compress_mapping(content, result.metadata)
    if isinstance(content, list):
        return _compress_list(content, result.metadata)
    if isinstance(content, str):
        return _compress_text(result.name, content, result.metadata)
    return _compress_json(content)


def _looks_like_command_result(content: dict[str, Any]) -> bool:
    return {"command", "exit_code", "stdout", "stderr"}.issubset(content)


def _compress_command_result(name: str, ok: bool, content: dict[str, Any]) -> str:
    command = content.get("command")
    exit_code = content.get("exit_code")
    stdout = _as_text(content.get("stdout"))
    stderr = _as_text(content.get("stderr"))
    lines = [
        f"command: {_format_command(command)}",
        f"exit_code: {exit_code}",
    ]
    if content.get("error"):
        lines.append(f"error: {content['error']}")

    combined = "\n".join(part for part in (stdout, stderr) if part)
    if name == "git.diff" or _looks_like_diff(combined):
        lines.append(_compress_diff(combined))
    elif name == "run.pytest" or "pytest" in _format_command(command):
        lines.append(_compress_pytest(stdout=stdout, stderr=stderr, ok=ok))
    elif name == "run.ruff" or "ruff" in _format_command(command):
        lines.append(_compress_linter_output(stdout=stdout, stderr=stderr))
    else:
        lines.append(_stdout_stderr_tail(stdout=stdout, stderr=stderr))
    return "\n".join(line for line in lines if line)


def _compress_pytest(*, stdout: str, stderr: str, ok: bool) -> str:
    combined = "\n".join(part for part in (stdout, stderr) if part)
    if not combined:
        return "pytest output: <empty>"
    lines = combined.splitlines()
    important = _dedupe_preserve_order(
        line
        for line in lines
        if _is_pytest_signal_line(line)
    )
    summary = _pytest_summary_lines(lines)
    sections = ["pytest summary:"]
    if summary:
        sections.extend(f"  {line}" for line in summary[:80])
    if important:
        sections.append("pytest key lines:")
        sections.extend(f"  {line}" for line in important[:160])
    if not ok:
        failure_block = _extract_named_block(
            lines,
            start_patterns=(r"=+ FAILURES =+", r"=+ ERRORS =+"),
            stop_pattern=r"=+ (short test summary info|warnings summary|.+) =+",
            max_lines=220,
        )
        if failure_block:
            sections.append("pytest failure excerpt:")
            sections.extend(f"  {line}" for line in failure_block)
    sections.append("pytest output tail:")
    sections.append(_tail_block(combined, SECTION_TAIL_CHARS))
    return "\n".join(sections)


def _is_pytest_signal_line(line: str) -> bool:
    stripped = line.strip()
    return bool(
        re.search(r"\b(FAILED|ERROR)\b\s+\S+", stripped)
        or re.search(r"\b(E|F)\s{2,}.+", stripped)
        or re.search(r"(AssertionError|Traceback|Exception|Error:)", stripped)
        or re.search(r"[\w./\\-]+\.py:\d+", stripped)
        or stripped.startswith(("short test summary info", "====", "____"))
    )


def _pytest_summary_lines(lines: list[str]) -> list[str]:
    summary = _extract_named_block(
        lines,
        start_patterns=(r"=+ short test summary info =+",),
        stop_pattern=r"=+ .+ =+",
        max_lines=120,
    )
    if summary:
        return summary
    return [
        line
        for line in lines[-80:]
        if re.search(r"\b(failed|passed|error|skipped|xfailed|xpassed|warnings?)\b", line)
    ]


def _compress_linter_output(*, stdout: str, stderr: str) -> str:
    combined = "\n".join(part for part in (stdout, stderr) if part)
    if not combined:
        return "linter output: <empty>"
    lines = combined.splitlines()
    important = _dedupe_preserve_order(
        line
        for line in lines
        if (
            re.search(r"[\w./\\-]+\.py:\d+:\d+", line)
            or re.search(r"\b[A-Z]\d{3,4}\b", line)
            or line.strip().startswith(("Found ", "All checks", "-->"))
        )
    )
    sections = ["linter key lines:"]
    sections.extend(f"  {line}" for line in important[:200])
    sections.append("linter output tail:")
    sections.append(_tail_block(combined, SECTION_TAIL_CHARS))
    return "\n".join(sections)


def _stdout_stderr_tail(*, stdout: str, stderr: str) -> str:
    sections: list[str] = []
    if stdout:
        sections.append("stdout tail:")
        sections.append(_tail_block(stdout, SECTION_TAIL_CHARS))
    if stderr:
        sections.append("stderr tail:")
        sections.append(_tail_block(stderr, SECTION_TAIL_CHARS))
    if not sections:
        return "output: <empty>"
    return "\n".join(sections)


def _compress_mapping_with_diff(content: dict[str, Any], metadata: dict[str, Any]) -> str:
    lines = _mapping_metadata_lines(content, metadata)
    diff = _as_text(content.get("diff") or content.get("unified_diff") or "")
    if diff:
        lines.append(_compress_diff(diff))
    return "\n".join(lines)


def _compress_mapping(content: dict[str, Any], metadata: dict[str, Any]) -> str:
    lines = _mapping_metadata_lines(content, metadata)
    priority = _priority_mapping(content)
    rendered = json.dumps(priority, ensure_ascii=False, indent=2, sort_keys=True)
    lines.append("content:")
    lines.append(_limit(rendered, SMALL_TEXT_CHARS))
    return "\n".join(lines)


def _mapping_metadata_lines(content: dict[str, Any], metadata: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for key in (
        "path",
        "relative_path",
        "patch_id",
        "record_id",
        "status",
        "reason",
        "error",
        "exit_code",
    ):
        if key in content and content[key] not in (None, ""):
            lines.append(f"{key}: {content[key]}")
    for key in (
        "error_code",
        "exit_code",
        "truncated",
        "original_size_chars",
        "limit_chars",
        "count",
    ):
        if key in metadata and metadata[key] not in (None, ""):
            lines.append(f"metadata.{key}: {metadata[key]}")
    return lines


def _priority_mapping(content: dict[str, Any]) -> dict[str, Any]:
    important_keys = (
        "error",
        "reason",
        "details",
        "retryable",
        "path",
        "relative_path",
        "line",
        "column",
        "status",
        "patch_id",
        "record_id",
        "before_sha256",
        "after_sha256",
        "truncated_preview",
    )
    selected = {key: content[key] for key in important_keys if key in content}
    for key, value in content.items():
        if key in selected or key in {"diff", "unified_diff", "stdout", "stderr"}:
            continue
        if len(selected) >= 20:
            break
        selected[key] = value
    return selected


def _compress_list(content: list[Any], metadata: dict[str, Any]) -> str:
    if all(isinstance(item, dict) and {"path", "line", "text"}.issubset(item) for item in content):
        return _compress_search_matches(content, metadata)
    if all(isinstance(item, str) for item in content):
        return _compress_string_list(content, metadata)
    rendered = json.dumps(content[:100], ensure_ascii=False, indent=2)
    suffix = f"\n... [{len(content) - 100} more items]" if len(content) > 100 else ""
    return _limit(rendered + suffix, SMALL_TEXT_CHARS)


def _compress_search_matches(content: list[Any], metadata: dict[str, Any]) -> str:
    path_counts = Counter(str(item.get("path", "")) for item in content if isinstance(item, dict))
    lines = [
        f"matches: {len(content)}",
        f"matched_files: {metadata.get('matched_files', len(path_counts))}",
        f"searched_files: {metadata.get('searched_files', 'unknown')}",
        f"truncated: {metadata.get('truncated', False)}",
    ]
    if path_counts:
        lines.append("top matched paths:")
        lines.extend(f"  {path}: {count}" for path, count in path_counts.most_common(12))
    lines.append("matches:")
    for item in content[:80]:
        if not isinstance(item, dict):
            continue
        lines.append(f"  {item.get('path')}:{item.get('line')}: {item.get('text')}")
    if len(content) > 80:
        lines.append(f"  ... [{len(content) - 80} more matches]")
    return "\n".join(lines)


def _compress_string_list(content: list[Any], metadata: dict[str, Any]) -> str:
    count = len(content)
    lines = [
        f"items: {count}",
        f"truncated: {metadata.get('truncated', False)}",
    ]
    for item in content[:120]:
        lines.append(f"  {item}")
    if count > 120:
        lines.append(f"  ... [{count - 120} more items]")
    return "\n".join(lines)


def _compress_text(name: str, text: str, metadata: dict[str, Any]) -> str:
    lines = []
    path = metadata.get("path")
    if path:
        lines.append(f"path: {path}")
    for key in ("size_bytes", "is_partial", "offset", "limit", "truncated"):
        if key in metadata:
            lines.append(f"{key}: {metadata[key]}")
    if _looks_like_diff(text):
        lines.append(_compress_diff(text))
    elif name == "FileRead":
        lines.append("file content:")
        lines.append(_head_tail_block(text, max_chars=SMALL_TEXT_CHARS))
    else:
        lines.append(_head_tail_block(text, max_chars=SMALL_TEXT_CHARS))
    return "\n".join(lines)


def _compress_diff(diff: str) -> str:
    if not diff:
        return "diff: <empty>"
    lines = diff.splitlines()
    files = [line for line in lines if line.startswith(("diff --git ", "+++ ", "--- "))]
    hunks = [line for line in lines if line.startswith("@@")]
    selected: list[str] = ["diff summary:"]
    selected.extend(f"  {line}" for line in files[:40])
    selected.extend(f"  {line}" for line in hunks[:80])
    selected.append("diff excerpt:")
    excerpt = _select_diff_lines(lines, max_lines=260)
    selected.extend(excerpt)
    if len(lines) > len(excerpt):
        selected.append(f"... [diff compressed from {len(lines)} lines]")
    return "\n".join(selected)


def _select_diff_lines(lines: list[str], max_lines: int) -> list[str]:
    selected: list[str] = []
    for line in lines:
        if (
            line.startswith(("diff --git ", "index ", "--- ", "+++ ", "@@", "+", "-"))
            or line.strip()
        ):
            selected.append(line)
        if len(selected) >= max_lines:
            break
    return selected


def _contains_diff(content: dict[str, Any]) -> bool:
    return any(key in content for key in ("diff", "unified_diff"))


def _looks_like_diff(text: str) -> bool:
    return bool(
        "diff --git " in text
        or re.search(r"(?m)^@@ .+ @@", text)
        or (re.search(r"(?m)^--- ", text) and re.search(r"(?m)^\+\+\+ ", text))
    )


def _compress_json(value: Any) -> str:
    return _limit(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), SMALL_TEXT_CHARS)


def _format_command(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(shlex.quote(str(part)) for part in command)
    return _as_text(command)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _tail_block(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text.rstrip()
    return "... [head omitted]\n" + text[-max_chars:].lstrip()


def _head_tail_block(text: str, *, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text.rstrip()
    head = max_chars // 2
    tail = max_chars - head
    return (
        text[:head].rstrip()
        + f"\n... [middle omitted, {len(text)} chars total]\n"
        + text[-tail:].lstrip()
    )


def _limit(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    suffix = "\n...[compressed result trimmed]"
    budget = max(0, max_chars - len(suffix))
    return text[:budget].rstrip() + suffix


def _limit_preserving_tail(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    marker = "\n...[middle trimmed, key tail preserved]\n"
    if max_chars <= len(marker) + 200:
        return _limit(text, max_chars)
    head = max_chars // 2
    tail = max_chars - head - len(marker)
    return text[:head].rstrip() + marker + text[-tail:].lstrip()


def _dedupe_preserve_order(lines: Any) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        result.append(line)
    return result


def _extract_named_block(
    lines: list[str],
    *,
    start_patterns: tuple[str, ...],
    stop_pattern: str,
    max_lines: int,
) -> list[str]:
    started = False
    result: list[str] = []
    for line in lines:
        if not started:
            if any(re.search(pattern, line) for pattern in start_patterns):
                started = True
                result.append(line)
            continue
        elif len(result) > 1 and re.search(stop_pattern, line):
            break
        else:
            result.append(line)
        if len(result) >= max_lines:
            break
    return result


__all__ = ["compress_tool_result"]
