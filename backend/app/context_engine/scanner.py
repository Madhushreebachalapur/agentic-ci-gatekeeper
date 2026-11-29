"""Repository scanner honoring .gitignore, exclusions, security rules, and metadata."""

import fnmatch
import json
import logging
import os
import re
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.config.settings import Settings
from app.context_engine.language_analyzer import UnsupportedLanguageAnalyzer
from app.context_engine.python_ast_analyzer import PythonAstAnalyzer
from app.models.context_schemas import (
    FileStructureResponse,
    ProjectMetadataSummary,
    RepoScanSummary,
    ScannedFileInfo,
    SyntaxIssue,
    UnsupportedLanguageSummary,
)
from app.services.file_service import EXTENSION_LANGUAGE_MAP

logger = logging.getLogger(__name__)

MANIFEST_NAMES = frozenset(
    {
        "pyproject.toml",
        "requirements.txt",
        "requirements-dev.txt",
        "setup.py",
        "setup.cfg",
        "pipfile",
        "poetry.lock",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "cargo.toml",
        "go.mod",
        "pom.xml",
    }
)

CONFIG_NAMES = frozenset(
    {
        "tsconfig.json",
        "vite.config.ts",
        "vite.config.js",
        "tailwind.config.js",
        "tailwind.config.ts",
        "postcss.config.js",
        "ruff.toml",
        ".ruff.toml",
        "pytest.ini",
        "tox.ini",
        ".flake8",
        ".gitignore",
        ".python-version",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
    }
)

FRAMEWORK_SIGNATURES: dict[str, str] = {
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "pytest": "Pytest",
    "pydantic": "Pydantic",
    "sqlalchemy": "SQLAlchemy",
    "langgraph": "LangGraph",
    "react": "React",
    "vite": "Vite",
    "tailwindcss": "Tailwind CSS",
    "typescript": "TypeScript",
    "monaco-editor": "Monaco Editor",
}


@dataclass
class ScanArtifact:
    """In-memory repository scan result including parsed per-file structures and source cache."""

    summary: RepoScanSummary
    structures: dict[str, FileStructureResponse]
    sources: dict[str, str]


@dataclass(frozen=True)
class _GitIgnoreRule:
    base_rel: str
    pattern: str
    dir_only: bool
    negated: bool
    anchored: bool


class _GitIgnoreMatcher:
    """Lightweight .gitignore rule evaluator for root and nested .gitignore files."""

    def __init__(self) -> None:
        self.rules: list[_GitIgnoreRule] = []
        self.loaded = False

    def load_file(self, base_rel: str, gitignore_path: Path) -> None:
        try:
            text = gitignore_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        self.loaded = True
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            negated = line.startswith("!")
            if negated:
                line = line[1:].strip()
            if not line:
                continue
            dir_only = line.endswith("/")
            if dir_only:
                line = line.rstrip("/")
            anchored = line.startswith("/")
            if anchored:
                line = line.lstrip("/")
            if line:
                self.rules.append(
                    _GitIgnoreRule(
                        base_rel=base_rel,
                        pattern=line,
                        dir_only=dir_only,
                        negated=negated,
                        anchored=anchored,
                    )
                )

    def is_ignored(self, rel_path: str, *, is_dir: bool) -> bool:
        ignored = False
        for rule in self.rules:
            if rule.dir_only and not is_dir:
                continue
            sub_rel = self._relative_to_base(rel_path, rule.base_rel)
            if sub_rel is None:
                continue
            if self._matches(sub_rel, rule):
                ignored = not rule.negated
        return ignored

    @staticmethod
    def _relative_to_base(rel_path: str, base_rel: str) -> str | None:
        if not base_rel:
            return rel_path
        prefix = f"{base_rel}/"
        if rel_path == base_rel:
            return ""
        if rel_path.startswith(prefix):
            return rel_path[len(prefix) :]
        return None

    @staticmethod
    def _matches(sub_rel: str, rule: _GitIgnoreRule) -> bool:
        if not sub_rel:
            return False
        pat = rule.pattern
        if "/" in pat or rule.anchored:
            return fnmatch.fnmatch(sub_rel, pat) or fnmatch.fnmatch(
                sub_rel, f"{pat}/*"
            )
        name = sub_rel.rsplit("/", 1)[-1]
        return fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(sub_rel, f"*/{pat}")


class RepoScannerService:
    """Scans a local project safely, honoring .gitignore, size limits, and secret exclusions."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.python_analyzer = PythonAstAnalyzer()
        self.unsupported_analyzer = UnsupportedLanguageAnalyzer()

    def scan_repository(
        self,
        project_root: Path,
        progress_cb: Callable[[int, str, str], None] | None = None,
    ) -> ScanArtifact:
        real_root = Path(os.path.realpath(project_root))
        excluded_dirs = frozenset(self.settings.excluded_dir_names)
        gitignore = _GitIgnoreMatcher()

        root_gi = real_root / ".gitignore"
        if root_gi.is_file() and not root_gi.is_symlink():
            gitignore.load_file("", root_gi)

        discovered_files: list[tuple[Path, str, int]] = []
        directory_count = 0
        ignored_dirs_hit: set[str] = set()
        excluded_sensitive: list[str] = []
        skipped_binary = 0
        skipped_oversized = 0
        truncated = False

        if progress_cb:
            progress_cb(10, "scanning", "Discovering repository files and honoring .gitignore...")

        def walk_dir(current: Path, rel_prefix: str) -> None:
            nonlocal directory_count, truncated, excluded_sensitive
            if len(discovered_files) >= self.settings.max_scan_files:
                truncated = True
                return

            nested_gi = current / ".gitignore"
            if rel_prefix and nested_gi.is_file() and not nested_gi.is_symlink():
                gitignore.load_file(rel_prefix, nested_gi)

            try:
                entries = sorted(
                    os.scandir(current),
                    key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()),
                )
            except OSError:
                return

            for entry in entries:
                if len(discovered_files) >= self.settings.max_scan_files:
                    truncated = True
                    return

                # Never follow symlinks escaping the project root
                if entry.is_symlink():
                    try:
                        target = Path(os.path.realpath(entry.path))
                        target.relative_to(real_root)
                    except ValueError:
                        continue

                is_dir = entry.is_dir(follow_symlinks=False)
                rel_path = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name

                if is_dir:
                    if entry.name in excluded_dirs:
                        ignored_dirs_hit.add(entry.name)
                        continue
                    if gitignore.is_ignored(rel_path, is_dir=True):
                        ignored_dirs_hit.add(rel_path)
                        continue
                    directory_count += 1
                    walk_dir(Path(entry.path), rel_path)
                    continue

                if gitignore.is_ignored(rel_path, is_dir=False):
                    continue

                if self._is_sensitive_file(entry.name, rel_path):
                    excluded_sensitive.append(rel_path)
                    continue

                try:
                    size_bytes = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue

                discovered_files.append((Path(entry.path), rel_path, size_bytes))

        walk_dir(real_root, "")

        if progress_cb:
            progress_cb(
                45,
                "analyzing",
                f"Analyzing {len(discovered_files)} files with AST & metadata extractors...",
            )

        scanned_infos: list[ScannedFileInfo] = []
        structures: dict[str, FileStructureResponse] = {}
        sources: dict[str, str] = {}
        language_counts: Counter[str] = Counter()
        unsupported_langs: dict[str, list[str]] = {}
        syntax_errors: list[SyntaxIssue] = []

        manifests: list[str] = []
        config_files: list[str] = []
        test_dirs: set[str] = set()
        test_files: list[str] = []
        dependencies: set[str] = set()
        frameworks: set[str] = set()
        python_version_hint: str | None = None
        package_managers: set[str] = set()

        total_functions = 0
        total_classes = 0
        total_imports = 0

        total_count = max(1, len(discovered_files))
        for idx, (full_path, rel_path, size_bytes) in enumerate(discovered_files):
            if progress_cb and idx > 0 and idx % 50 == 0:
                pct = 45 + int((idx / total_count) * 45)
                progress_cb(pct, "analyzing", f"Analyzed {idx}/{len(discovered_files)} files...")

            if size_bytes > self.settings.max_scan_file_bytes:
                skipped_oversized += 1
                continue

            try:
                raw_bytes = full_path.read_bytes()
            except OSError:
                continue

            if b"\x00" in raw_bytes[:8192]:
                skipped_binary += 1
                continue

            try:
                text = raw_bytes.decode("utf-8")
            except UnicodeDecodeError:
                skipped_binary += 1
                continue

            name_lower = full_path.name.lower()
            ext = full_path.suffix.lower() or None
            language = self._detect_language(full_path.name)
            category = self._categorize_file(rel_path, name_lower, language)

            scanned_infos.append(
                ScannedFileInfo(
                    path=rel_path,
                    extension=ext,
                    language=language,
                    size_bytes=size_bytes,
                    category=category,
                )
            )
            language_counts[language] += 1
            sources[rel_path] = text

            if category == "manifest":
                manifests.append(rel_path)
                py_ver, deps, pkg_mgr = self._inspect_manifest(name_lower, text)
                if py_ver and not python_version_hint:
                    python_version_hint = py_ver
                dependencies.update(deps)
                if pkg_mgr:
                    package_managers.add(pkg_mgr)
            elif category == "config":
                config_files.append(rel_path)
                if name_lower == ".python-version" and text.strip():
                    python_version_hint = text.strip().splitlines()[0]

            if category == "test":
                test_files.append(rel_path)
                parts = rel_path.split("/")
                if len(parts) > 1 and any("test" in p.lower() for p in parts[:-1]):
                    test_dirs.add(parts[0])

            if language in self.python_analyzer.supported_languages:
                struct = self.python_analyzer.analyze(rel_path, text, language)
                structures[rel_path] = struct
                total_imports += len(struct.imports)
                for sym in struct.symbols:
                    if sym.kind == "class":
                        total_classes += 1
                    else:
                        total_functions += 1
                if struct.syntax_error:
                    syntax_errors.append(struct.syntax_error)
            elif category in ("source", "test"):
                struct = self.unsupported_analyzer.analyze(rel_path, text, language)
                structures[rel_path] = struct
                unsupported_langs.setdefault(language, []).append(rel_path)

        # Infer frameworks from manifests/dependencies and Python imports
        for dep in dependencies:
            dep_norm = dep.lower().split("[")[0].strip()
            if dep_norm in FRAMEWORK_SIGNATURES:
                frameworks.add(FRAMEWORK_SIGNATURES[dep_norm])
        for struct in structures.values():
            for imp in struct.imports:
                root_mod = imp.module.split(".")[0].lower()
                if root_mod in FRAMEWORK_SIGNATURES:
                    frameworks.add(FRAMEWORK_SIGNATURES[root_mod])

        unsupported_summary = [
            UnsupportedLanguageSummary(
                language=lang,
                file_count=len(paths),
                sample_files=paths[:5],
                note=f"No structural AST analyzer for '{lang}' in Phase 2 (Python AST only).",
            )
            for lang, paths in sorted(unsupported_langs.items())
        ]

        limitations: list[str] = []
        if excluded_sensitive:
            limitations.append(
                f"Excluded {len(excluded_sensitive)} sensitive file(s) from content reading."
            )
        if skipped_binary:
            limitations.append(f"Skipped {skipped_binary} binary or non-UTF-8 file(s).")
        if skipped_oversized:
            limitations.append(
                f"Skipped {skipped_oversized} file(s) exceeding "
                f"{self.settings.max_scan_file_bytes:,} bytes."
            )
        if syntax_errors:
            limitations.append(
                f"Encountered {len(syntax_errors)} Python syntax error(s); "
                "affected files have partial/empty symbol trees."
            )
        if unsupported_summary:
            langs_str = ", ".join(u.language for u in unsupported_summary)
            limitations.append(
                f"Non-Python source languages ({langs_str}) are indexed as files only "
                "(no AST symbol extraction in Phase 2)."
            )

        summary = RepoScanSummary(
            project_root=str(real_root),
            project_name=real_root.name or str(real_root),
            scanned_at=datetime.now(UTC),
            total_files_discovered=len(discovered_files),
            analyzed_source_files=len(scanned_infos),
            skipped_binary_count=skipped_binary,
            skipped_oversized_count=skipped_oversized,
            excluded_sensitive_count=len(excluded_sensitive),
            excluded_sensitive_files=excluded_sensitive[:50],
            ignored_directories_hit=sorted(ignored_dirs_hit),
            gitignore_loaded=gitignore.loaded,
            truncated=truncated,
            language_counts=dict(sorted(language_counts.items())),
            directory_count=directory_count,
            files=scanned_infos,
            metadata=ProjectMetadataSummary(
                python_version_hint=python_version_hint,
                frameworks=sorted(frameworks),
                package_managers=sorted(package_managers),
                manifests=sorted(manifests),
                config_files=sorted(config_files),
                test_directories=sorted(test_dirs),
                test_files=sorted(test_files),
                dependencies=sorted(dependencies)[:100],
            ),
            total_functions=total_functions,
            total_classes=total_classes,
            total_imports=total_imports,
            syntax_errors=syntax_errors,
            unsupported_languages=unsupported_summary,
            limitations=limitations,
        )

        if progress_cb:
            progress_cb(95, "analyzing", "Finalizing repository context summary...")

        return ScanArtifact(summary=summary, structures=structures, sources=sources)

    def _is_sensitive_file(self, filename: str, rel_path: str) -> bool:
        lower_name = filename.lower()
        lower_rel = rel_path.lower()
        for pat in self.settings.sensitive_file_patterns:
            p = pat.lower()
            if fnmatch.fnmatch(lower_name, p) or fnmatch.fnmatch(lower_rel, p):
                return True
        return False

    @staticmethod
    def _detect_language(filename: str) -> str:
        lower = filename.lower()
        if lower in EXTENSION_LANGUAGE_MAP:
            return EXTENSION_LANGUAGE_MAP[lower]
        ext = Path(lower).suffix
        return EXTENSION_LANGUAGE_MAP.get(ext, "plaintext")

    @staticmethod
    def _categorize_file(
        rel_path: str, name_lower: str, language: str
    ) -> str:
        if name_lower in MANIFEST_NAMES or (
            name_lower.startswith("requirements") and name_lower.endswith(".txt")
        ):
            return "manifest"
        if name_lower in CONFIG_NAMES or name_lower.startswith(".eslintrc"):
            return "config"
        parts = [p.lower() for p in rel_path.split("/")]
        is_test_dir = any(p in ("tests", "test", "__tests__") for p in parts[:-1])
        is_test_name = (
            name_lower.startswith("test_")
            or name_lower.endswith("_test.py")
            or name_lower.endswith(".test.ts")
            or name_lower.endswith(".test.tsx")
            or name_lower.endswith(".spec.ts")
        )
        if (is_test_dir or is_test_name) and language in (
            "python",
            "typescript",
            "javascript",
        ):
            return "test"
        if language in ("markdown", "plaintext") and name_lower.endswith((".md", ".rst", ".txt")):
            return "docs"
        if language in ("python", "typescript", "javascript", "html", "css", "scss", "sql"):
            return "source"
        return "other"

    @staticmethod
    def _inspect_manifest(
        name_lower: str, text: str
    ) -> tuple[str | None, list[str], str | None]:
        py_ver: str | None = None
        deps: list[str] = []
        pkg_mgr: str | None = None

        if name_lower == "pyproject.toml":
            pkg_mgr = "pip/pyproject"
            try:
                data = tomllib.loads(text)
                proj = data.get("project", {})
                if isinstance(proj, dict):
                    req_py = proj.get("requires-python")
                    if isinstance(req_py, str):
                        py_ver = req_py
                    for dep in proj.get("dependencies", []) or []:
                        if isinstance(dep, str):
                            pkg = re.split(r"[<>=!~;\s\[]", dep, maxsplit=1)[0].strip()
                            if pkg:
                                deps.append(pkg)
            except tomllib.TOMLDecodeError:
                pass
        elif name_lower.startswith("requirements") and name_lower.endswith(".txt"):
            pkg_mgr = "pip"
            for raw in text.splitlines():
                line = raw.split("#", 1)[0].strip()
                if not line or line.startswith("-"):
                    continue
                pkg = re.split(r"[<>=!~;\s\[]", line, maxsplit=1)[0].strip()
                if pkg:
                    deps.append(pkg)
        elif name_lower == "package.json":
            pkg_mgr = "npm"
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    for key in ("dependencies", "devDependencies"):
                        section = data.get(key, {})
                        if isinstance(section, dict):
                            deps.extend(str(k) for k in section.keys())
            except json.JSONDecodeError:
                pass

        return py_ver, deps, pkg_mgr
