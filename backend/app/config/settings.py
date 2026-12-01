"""Environment-based application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed backend settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Agentic CI Gatekeeper IDE"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    sqlite_db_path: Path = Path("./data/gatekeeper.db")

    max_file_size_bytes: int = 2 * 1024 * 1024  # 2 MiB
    max_tree_depth: int = 12
    max_tree_entries: int = 5000

    # Phase 2 repository scanner & context pack limits
    max_scan_files: int = 5000
    max_scan_file_bytes: int = 512 * 1024  # 512 KiB per source file
    context_pack_max_items: int = 25
    context_pack_max_chars: int = 48_000
    excluded_dir_names: list[str] = Field(
        default_factory=lambda: [
            ".git",
            "node_modules",
            ".venv",
            "venv",
            "__pycache__",
            "dist",
            "build",
            "coverage",
            ".mypy_cache",
            ".pytest_cache",
            ".ruff_cache",
            "htmlcov",
            ".tox",
            ".nox",
        ]
    )
    sensitive_file_patterns: list[str] = Field(
        default_factory=lambda: [
            ".env",
            ".env.*",
            "*.pem",
            "*.key",
            "*.p12",
            "*.pfx",
            "*.crt",
            "*.jks",
            "id_rsa*",
            "id_ed25519*",
            "*credentials*",
            "*secret*",
            "*secrets*",
            "*.token",
            ".npmrc",
            ".pypirc",
            ".netrc",
        ]
    )

    terminal_enabled: bool = True
    terminal_timeout_seconds: int = 10

    # Phase 2+ AI boundary configuration (server env only, never exposed to frontend)
    llm_provider: str = "unconfigured"
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.0
    llm_max_tokens: int = 4096
    llm_timeout_seconds: int = 60
    llm_max_retries: int = 2
    analysis_max_files_per_run: int = 20
    analysis_max_chars_per_run: int = 120_000
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    # Phase 4 Risk & HITL Approval configuration (local configured identity, not auth)
    reviewer_identity: str = "local-user"
    hitl_max_comment_length: int = 1000

    # Phase 5 Patch Generation & Safe Application limits
    patch_max_changed_lines: int = 80
    patch_generation_timeout_seconds: int = 60
    patch_max_retries: int = 2
    patch_context_margin_lines: int = 25

    # Phase 6A Unit Test Generation, Safe Execution & Validation limits
    test_generation_timeout_seconds: int = 60
    test_generation_max_retries: int = 2
    test_exec_timeout_seconds: int = 20
    test_exec_total_timeout_seconds: int = 60
    test_exec_max_output_bytes: int = 65_536
    test_exec_max_concurrency: int = 2
    test_exec_max_memory_mb: int = 512
    risk_sensitive_patterns: list[str] = Field(
        default_factory=lambda: [
            "auth",
            "login",
            "logout",
            "password",
            "passwd",
            "jwt",
            "token",
            "secret",
            "crypto",
            "cipher",
            "oauth",
            "session",
            "permission",
            "rbac",
            "payment",
            "billing",
            "stripe",
        ]
    )
    risk_critical_business_patterns: list[str] = Field(
        default_factory=lambda: [
            "checkout",
            "ledger",
            "transfer",
            "invoice",
            "refund",
            "payroll",
            "gatekeeper",
        ]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()

