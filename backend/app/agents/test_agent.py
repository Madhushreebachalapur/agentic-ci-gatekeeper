"""Phase 6A Unit Test Generation Agent using BaseLLMProvider abstraction."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

from pydantic import ValidationError

from app.agents.prompts.test_gen_v1 import (
    PROMPT_VERSION,
    build_system_prompt,
    build_user_prompt,
)
from app.ai_boundary.llm_provider import BaseLLMProvider, LLMRequest
from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.test_schemas import TestAgentOutput

logger = logging.getLogger(__name__)


class TestGenerationError(RuntimeError):
    """Raised when test generation fails due to provider, timeout, or malformed output."""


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


@dataclass
class TestAgentResult:
    output: TestAgentOutput
    provider: str
    model: str
    prompt_version: str


class TestGenerationAgent:
    """Generates deterministic pytest unit tests for verified findings and patches."""

    def __init__(self, provider: BaseLLMProvider, settings: Settings) -> None:
        self.provider = provider
        self.settings = settings

    async def generate(
        self,
        *,
        finding: Finding,
        original_code: str,
        patched_code: str | None,
        existing_tests_context: str,
        suggested_test_path: str,
    ) -> TestAgentResult:
        if not self.provider.is_configured:
            raise TestGenerationError(
                f"LLM provider '{self.provider.provider_name}' is not configured. "
                "Configure an API key in .env to generate unit tests."
            )

        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(
            file_path=finding.file_path,
            affected_symbol=finding.affected_symbol,
            finding_title=finding.title,
            finding_description=finding.description,
            expected_behavior=finding.expected_behavior,
            actual_behavior=finding.actual_behavior,
            evidence=finding.evidence,
            original_code=original_code,
            patched_code=patched_code,
            existing_tests_context=existing_tests_context,
            suggested_test_path=suggested_test_path,
        )

        request = LLMRequest(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.0,
            max_tokens=self.settings.llm_max_tokens,
            response_json=True,
            metadata={"finding_id": finding.finding_id, "prompt_version": PROMPT_VERSION},
        )

        max_attempts = max(1, self.settings.test_generation_max_retries + 1)
        last_error = "Unknown test generation failure"

        for attempt in range(1, max_attempts + 1):
            try:
                response = await asyncio.wait_for(
                    self.provider.generate(request),
                    timeout=float(self.settings.test_generation_timeout_seconds),
                )
            except TimeoutError:
                last_error = (
                    f"Test generation timed out after "
                    f"{self.settings.test_generation_timeout_seconds}s"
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
                parsed = TestAgentOutput.model_validate(payload)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = f"Malformed test agent JSON output: {exc}"
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue

            if not parsed.test_code.strip():
                last_error = "Test agent returned empty test_code."
                logger.warning("Attempt %d/%d: %s", attempt, max_attempts, last_error)
                continue

            return TestAgentResult(
                output=parsed,
                provider=response.provider,
                model=response.model,
                prompt_version=PROMPT_VERSION,
            )

        raise TestGenerationError(last_error)
