"""AST-based, read-only analysis of one Python module."""
from __future__ import annotations

import ast
import hashlib

from fast_chimera.analysis.ast_describers import class_field_names, function_signature, router_declaration
from fast_chimera.analysis.class_kinds import classify_class
from fast_chimera.analysis.models import ClassInfo, ModuleInfo, RouteInfo
from fast_chimera.core.paths import path_to_module

HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "options", "head"})


def analyze_source(code: str, relative_path: str) -> ModuleInfo:
    tree = ast.parse(code)
    module_name = path_to_module(relative_path)
    info = ModuleInfo(module=module_name, path=relative_path, content_hash=hashlib.sha256(code.encode("utf-8")).hexdigest())
    doc = ast.get_docstring(tree)
    if doc:
        info.description = doc.strip().splitlines()[0][:240]

    imported: list[str] = []
    for statement in ast.walk(tree):
        if isinstance(statement, ast.Import):
            imported.extend(alias.name for alias in statement.names)
        elif isinstance(statement, ast.ImportFrom) and statement.module:
            imported.append("." * statement.level + statement.module)
    info.imports = sorted(set(imported))

    for statement in tree.body:
        _read_top_level_statement(statement, info)
    info.routes = _find_routes(tree, module_name)
    declared = [c.name for c in info.classes] + [s.split("(", 1)[0].split()[-1] for s in info.functions]
    declared += [r.split(" ", 1)[0] for r in info.routers]
    info.exports = declared
    if not info.description:
        kinds = ", ".join(sorted({c.kind for c in info.classes}))
        info.description = "; ".join(filter(None, [f"Python module {module_name}", f"contains {kinds}" if kinds else "", f"{len(info.routes)} API route(s)" if info.routes else ""]))
    return info


def find_router_variables(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    return [declaration[0] for statement in tree.body if (declaration := router_declaration(statement))]


def _read_top_level_statement(statement: ast.stmt, info: ModuleInfo) -> None:
    if isinstance(statement, ast.ClassDef):
        bases = [ast.unparse(base) for base in statement.bases]
        info.classes.append(ClassInfo(statement.name, bases, class_field_names(statement), classify_class(bases), info.module))
    elif isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
        info.functions.append(function_signature(statement))
    else:
        declaration = router_declaration(statement)
        if declaration:
            name, prefix = declaration
            info.routers.append(f"{name} ({prefix})" if prefix else name)


def _find_routes(tree: ast.Module, module_name: str) -> list[RouteInfo]:
    routes: list[RouteInfo] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            route = _route_from_decorator(decorator, node.name, module_name)
            if route:
                routes.append(route)
    return routes


def _route_from_decorator(decorator: ast.expr, function_name: str, module_name: str) -> RouteInfo | None:
    if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute) or decorator.func.attr not in HTTP_METHODS:
        return None
    path = ast.unparse(decorator.args[0]).strip("'\"") if decorator.args else "?"
    return RouteInfo(decorator.func.attr.upper(), path, function_name, ast.unparse(decorator.func.value), module_name)
