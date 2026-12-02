"""Module boundaries from docs/architecture.md section 2, checked on the source code.

- A module in modules/ must not import another module.
- Core and shared apps must not import any module.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# config/ is left out on purpose: it is where the app is assembled (URLs, INSTALLED_APPS).
CORE_AND_SHARED = ("core", "clients", "client360", "visits", "lab", "followup", "rules", "reports", "api")


def imported_names(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def python_files(folder):
    return [p for p in (ROOT / folder).rglob("*.py") if "migrations" not in p.parts]


def test_core_and_shared_do_not_import_modules():
    offenders = [
        f"{path.relative_to(ROOT)} imports {name}"
        for folder in CORE_AND_SHARED
        for path in python_files(folder)
        for name in imported_names(path)
        if name == "modules" or name.startswith("modules.")
    ]
    assert offenders == []


def test_modules_do_not_import_each_other():
    offenders = []
    for package in (ROOT / "modules").iterdir():
        if not package.is_dir() or package.name.startswith("__"):
            continue
        for path in python_files(package.relative_to(ROOT)):
            for name in imported_names(path):
                parts = name.split(".")
                if parts[0] == "modules" and len(parts) > 1 and parts[1] != package.name:
                    offenders.append(f"{path.relative_to(ROOT)} imports {name}")
    assert offenders == []
