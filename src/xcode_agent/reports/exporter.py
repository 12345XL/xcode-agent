from __future__ import annotations

import json
from pathlib import Path

from xcode_agent.reports.run_report import RunReport


class RunReportExporter:
    def to_json(self, report: RunReport) -> str:
        return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)

    def to_markdown(self, report: RunReport) -> str:
        data = report.to_dict()
        lines = [
            f"# Run Report: {data['run_id']}",
            "",
            f"- Status: {data['status']}",
            f"- Task: {data.get('task') or 'unknown'}",
            f"- Started: {data.get('started_at') or 'unknown'}",
            f"- Ended: {data.get('ended_at') or 'unknown'}",
            f"- Duration ms: {data.get('duration_ms')}",
            f"- Model profile: {data.get('model_profile') or 'unknown'}",
            f"- Secret redaction: {data.get('secret_redaction_status')}",
            "",
            "## Files Changed",
        ]
        files_changed = data.get("files_changed", [])
        lines.extend(f"- {path}" for path in files_changed)
        if not files_changed:
            lines.append("- none")
        lines.extend(["", "## Patches"])
        patches = data.get("patches", [])
        lines.extend(
            f"- {patch.get('patch_id')} {patch.get('operation')} {patch.get('status')}"
            for patch in patches
        )
        if not patches:
            lines.append("- none")
        lines.extend(["", "## Approvals"])
        approvals = data.get("approvals", [])
        lines.extend(
            f"- {approval.get('approval_id')} {approval.get('status')}"
            for approval in approvals
        )
        if not approvals:
            lines.append("- none")
        lines.extend(["", "## Errors"])
        errors = data.get("errors", [])
        lines.extend(
            f"- {error.get('event_type') or error.get('error_code')}: {error.get('message', '')}"
            for error in errors
        )
        if not errors:
            lines.append("- none")
        lines.extend(["", "## References"])
        for ref in data.get("trace_refs", []):
            lines.append(f"- Trace: {ref}")
        for ref in data.get("checkpoint_refs", []):
            lines.append(f"- Checkpoint: {ref}")
        for ref in data.get("audit_refs", []):
            lines.append(f"- Audit: {ref}")
        return "\n".join(lines) + "\n"

    def to_text(self, report: RunReport) -> str:
        data = report.to_dict()
        return "\n".join(
            [
                f"Run: {data['run_id']}",
                f"Status: {data['status']}",
                f"Task: {data.get('task') or 'unknown'}",
                f"Started: {data.get('started_at') or 'unknown'}",
                f"Ended: {data.get('ended_at') or 'unknown'}",
                f"Duration ms: {data.get('duration_ms')}",
                f"Files changed: {', '.join(data.get('files_changed', [])) or 'none'}",
                f"Trace refs: {len(data.get('trace_refs', []))}",
                f"Checkpoint refs: {len(data.get('checkpoint_refs', []))}",
                f"Audit refs: {len(data.get('audit_refs', []))}",
                f"Secret redaction: {data.get('secret_redaction_status')}",
            ]
        )

    def export(
        self,
        report: RunReport,
        output: str | Path,
        *,
        format_name: str | None = None,
    ) -> Path:
        output_path = Path(output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        selected_format = format_name or self._format_from_path(output_path)
        if selected_format == "json":
            content = self.to_json(report)
        elif selected_format == "markdown":
            content = self.to_markdown(report)
        else:
            content = self.to_text(report)
        output_path.write_text(content, encoding="utf-8")
        return output_path

    def _format_from_path(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".json":
            return "json"
        if suffix in {".md", ".markdown"}:
            return "markdown"
        return "text"
