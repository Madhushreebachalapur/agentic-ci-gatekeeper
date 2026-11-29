"""Agent 3: Finding Reviewer Agent (Independent LLM).

Independently evaluates each candidate finding against actual code context.
Can reject false positives or mark inconclusive.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.agents.prompts import reviewer_agent_v1
from app.ai_boundary.llm_provider import BaseLLMProvider, LLMRequest
from app.models.finding_schemas import RawFinding, ReviewerDecision, ReviewVerdict
from app.utils.path_security import normalize_relative_path, resolve_safe_path

logger = logging.getLogger(__name__)


class FindingReviewerAgent:
    """Independent reviewer verifying each candidate finding against code."""

    def __init__(self, provider: BaseLLMProvider, project_root: Path) -> None:
        self.provider = provider
        self.project_root = project_root

    async def review_finding(
        self,
        finding: RawFinding,
    ) -> ReviewerDecision:
        """Review an individual finding independently."""
        # Read the cited file if possible
        source_context = ""
        try:
            rel = normalize_relative_path(finding.file_path)
            abs_p = resolve_safe_path(self.project_root, rel)
            if abs_p.is_file():
                source_context = abs_p.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            source_context = f"[File could not be read: {exc}]"

        finding_dict = finding.model_dump()
        finding_json = json.dumps(finding_dict, indent=2)

        system_prompt = reviewer_agent_v1.build_system_prompt()
        user_prompt = reviewer_agent_v1.build_user_prompt(
            finding_json=finding_json,
            source_context=source_context,
        )

        request = LLMRequest(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=2048,
            response_json=True,
        )

        try:
            response = await self.provider.generate(request)
            return self._parse_decision(response.content, finding.title)
        except Exception as exc:
            logger.warning("Reviewer call failed: %s", exc)
            return ReviewerDecision(
                finding_id_ref=finding.title,
                verdict="inconclusive",
                notes=f"Reviewer execution failed: {exc}",
            )

    def _parse_decision(self, raw_content: str, default_title: str) -> ReviewerDecision:
        try:
            data = json.loads(raw_content)
        except Exception as exc:
            return ReviewerDecision(
                finding_id_ref=default_title,
                verdict="inconclusive",
                notes=f"Malformed reviewer output JSON: {exc}",
            )

        decisions = data.get("decisions", [])
        if decisions and isinstance(decisions[0], dict):
            d = decisions[0]
            raw_v = str(d.get("verdict", "plausible")).lower()
            valid_verdicts: set[ReviewVerdict] = {
                "confirmed", "plausible", "speculative", "rejected", "inconclusive"
            }
            verdict: ReviewVerdict = raw_v if raw_v in valid_verdicts else "plausible"
            return ReviewerDecision(
                finding_id_ref=str(d.get("finding_id_ref", default_title)),
                verdict=verdict,
                notes=str(d.get("notes", "")),
                refined_title=d.get("refined_title"),
                refined_description=d.get("refined_description"),
            )

        return ReviewerDecision(
            finding_id_ref=default_title,
            verdict="plausible",
            notes="Default fallback review decision",
        )
