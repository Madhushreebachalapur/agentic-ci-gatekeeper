"""Python structural analyzer using the standard library `ast` module (no code execution)."""

import ast

from app.context_engine.language_analyzer import LanguageAnalyzer
from app.models.context_schemas import (
    CallSiteInfo,
    FileStructureResponse,
    GlobalDefinition,
    ImportInfo,
    ParameterInfo,
    SymbolInfo,
    SymbolKind,
    SyntaxIssue,
)


def _safe_unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _call_target_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _call_target_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    if isinstance(node, ast.Call):
        inner = _call_target_name(node.func)
        return f"{inner}(...)"
    if isinstance(node, ast.Subscript):
        base = _call_target_name(node.value)
        return f"{base}[...]"
    return "<dynamic>"


def _extract_parameters(args: ast.arguments) -> list[ParameterInfo]:
    params: list[ParameterInfo] = []
    pos_all = [*args.posonlyargs, *args.args]
    num_pos_defaults = len(args.defaults)
    first_default_idx = len(pos_all) - num_pos_defaults

    for idx, arg in enumerate(args.posonlyargs):
        params.append(
            ParameterInfo(
                name=arg.arg,
                annotation=_safe_unparse(arg.annotation),
                has_default=idx >= first_default_idx,
                kind="positional_only",
            )
        )

    offset = len(args.posonlyargs)
    for idx, arg in enumerate(args.args):
        params.append(
            ParameterInfo(
                name=arg.arg,
                annotation=_safe_unparse(arg.annotation),
                has_default=(offset + idx) >= first_default_idx,
                kind="positional_or_keyword",
            )
        )

    if args.vararg:
        params.append(
            ParameterInfo(
                name=f"*{args.vararg.arg}",
                annotation=_safe_unparse(args.vararg.annotation),
                has_default=False,
                kind="var_positional",
            )
        )

    for kw_arg, kw_default in zip(args.kwonlyargs, args.kw_defaults, strict=False):
        params.append(
            ParameterInfo(
                name=kw_arg.arg,
                annotation=_safe_unparse(kw_arg.annotation),
                has_default=kw_default is not None,
                kind="keyword_only",
            )
        )

    if args.kwarg:
        params.append(
            ParameterInfo(
                name=f"**{args.kwarg.arg}",
                annotation=_safe_unparse(args.kwarg.annotation),
                has_default=False,
                kind="var_keyword",
            )
        )

    return params


class _CallCollector(ast.NodeVisitor):
    """Collects call expressions strictly within a single function/class scope."""

    def __init__(self, caller_symbol: str) -> None:
        self.caller_symbol = caller_symbol
        self.calls: list[CallSiteInfo] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Do not descend into nested function bodies; they are collected as separate symbols
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return

    def visit_Call(self, node: ast.Call) -> None:
        raw_expr = _safe_unparse(node.func) or "<call>"
        callee = _call_target_name(node.func)
        self.calls.append(
            CallSiteInfo(
                callee_name=callee,
                raw_expression=raw_expr,
                line=node.lineno,
                caller_symbol=self.caller_symbol,
            )
        )
        self.generic_visit(node)


class PythonAstAnalyzer(LanguageAnalyzer):
    """Extracts symbols, imports, globals, calls, and syntax diagnostics from Python code."""

    @property
    def supported_languages(self) -> frozenset[str]:
        return frozenset({"python"})

    def analyze(
        self, file_path: str, source: str, language: str = "python"
    ) -> FileStructureResponse:
        try:
            tree = ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            return FileStructureResponse(
                path=file_path,
                language=language,
                supported=True,
                syntax_error=SyntaxIssue(
                    path=file_path,
                    line=exc.lineno,
                    offset=exc.offset,
                    message=exc.msg or "Invalid Python syntax",
                ),
            )

        imports: list[ImportInfo] = []
        globals_list: list[GlobalDefinition] = []
        symbols: list[SymbolInfo] = []

        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(
                        ImportInfo(
                            module=alias.name,
                            names=[],
                            alias=alias.asname,
                            is_from=False,
                            level=0,
                            line=node.lineno,
                        )
                    )
            elif isinstance(node, ast.ImportFrom):
                imports.append(
                    ImportInfo(
                        module=node.module or "",
                        names=[alias.name for alias in node.names],
                        alias=None,
                        is_from=True,
                        level=node.level,
                        line=node.lineno,
                    )
                )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        globals_list.append(
                            GlobalDefinition(name=target.id, line=node.lineno, kind="variable")
                        )
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                globals_list.append(
                    GlobalDefinition(
                        name=node.target.id, line=node.lineno, kind="annotated_variable"
                    )
                )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._collect_function(
                    node=node,
                    file_path=file_path,
                    parent_qname=None,
                    in_class=False,
                    out=symbols,
                )
            elif isinstance(node, ast.ClassDef):
                self._collect_class(
                    node=node,
                    file_path=file_path,
                    parent_qname=None,
                    out=symbols,
                )

        return FileStructureResponse(
            path=file_path,
            language=language,
            supported=True,
            imports=imports,
            symbols=symbols,
            globals=globals_list,
        )

    def _collect_class(
        self,
        *,
        node: ast.ClassDef,
        file_path: str,
        parent_qname: str | None,
        out: list[SymbolInfo],
    ) -> None:
        qname = f"{parent_qname}.{node.name}" if parent_qname else node.name
        decorators = [d for d in (_safe_unparse(dec) for dec in node.decorator_list) if d]
        bases = [b for b in (_safe_unparse(base) for base in node.bases) if b]
        params = [
            ParameterInfo(name=base, annotation=None, has_default=False, kind="base_class")
            for base in bases
        ]

        out.append(
            SymbolInfo(
                id=f"{file_path}::{qname}",
                name=node.name,
                qualified_name=qname,
                kind="class",
                file_path=file_path,
                parent_symbol=parent_qname,
                parameters=params,
                return_annotation=None,
                docstring=ast.get_docstring(node),
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                decorators=decorators,
                calls=[],
            )
        )

        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._collect_function(
                    node=child,
                    file_path=file_path,
                    parent_qname=qname,
                    in_class=True,
                    out=out,
                )
            elif isinstance(child, ast.ClassDef):
                self._collect_class(
                    node=child,
                    file_path=file_path,
                    parent_qname=qname,
                    out=out,
                )

    def _collect_function(
        self,
        *,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        file_path: str,
        parent_qname: str | None,
        in_class: bool,
        out: list[SymbolInfo],
    ) -> None:
        qname = f"{parent_qname}.{node.name}" if parent_qname else node.name
        if parent_qname and in_class:
            kind: SymbolKind = "method"
        elif parent_qname:
            kind = "nested_function"
        elif isinstance(node, ast.AsyncFunctionDef):
            kind = "async_function"
        else:
            kind = "function"

        decorators = [d for d in (_safe_unparse(dec) for dec in node.decorator_list) if d]
        collector = _CallCollector(caller_symbol=qname)
        for stmt in node.body:
            collector.visit(stmt)

        out.append(
            SymbolInfo(
                id=f"{file_path}::{qname}",
                name=node.name,
                qualified_name=qname,
                kind=kind,
                file_path=file_path,
                parent_symbol=parent_qname,
                parameters=_extract_parameters(node.args),
                return_annotation=_safe_unparse(node.returns),
                docstring=ast.get_docstring(node),
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                decorators=decorators,
                calls=collector.calls,
            )
        )

        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._collect_function(
                    node=child,
                    file_path=file_path,
                    parent_qname=qname,
                    in_class=False,
                    out=out,
                )
            elif isinstance(child, ast.ClassDef):
                self._collect_class(
                    node=child,
                    file_path=file_path,
                    parent_qname=qname,
                    out=out,
                )
