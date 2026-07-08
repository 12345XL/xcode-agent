from __future__ import annotations

import json

from xcode_agent.evals.models import EvalResult


class EvalReporter:
    def to_json(self, results: list[EvalResult]) -> str:
        return json.dumps([result.to_dict() for result in results], ensure_ascii=False, indent=2)

    def to_markdown(self, results: list[EvalResult]) -> str:
        lines = ["# Eval Report", "", "| Case | Status | Error |", "|---|---|---|"]
        for result in results:
            lines.append(
                f"| {result.case_id} | {result.status} | {result.error_code or ''} |"
            )
        return "\n".join(lines)

