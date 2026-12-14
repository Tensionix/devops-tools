"""Every operation of the manifest has its place in the window, or is named as set aside.

    runtime\\python.exe -m pytest -q tests\\test_window_layout.py

config/window_layout.yaml is checked against config/tool_manifest.yaml by the words of
system_core/core/window_layout.py (`problems`): an operation that stands nowhere and is not in `folders`,
`pending` or `retired`, a name the manifest does not have, an operation that stands twice, a section
without its line or with fewer than two pages, a page without cards, a field set away that is not one of
the whole window.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from system_core.core import operation_model, window_layout  # noqa: E402
from system_core.core.manifest import load_manifest  # noqa: E402


def test_layout_has_no_problems() -> None:
    manifest = load_manifest(ROOT / "config" / "tool_manifest.yaml")
    layout = window_layout.load(ROOT / "config")
    assert window_layout.problems(layout, manifest) == []


def test_system_manager_exposes_windows_operations() -> None:
    manifest = load_manifest(ROOT / "config" / "tool_manifest.yaml")
    layout = window_layout.load(ROOT / "config")
    assert [section["id"] for section in layout["sections"]] == ["network", "drivers", "defaults", "transfer", "system"]
    transfer = next(section for section in layout["sections"] if section["id"] == "transfer")
    assert "ai" not in {page["id"] for page in transfer["pages"]}
    assert not any(node.id.startswith(("wsl_", "virtualization_", "ai_backup", "codex_nuke", "python_nuke"))
                   for node in operation_model.all_nodes(manifest))


def test_developer_operations_are_not_shipped() -> None:
    from system_core.services import devops_tools
    for name in ("integrated_nuke_tool", "python_nuke", "ai_backup", "ai_backup_live_chat_options"):
        assert not hasattr(devops_tools, name)
    for path in ("tools/codex_nuke", "tools/python_nuke", "tools/ai_backup",
                 "cli/launcher_codex_nuke.cmd", "cli/launcher_python_nuke.cmd",
                 "system_core/core/ai_form.py", "system_core/services/ai_transfer.py",
                 "system_core/services/ai_native.py", "system_core/services/ai_catalog.py"):
        assert not (ROOT / path).exists()
