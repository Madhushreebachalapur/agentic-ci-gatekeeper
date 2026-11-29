"""
Phase 3 versioned prompt templates — Context Agent v1.
"""

PROMPT_VERSION = "context_agent_v1"


def build_system_prompt() -> str:
    return (
        "You are the Repository Context Agent, a deterministic component that assembles "
        "structured repository context. You do not make LLM calls. This module is a stub "
        "that documents the agent's role."
    )


def build_user_prompt(scope: str, target_file: str | None, target_symbol: str | None) -> str:
    parts = [f"Scope: {scope}"]
    if target_file:
        parts.append(f"Target file: {target_file}")
    if target_symbol:
        parts.append(f"Target symbol: {target_symbol}")
    return " | ".join(parts)
