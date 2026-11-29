"""Agent 2: Logic Analysis Agent (LLM).

Consumes ContextReport, reasons about defect patterns, outputs structured RawFindings.
"""

from __future__ import annotations

import json
import logging

from app.agents.context_agent import ContextReport
from app.agents.prompts import logic_agent_v1
from app.ai_boundary.llm_provider import BaseLLMProvider, LLMRequest
from app.models.finding_schemas import LogicAgentOutput, RawFinding

logger = logging.getLogger(__name__)


class LogicAnalysisAgent:
    """Analyzes contextual code for genuine logic bugs using an LLM."""

    def __init__(self, provider: BaseLLMProvider) -> None:
        self.provider = provider

    async def analyze(
        self,
        report: ContextReport,
        scope: str,
    ) -> LogicAgentOutput:
        """Execute LLM logic analysis and validate the structured response."""
        system_prompt = logic_agent_v1.build_system_prompt()
        user_prompt = logic_agent_v1.build_user_prompt(
            scope=scope,
            target_description=report.target_summary,
            context_pack_text=report.formatted_pack_text,
            changed_lines_summary=report.changed_lines_summary,
        )

        request = LLMRequest(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=4096,
            response_json=True,
        )

        llm_response = await self.provider.generate(request)
        return self._parse_and_validate(llm_response.content)

    def _parse_and_validate(self, raw_content: str) -> LogicAgentOutput:
        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            logger.warning("Logic Agent response was not valid JSON: %s", exc)
            return LogicAgentOutput(
                findings=[],
                analysis_notes=f"Failed to parse LLM JSON: {exc}",
                limitations=["LLM response was not valid JSON."],
            )

        findings_raw = data.get("findings", [])
        validated_findings: list[RawFinding] = []

        valid_categories = {
            "Logic Error", "Incorrect Calculation", "Incorrect Condition",
            "Return Value Error", "Edge Case", "Runtime Error",
            "Integration/Regression", "Input Validation", "State/Side Effect", "Other",
        }
        valid_severities = {"Critical", "High", "Medium", "Low", "Informational"}
        valid_confidences = {"High", "Medium", "Low"}

        for item in findings_raw:
            if not isinstance(item, dict):
                continue
            try:
                cat = item.get("category", "Logic Error")
                if cat not in valid_categories:
                    cat = "Logic Error"

                sev = item.get("severity", "Medium")
                if sev not in valid_severities:
                    sev = "Medium"

                conf = item.get("confidence", "Medium")
                if conf not in valid_confidences:
                    conf = "Medium"

                finding = RawFinding(
                    title=str(item.get("title", "Untitled Defect")).strip() or "Untitled Defect",
                    category=cat,  # type: ignore[arg-type]
                    severity=sev,  # type: ignore[arg-type]
                    confidence=conf,  # type: ignore[arg-type]
                    file_path=str(item.get("file_path", "")).strip(),
                    line_start=(
                        int(item["line_start"])
                        if item.get("line_start") is not None
                        else None
                    ),
                    line_end=(
                        int(item["line_end"])
                        if item.get("line_end") is not None
                        else None
                    ),
                    affected_symbol=(
                        str(item["affected_symbol"])
                        if item.get("affected_symbol")
                        else None
                    ),
                    evidence=str(item.get("evidence", "")).strip(),
                    description=str(item.get("description", "")).strip(),
                    why_it_is_a_bug=str(item.get("why_it_is_a_bug", "")).strip(),
                    expected_behavior=str(item.get("expected_behavior", "")).strip(),
                    actual_behavior=str(item.get("actual_behavior", "")).strip(),
                    related_files=[str(f) for f in item.get("related_files", [])],
                    related_symbols=[str(s) for s in item.get("related_symbols", [])],
                    suggested_fix_description=(
                        str(item.get("suggested_fix_description", "")).strip()
                    ),
                )
                validated_findings.append(finding)
            except Exception as exc:
                logger.warning("Skipping malformed raw finding: %s (%s)", item, exc)

        notes = str(data.get("analysis_notes", ""))
        limitations = [str(lim) for lim in data.get("limitations", [])]

        return LogicAgentOutput(
            findings=validated_findings,
            analysis_notes=notes,
            limitations=limitations,
        )
