"""Extensible language analyzer boundary for structural code analysis."""

from abc import ABC, abstractmethod

from app.models.context_schemas import FileStructureResponse


class LanguageAnalyzer(ABC):
    """Interface implemented by per-language structural analyzers (Python AST in Phase 2)."""

    @property
    @abstractmethod
    def supported_languages(self) -> frozenset[str]:
        """Language identifiers handled by this analyzer."""

    @abstractmethod
    def analyze(self, file_path: str, source: str, language: str) -> FileStructureResponse:
        """Parse source text into structured symbols, imports, and diagnostics."""


class UnsupportedLanguageAnalyzer(LanguageAnalyzer):
    """Honest fallback for languages without a structural AST parser in Phase 2."""

    @property
    def supported_languages(self) -> frozenset[str]:
        return frozenset()

    def analyze(self, file_path: str, source: str, language: str) -> FileStructureResponse:
        return FileStructureResponse(
            path=file_path,
            language=language,
            supported=False,
            support_message=(
                f"Structural AST analysis is not implemented for '{language}' in Phase 2 "
                "(currently Python only)."
            ),
        )
