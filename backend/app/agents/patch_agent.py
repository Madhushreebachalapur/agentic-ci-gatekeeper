"""Phase 5 Patch Generation Agent using BaseLLMProvider abstraction."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

from pydantic import ValidationError

from app.agents.prompts.patch_gen_v1 import (
    PROMPT_VERSION,
    build_system_prompt,
    build_user_prompt,
)
from app.ai_boundary.llm_provider import BaseLLMProvider, LLMRequest
from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import PatchAgentOutput
from app.models.risk_schemas import PolicyDecision, RiskAssessment

logger = logging.getLogger(__name__)


class PatchGenerationError(RuntimeError):
    """Raised when patch generation fails due to provider, timeout, or malformed output."""


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def format_numbered_source(source_text: str) -> str:
    lines = source_text.splitlines()
    return "\n".join(f"{idx}: {line}" for idx, line in enumerate(lines, start=1))


@dataclass
class PatchAgentResult:
    output: PatchAgentOutput
    provider: str
    model: str
    prompt_version: str


class PatchGenerationAgent:
    """Generates structured, localized edit blocks for verified findings."""

    def __init__(self, provider: BaseLLMProvider, settings: Settings) -> None:
        self.provider = provider
        self.settings = settings

    async def generate(
        self,
        *,
        finding: Finding,
        assessment: RiskAssessment,
        policy: PolicyDecision,
        source_text: str,
        context_summary: str = "",
    ) -> PatchAgentResult:
        if not self.provider.is_configured:
            raise PatchGenerationError(
                f"LLM provider '{self.provider.provider_name}' is not configured. "
                "Configure an API key in .env to generate patches."
            )

        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(
            file_path=finding.file_path,
            affected_symbol=finding.affected_symbol,
            line_start=finding.line_start,
            line_end=finding.line_end,
            finding_title=finding.title,
            finding_description=finding.description,
            why_it_is_a_bug=finding.why_it_is_a_bug,
            expected_behavior=finding.expected_behavior,
            actual_behavior=finding.actual_behavior,
            evidence=finding.evidence,
            suggested_fix_description=finding.suggested_fix_description,
            risk_level=assessment.risk_level,
            risk_score=assessment.risk_score,
            policy_outcome=policy.outcome,
            numbered_source=format_numbered_source(source_text),
            context_summary=context_summary,
        )

        request = LLMRequest(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=self.settings.llm_max_tokens,
            response_json=True,
            metadata={"finding_id": finding.finding_id, "prompt_version": PROMPT_VERSION},
        )

        max_attempts = max(1, self.settings.patch_max_retries + 1)
        last_error: str = "Unknown patch generation failure"

        for attempt in range(1, max_attempts + 1):
            try:
                response = await asyncio.wait_for(
                    self.provider.generate(request),
                    timeout=float(self.settings.patch_generation_timeout_seconds),
                )
            except TimeoutError:
                last_error = (
                    f"Patch generation timed out after "
                    f"{self.settings.patch_generation_timeout_seconds}s"
                )
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue
            except Exception as exc:
                last_error = f"LLM provider error: {exc}"
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue

            cleaned = _strip_json_fences(response.content)
            try:
                payload = json.loads(cleaned)
                parsed = PatchAgentOutput.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = f"Malformed patch agent JSON output: {exc}"
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue

            if not parsed.edit_blocks:
                last_error = "Patch agent returned empty edit_blocks."
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue

            return PatchAgentResult(
                output=parsed,
                provider=response.provider,
                model=response.model,
                prompt_version=PROMPT_VERSION,
            )

        raise PatchGenerationError(last_error)
