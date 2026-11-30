"""Architecture guard: ``app/engine`` is a pure package - no ``app.*`` imports
(other than relative intra-package ones), no framework / ORM / logging
imports, and no floating-point arithmetic."""

from __future__ import annotations

import ast
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[2] / "app" / "engine"
FORBIDDEN_PREFIXES = ("app", "fastapi", "sqlalchemy", "structlog", "pydantic", "redis", "starlette", "asyncio")


def _modules():
    files = sorted(ENGINE_DIR.glob("*.py"))
    assert files, f"no engine sources found in {ENGINE_DIR}"
    return files


def test_engine_has_no_forbidden_imports():
    offenders = []
    for path in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                if name.split(".")[0] in FORBIDDEN_PREFIXES:
                    offenders.append(f"{path.name}: import {name}")
    assert offenders == []


def test_engine_uses_no_floats():
    offenders = []
    for path in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                offenders.append(f"{path.name}:{node.lineno} float literal {node.value!r}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
                offenders.append(f"{path.name}:{node.lineno} float() call")
            if isinstance(node, ast.Import) and any(a.name in ("math", "random") for a in node.names):
                offenders.append(f"{path.name}:{node.lineno} imports {[a.name for a in node.names]}")
    assert offenders == []
