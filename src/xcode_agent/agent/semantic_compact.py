from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from xcode_agent.context.tokens import truncate_text_to_tokens
from xcode_agent.llm.messages import LLMMessage

SECTION_ORDER = (
    "Task Goal",
    "User Constraints",
    "Decisions Made",
    "Files Read",
    "Files Modified",
    "Tool Results Summary",
    "Current Open Problems",
    "Next Action",
)

PATH_RE = re.compile(
    r"(?P<path>(?:[A-Za-z]:)?(?:[\w .-]+[\\/])+[\w .@()+-]+\.[A-Za-z0-9_+-]+|"
    r"[\w .@()+-]+\.[A-Za-z0-9_+-]+)"
)


@dataclass(frozen=True)
class CompactEntry:
    role: str
    content: str
    metadata: dict[str, Any]


def build_semantic_message_summary(
    messages: Iterable[LLMMessage],
    *,
    max_tokens: int,
    previous_summary: str = "",
) -> str:
    compact_summaries: list[str] = []
    entries: list[CompactEntry] = []
    for message in messages:
        if not message.content.strip():
            continue
        if message.metadata.get("compacted"):
            compact_summaries.append(message.content)
            continue
        entries.append(CompactEntry(message.role, message.content, message.metadata))
    combined_previous = "\n\n".join(_dedupe([previous_summary, *compact_summaries]))
    return _build_semantic_summary(
        entries,
        previous_summary=combined_previous,
        max_tokens=max_tokens,
    )


def build_semantic_turn_summary(
    turns: Iterable[tuple[str, str]],
    *,
    max_tokens: int,
    previous_summary: str = "",
) -> str:
    entries: list[CompactEntry] = []
    for user, assistant in turns:
        if user.strip():
            entries.append(CompactEntry("user", user, {}))
        if assistant.strip():
            entries.append(CompactEntry("assistant", assistant, {}))
    return _build_semantic_summary(
        entries,
        previous_summary=previous_summary,
        max_tokens=max_tokens,
    )


def _build_semantic_summary(
    entries: list[CompactEntry],
    *,
    previous_summary: str,
    max_tokens: int,
) -> str:
    sections = {section: [] for section in SECTION_ORDER}
    if previous_summary.strip():
        sections["Decisions Made"].append(
            "Previous compact summary exists and should remain authoritative where relevant."
        )
        sections["Decisions Made"].append(
            truncate_text_to_tokens(previous_summary.strip(), 512, suffix=" ...")
        )

    user_entries = [entry for entry in entries if entry.role == "user"]
    assistant_entries = [entry for entry in entries if entry.role == "assistant"]
    tool_entries = [entry for entry in entries if entry.role == "tool"]

    if user_entries:
        sections["Task Goal"].append(_clean_bullet(user_entries[0].content, 160))
        latest = _clean_bullet(user_entries[-1].content, 160)
        if latest and latest not in sections["Task Goal"]:
            sections["Next Action"].append(latest)

    for entry in entries:
        _collect_constraints(entry, sections["User Constraints"])
        _collect_files(entry, sections)
        _collect_open_problems(entry, sections["Current Open Problems"])

    for entry in assistant_entries:
        _collect_decisions(entry, sections["Decisions Made"])

    for entry in tool_entries:
        sections["Tool Results Summary"].append(_tool_summary(entry))

    if not sections["Next Action"] and user_entries:
        sections["Next Action"].append(_clean_bullet(user_entries[-1].content, 160))

    item_budget = max(32, min(120, max_tokens // 10))
    for section, items in sections.items():
        sections[section] = [
            truncate_text_to_tokens(item, item_budget, suffix=" ...")
            for item in items
        ]

    rendered = _render_sections(sections)
    return truncate_text_to_tokens(rendered, max_tokens)


def _collect_constraints(entry: CompactEntry, out: list[str]) -> None:
    if entry.role != "user":
        return
    for line in _candidate_lines(entry.content):
        lowered = line.lower()
        if (
            any(
                marker in line
                for marker in (
                    "不要",
                    "不希望",
                    "必须",
                    "需要",
                    "先",
                    "只",
                    "直接",
                    "不要被",
                    "参考",
                    "借鉴",
                    "保留",
                    "移除",
                )
            )
            or any(marker in lowered for marker in ("must", "should", "don't", "do not", "only"))
        ):
            out.append(_clean_bullet(line, 160))


def _collect_decisions(entry: CompactEntry, out: list[str]) -> None:
    for line in _candidate_lines(entry.content):
        if any(
            marker in line
            for marker in (
                "已完成",
                "已经",
                "我会",
                "我没有",
                "我不会",
                "采用",
                "改成",
                "保留",
                "接入",
                "验证",
                "通过",
            )
        ):
            out.append(_clean_bullet(line, 180))


def _collect_files(entry: CompactEntry, sections: dict[str, list[str]]) -> None:
    metadata_path = entry.metadata.get("path") or entry.metadata.get("relative_path")
    if isinstance(metadata_path, str) and metadata_path:
        sections["Files Read"].append(metadata_path)
    for match in PATH_RE.finditer(entry.content):
        path = _normalize_path(match.group("path"))
        if not _looks_like_path(path):
            continue
        target = "Files Modified" if _looks_modified(entry, path) else "Files Read"
        sections[target].append(path)


def _collect_open_problems(entry: CompactEntry, out: list[str]) -> None:
    for line in _candidate_lines(entry.content):
        lowered = line.lower()
        if (
            any(marker in line for marker in ("失败", "错误", "报错", "未解决", "阻塞"))
            or any(
                marker in lowered
                for marker in ("failed", "error", "traceback", "blocked", "not found")
            )
        ):
            out.append(_clean_bullet(line, 180))


def _tool_summary(entry: CompactEntry) -> str:
    lines = [line for line in entry.content.splitlines() if line.strip()]
    priority = [
        line
        for line in lines
        if re.search(
            r"(returned|error_code|exit_code|FAILED|ERROR|AssertionError|Traceback|"
            r"diff summary|matches:|path:|stderr tail|stdout tail)",
            line,
        )
    ]
    selected = priority[:16] or lines[:8]
    return _clean_bullet(" | ".join(selected), 260)


def _candidate_lines(content: str) -> list[str]:
    lines: list[str] = []
    for raw in content.splitlines():
        line = raw.strip(" \t-*•>")
        if not line:
            continue
        if len(line) < 4:
            continue
        lines.append(line)
        if len(lines) >= 80:
            break
    if not lines and content.strip():
        lines.append(content.strip())
    return lines


def _clean_bullet(text: str, max_tokens: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    return truncate_text_to_tokens(cleaned, max_tokens, suffix=" ...")


def _render_sections(sections: dict[str, list[str]]) -> str:
    parts = ["Semantic compact summary:"]
    for section in SECTION_ORDER:
        parts.append(f"\n## {section}")
        items = _dedupe(sections[section])[:12]
        if not items:
            parts.append("- (none captured)")
            continue
        parts.extend(f"- {item}" for item in items if item)
    return "\n".join(parts)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def _looks_like_path(path: str) -> bool:
    if "://" in path:
        return False
    extension = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    known_extensions = {
        "py",
        "pyi",
        "toml",
        "json",
        "md",
        "txt",
        "yaml",
        "yml",
        "css",
        "html",
        "js",
        "ts",
        "tsx",
        "jsx",
        "rs",
        "go",
        "java",
        "cpp",
        "c",
        "h",
        "hpp",
        "cs",
        "sh",
        "ps1",
    }
    if extension not in known_extensions:
        return False
    if path.lower() in {"py", "toml", "json", "md", "txt"}:
        return False
    return "." in path and len(path) <= 260


def _normalize_path(raw: str) -> str:
    path = raw.strip("`'\".,;:()[]{}")
    if any(separator in path for separator in ("/", "\\")) and " " in path:
        path = path.split()[-1]
    return path


def _looks_modified(entry: CompactEntry, path: str) -> bool:
    index = entry.content.find(path)
    if index < 0:
        index = 0
    around = entry.content[max(0, index - 120) : index + 180]
    return bool(
        entry.role == "assistant"
        and any(marker in around for marker in ("修改", "改了", "新增", "删除", "更新", "patch"))
    ) or bool(
        any(marker in entry.content for marker in ("patch.create", "patch.apply", "Files Modified"))
    )


__all__ = [
    "build_semantic_message_summary",
    "build_semantic_turn_summary",
]
