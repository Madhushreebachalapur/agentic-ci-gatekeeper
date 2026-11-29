
"""Abstract LLM provider boundary and implementations for Phase 3.

API keys are read solely from server environment variables via Settings and
must never be exposed to frontend clients or serialized over REST/WebSocket.
"""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.config.settings import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMRequest:
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_tokens: int = 4096
    response_json: bool = True
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    provider: str
    usage: dict[str, int] | None = None


class BaseLLMProvider(ABC):
    """Provider-agnostic interface for multi-agent LLM calls."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifier of the configured LLM provider."""

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """Whether the provider has a valid key configured."""

    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a completion request."""


class UnconfiguredLLMProvider(BaseLLMProvider):
    """Fallback provider when no valid LLM credentials are configured."""

    def __init__(self, settings: Settings) -> None:
        self._provider = settings.llm_provider

    @property
    def provider_name(self) -> str:
        return self._provider or "unconfigured"

    @property
    def is_configured(self) -> bool:
        return False

    async def generate(self, request: LLMRequest) -> LLMResponse:
        raise RuntimeError(
            f"LLM provider '{self.provider_name}' is not configured with an API key."
        )


class MockLLMProvider(BaseLLMProvider):
    """Mock provider for unit tests and reproducible verification without network calls."""

    def __init__(
        self,
        default_responses: list[str] | None = None,
        provider_name: str = "mock",
        model_name: str = "mock-model",
    ) -> None:
        self._responses = list(default_responses or [])
        self._call_history: list[LLMRequest] = []
        self._provider_name = provider_name
        self._model_name = model_name
        self.should_timeout = False
        self.should_fail = False
        self.fail_message = "Simulated provider failure"

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def is_configured(self) -> bool:
        return True

    def queue_response(self, response: str) -> None:
        self._responses.append(response)

    @property
    def call_history(self) -> list[LLMRequest]:
        return self._call_history

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self._call_history.append(request)
        if self.should_timeout:
            raise TimeoutError("Mock provider timeout")
        if self.should_fail:
            raise RuntimeError(self.fail_message)

        if self._responses:
            content = self._responses.pop(0)
        else:
            content = json.dumps(
                {"findings": [], "analysis_notes": "Mock clean analysis"}
            )

        return LLMResponse(
            content=content,
            model=self._model_name,
            provider=self._provider_name,
            usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        )


class OpenAIProvider(BaseLLMProvider):
    """Official OpenAI SDK AsyncOpenAI implementation with exponential retry backoff."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        secret_key = settings.openai_api_key
        self._api_key = secret_key.get_secret_value() if secret_key else None
        self._model = settings.llm_model or "gpt-4o-mini"
        self._timeout = float(settings.llm_timeout_seconds)
        self._max_retries = settings.llm_max_retries
        self._client = None

        if self._api_key:
            try:
                from openai import AsyncOpenAI

                self._client = AsyncOpenAI(
                    api_key=self._api_key,
                    timeout=self._timeout,
                    max_retries=0,
                )
            except ImportError:
                logger.warning("openai package not available; OpenAIProvider disabled.")

    @property
    def provider_name(self) -> str:
        return "openai"

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._client is not None)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if not self.is_configured:
            raise RuntimeError(
                "OpenAI provider is not configured with a valid OPENAI_API_KEY."
            )

        assert self._client is not None

        messages = [
            {"role": "system", "content": request.system_prompt},
            {"role": "user", "content": request.user_prompt},
        ]

        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        if request.response_json:
            kwargs["response_format"] = {"type": "json_object"}

        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                raw_response = await asyncio.wait_for(
                    self._client.chat.completions.create(**kwargs),
                    timeout=self._timeout,
                )

                choice = raw_response.choices[0]
                content = choice.message.content or ""
                usage_dict = None

                if raw_response.usage:
                    usage_dict = {
                        "prompt_tokens": raw_response.usage.prompt_tokens,
                        "completion_tokens": raw_response.usage.completion_tokens,
                        "total_tokens": raw_response.usage.total_tokens,
                    }

                return LLMResponse(
                    content=content,
                    model=raw_response.model,
                    provider=self.provider_name,
                    usage=usage_dict,
                )

            except TimeoutError as exc:
                last_error = TimeoutError(
                    f"OpenAI call timed out after {self._timeout}s."
                )
                logger.warning(
                    "OpenAI call timed out on attempt %d: %s",
                    attempt + 1,
                    exc,
                )
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "OpenAI call failed on attempt %d: %s",
                    attempt + 1,
                    exc,
                )

            if attempt < self._max_retries:
                await asyncio.sleep(1.5 ** attempt)

        msg = (
            f"OpenAI generation failed after "
            f"{self._max_retries + 1} attempts: {last_error}"
        )
        raise RuntimeError(msg)


class GeminiProvider(BaseLLMProvider):
    """Google Gemini SDK async provider with retry and timeout handling."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        secret_key = settings.gemini_api_key
        self._api_key = secret_key.get_secret_value() if secret_key else None
        self._model = settings.llm_model or "gemini-2.5-flash-lite"
        self._timeout = float(settings.llm_timeout_seconds)
        self._max_retries = settings.llm_max_retries
        self._client = None

        if self._api_key:
            try:
                from google import genai

                self._client = genai.Client(api_key=self._api_key)
            except ImportError:
                logger.warning(
                    "google-genai package not available; GeminiProvider disabled."
                )

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._client is not None)

    async def generate(self, request: LLMRequest) -> LLMResponse:
        if not self.is_configured:
            raise RuntimeError(
                "Gemini provider is not configured with a valid GEMINI_API_KEY."
            )

        assert self._client is not None

        from google.genai import types

        config_kwargs: dict[str, Any] = {
            "system_instruction": request.system_prompt,
            "temperature": request.temperature,
            "max_output_tokens": request.max_tokens,
        }

        if request.response_json:
            config_kwargs["response_mime_type"] = "application/json"

        config = types.GenerateContentConfig(**config_kwargs)
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                raw_response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=self._model,
                        contents=request.user_prompt,
                        config=config,
                    ),
                    timeout=self._timeout,
                )

                content = raw_response.text or ""
                usage_dict = None
                usage = raw_response.usage_metadata

                if usage:
                    usage_dict = {
                        "prompt_tokens": getattr(usage, "prompt_token_count", 0) or 0,
                        "completion_tokens": getattr(
                            usage, "candidates_token_count", 0
                        ) or 0,
                        "total_tokens": getattr(usage, "total_token_count", 0) or 0,
                    }

                return LLMResponse(
                    content=content,
                    model=self._model,
                    provider=self.provider_name,
                    usage=usage_dict,
                )

            except TimeoutError as exc:
                last_error = TimeoutError(
                    f"Gemini call timed out after {self._timeout}s."
                )
                logger.warning(
                    "Gemini call timed out on attempt %d: %s",
                    attempt + 1,
                    exc,
                )
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Gemini call failed on attempt %d: %s",
                    attempt + 1,
                    exc,
                )

            if attempt < self._max_retries:
                await asyncio.sleep(1.5 ** attempt)

        msg = (
            f"Gemini generation failed after "
            f"{self._max_retries + 1} attempts: {last_error}"
        )
        raise RuntimeError(msg)


def create_llm_provider(settings: Settings) -> BaseLLMProvider:
    """Factory creating the appropriate LLM provider based on settings."""

    provider_name = (settings.llm_provider or "").lower().strip()

    if provider_name == "gemini" and settings.gemini_api_key:
        return GeminiProvider(settings)

    if provider_name == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings)

    return UnconfiguredLLMProvider(settings)
