"""Проверка направления зависимостей без загрузки модулей приложения."""

import ast
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "app"
ALLOWED = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "entrypoints": {"application", "entrypoints"},
    "infrastructure": {"domain", "application", "infrastructure"},
}
CORE = {"domain", "application"}
PURE = {
    "collections.abc",
    "dataclasses",
    "datetime",
    "enum",
    "functools",
    "ipaddress",
    "re",
    "typing",
    "unicodedata",
    "urllib.parse",
}


def test_dependencies_point_inward() -> None:
    violations = []
    for path in SOURCE.rglob("*.py"):
        name = path.relative_to(SOURCE)
        if str(name) == "bootstrap.py":
            continue
        layer = name.parts[0]
        if len(name.parts) == 1 and path.name == "__init__.py":
            assert not any(
                isinstance(node, (ast.Import, ast.ImportFrom))
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            )
            continue
        assert layer in ALLOWED, str(name)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                assert node.level == 0, str(name)
                modules = [node.module or ""]
            elif isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            else:
                continue
            for module in modules:
                root, _, suffix = module.partition(".")
                if root == "app":
                    ok = suffix.partition(".")[0] in ALLOWED[layer]
                elif layer in CORE:
                    ok = root in sys.stdlib_module_names and module in PURE
                else:
                    ok = True
                if not ok:
                    violations.append(f"{name}:{node.lineno} -> {module}")
    assert not violations, violations
