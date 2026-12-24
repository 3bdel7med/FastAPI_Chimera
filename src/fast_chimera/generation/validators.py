"""Responsibility: cheap static checks on generated code, before anything is written to disk.

Patterns: Strategy + Chain. Each rule is its own small class with one `check` method;
`ValidatorChain` runs them in order. To add a rule, add a class and put it in the list
(Open/Closed: nothing that already exists has to change)."""

from __future__ import annotations

import ast
import re
from typing import Protocol

from fast_chimera.planning.schemas import FileSpec


class CodeValidator(Protocol):
    def check(self, code: str, spec: FileSpec) -> list[str]:
        """Return a list of problems; an empty list means the code passes this rule."""


class NotEmptyValidator:
    def check(self, code: str, spec: FileSpec) -> list[str]:
        return [] if code.strip() else ["The file is empty."]


class SyntaxValidator:
    def check(self, code: str, spec: FileSpec) -> list[str]:
        try:
            ast.parse(code)
        except SyntaxError as error:
            return [f"SyntaxError on line {error.lineno}: {error.msg}"]
        return []


class RouterValidator:
    """A router file must expose `router`, because the injector registers it by that name."""

    def check(self, code: str, spec: FileSpec) -> list[str]:
        if spec.kind != "router":
            return []
        if _defines_module_level_name(ast.parse(code), "router"):
            return []
        return ["A router module must define a module-level `router = APIRouter(...)`."]


class TestFileValidator:
    __test__ = False  # not a pytest test class, despite the name

    def check(self, code: str, spec: FileSpec) -> list[str]:
        if spec.kind != "test":
            return []
        tree = ast.parse(code)
        has_test_function = any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_") for node in ast.walk(tree)
        )
        return [] if has_test_function else ["A test module must contain at least one function named test_*."]


class ArchitectureContractValidator:
    """Check that a generated module actually provides and imports its approved symbols."""

    def check(self, code: str, spec: FileSpec) -> list[str]:
        if not (spec.imports or spec.exports or spec.functions or spec.classes):
            return []
        tree = ast.parse(code)
        top_level_functions = {
            node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        top_level_classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
        top_level_names = set(top_level_functions) | set(top_level_classes)
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                top_level_names.update(target.id for target in targets if isinstance(target, ast.Name))
            elif isinstance(node, ast.ImportFrom):
                top_level_names.update(alias.asname or alias.name for alias in node.names)
            elif isinstance(node, ast.Import):
                top_level_names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)

        problems: list[str] = []
        for exported in spec.exports:
            if exported.name not in top_level_names:
                problems.append(f"Approved export `{exported.name}` is not defined or imported at module level.")
        for required in spec.functions:
            name = _contract_identifier(required)
            if name and name not in top_level_functions:
                problems.append(f"Approved function `{name}` is missing.")
        for required in spec.classes:
            name = _contract_identifier(required)
            if name and name not in top_level_classes:
                problems.append(f"Approved class `{name}` is missing.")

        actual_imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
        for contract in spec.imports:
            matching = [node for node in actual_imports if (
                isinstance(node, ast.ImportFrom) and node.module == contract.module
            ) or (
                isinstance(node, ast.Import) and any(alias.name == contract.module for alias in node.names)
            )]
            if not matching:
                problems.append(f"Approved module import `{contract.module}` is missing.")
                continue
            imported_symbols = {
                alias.name for node in matching if isinstance(node, ast.ImportFrom) for alias in node.names
            }
            if contract.symbols and not imported_symbols.issuperset(contract.symbols):
                problems.append(
                    f"Approved symbols {contract.symbols} are not imported from `{contract.module}`."
                )
        return problems


def _contract_identifier(description: str) -> str | None:
    match = re.match(r"\s*(?:(?:async\s+)?def|class)\s+([A-Za-z_]\w*)|\s*([A-Za-z_]\w*)", description)
    return (match.group(1) or match.group(2)) if match else None


class ValidatorChain:
    """Runs the validators in order and stops at the first one that reports problems.
    Order matters: the syntax check comes first because later rules need parseable code."""

    def __init__(self, validators: list[CodeValidator] | None = None) -> None:
        self._validators = validators or [
            NotEmptyValidator(),
            SyntaxValidator(),
            RouterValidator(),
            ArchitectureContractValidator(),
            TestFileValidator(),
        ]

    def check(self, code: str, spec: FileSpec) -> list[str]:
        for validator in self._validators:
            problems = validator.check(code, spec)
            if problems:
                return problems
        return []


def _defines_module_level_name(tree: ast.Module, name: str) -> bool:
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            if any(isinstance(target, ast.Name) and target.id == name for target in statement.targets):
                return True
        elif isinstance(statement, ast.AnnAssign):
            if isinstance(statement.target, ast.Name) and statement.target.id == name:
                return True
    return False
