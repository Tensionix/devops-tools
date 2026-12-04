from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from system_core.core.jobs import JobContext
from system_core.core.manifest import Operation, load_manifest
from system_core.core.paths import get_project_paths
from system_core.services import devops_tools as devops


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOOL_ROOT = PROJECT_ROOT / "tools" / "ai_backup"
SCRIPT = TOOL_ROOT / "AI-Backup.ps1"
# The PowerShell of the program, the one the wrappers and the window run the kit with.
PWSH = PROJECT_ROOT / "App" / "AudionPs.exe"
PYTHON = PROJECT_ROOT / "runtime" / "python.exe"

KEEP_CLI = "11111111-1111-1111-1111-111111111111"
SKIP_CLI = "22222222-2222-2222-2222-222222222222"
TERMINAL_CLI = "33333333-3333-3333-3333-333333333333"
CHAT_LIST = "claude_app/claude-code-sessions/account/workspace"


def chat_files(name: str, cli: str) -> list[str]:
    """Bundle paths of one chat: its chat-list entry, transcript and side folder."""
    return [
        f"{CHAT_LIST}/local_{name}.json",
        f"claude/projects/sample/{cli}.jsonl",
        f"claude/projects/sample/{cli}/subagents/agent.jsonl",
    ]


def make_profile(root: Path) -> dict[str, Path]:
    user = root / "user"
    claude = root / "claude-home"
    codex = root / "codex-home"
    sqlite_home = root / "codex-sqlite"
    appdata = root / "appdata"
    for directory in (user, claude, codex, sqlite_home, appdata):
        directory.mkdir(parents=True, exist_ok=True)

    (claude / "projects" / "sample" / "memory").mkdir(parents=True)
    chats = appdata / "Claude" / "claude-code-sessions" / "account" / "workspace"
    chats.mkdir(parents=True)
    for name, cli in (("keep", KEEP_CLI), ("skip", SKIP_CLI)):
        entry = {"title": f"{name} chat", "cliSessionId": cli, "cwd": "E:\\Work", "lastActivityAt": 1790000000000}
        (chats / f"local_{name}.json").write_text(json.dumps(entry), encoding="utf-8")
        (claude / "projects" / "sample" / f"{cli}.jsonl").write_text(f"{name} transcript\n", encoding="utf-8")
        (claude / "projects" / "sample" / cli / "subagents").mkdir(parents=True)
        (claude / "projects" / "sample" / cli / "subagents" / "agent.jsonl").write_text("agent\n", encoding="utf-8")
    (claude / "projects" / "sample" / f"{TERMINAL_CLI}.jsonl").write_text("terminal session\n", encoding="utf-8")
    (appdata / "Claude" / "config.json").write_text('{"app":"not backed up"}\n', encoding="utf-8")

    (claude / "projects" / "sample" / "memory" / "fact.md").write_text("portable fact\n", encoding="utf-8")
    (claude / "projects" / "sample" / "memory" / "second.md").write_text("second fact\n", encoding="utf-8")
    (claude / "projects" / "sample" / "memory" / "MEMORY.md").write_text(
        "- [fact](fact.md)\n- [second](second.md)\n", encoding="utf-8"
    )
    (claude / "settings.json").write_text('{"theme":"dark"}\n', encoding="utf-8")
    (claude / ".credentials.json").write_text('{"secret":"claude"}\n', encoding="utf-8")
    (claude / "sessions").mkdir()
    (claude / "sessions" / "old.jsonl").write_text("session\n", encoding="utf-8")
    (user / ".claude.json").write_text('{"projects":{}}\n', encoding="utf-8")

    (codex / "memories").mkdir()
    (codex / "memories" / "memory_summary.md").write_text("summary\n", encoding="utf-8")
    (codex / "config.toml").write_text('model = "test"\n', encoding="utf-8")
    (codex / "auth.json").write_text('{"secret":"codex"}\n', encoding="utf-8")
    (codex / "installation_id").write_text("machine-specific\n", encoding="utf-8")
    (codex / "plugins" / "cache").mkdir(parents=True)
    (codex / "plugins" / "cache" / "plugin.json").write_text('{"name":"bundled"}\n', encoding="utf-8")
    (codex / "sessions").mkdir()
    (codex / "sessions" / "old.jsonl").write_text("session\n", encoding="utf-8")

    database = sqlite_home / "memories_1.sqlite"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE memory (value TEXT)")
        connection.execute("INSERT INTO memory VALUES ('from-wal')")
        connection.commit()
    with closing(sqlite3.connect(sqlite_home / "goals_1.sqlite")) as connection:
        connection.execute("CREATE TABLE goal (value TEXT)")
        connection.execute("INSERT INTO goal VALUES ('goal')")
        connection.commit()

    return {"user": user, "claude": claude, "codex": codex, "sqlite": sqlite_home, "appdata": appdata}


def tool_env(profile: dict[str, Path]) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "USERPROFILE": str(profile["user"]),
            "CLAUDE_CONFIG_DIR": str(profile["claude"]),
            "CODEX_HOME": str(profile["codex"]),
            "CODEX_SQLITE_HOME": str(profile["sqlite"]),
            "APPDATA": str(profile["appdata"]),
            # No package of the Claude app of Microsoft Store on the stand: the chats of this PC stay out of a test.
            "LOCALAPPDATA": str(profile["user"] / "AppData" / "Local"),
            "AUDION_GUI_PYTHON": str(PYTHON),
            "AUDION_NO_PAUSE": "1",
        }
    )
    return env


def chat_choice(tmp_path: Path, *ids: str) -> list[str]:
    choice = tmp_path / f"chats-{len(list(tmp_path.glob('chats-*.json')))}.json"
    choice.write_text(json.dumps(list(ids)), encoding="utf-8")
    return ["-ChatListFile", str(choice)]


def run_tool(profile: dict[str, Path], mode: str, bundle: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    if not PWSH.is_file() or not PYTHON.is_file():
        pytest.skip("project-local PowerShell/Python runtime is unavailable")
    command = [
        str(PWSH),
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT),
        "-Mode",
        mode,
        "-Path",
        str(bundle),
        *flags,
    ]
    return subprocess.run(command, env=tool_env(profile), text=True, capture_output=True, encoding="utf-8")


def manifest_files(bundle: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    return {entry["path"]: entry for entry in payload["files"]}


def test_essential_export_is_fresh_verified_and_excludes_auth(tmp_path: Path) -> None:
    profile = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"

    live = sqlite3.connect(profile["sqlite"] / "memories_1.sqlite")
    live.execute("PRAGMA wal_autocheckpoint=0")
    live.execute("INSERT INTO memory VALUES ('committed-while-open')")
    live.commit()
    try:
        first = run_tool(profile, "Export", bundle)
    finally:
        live.close()
    assert first.returncode == 0, first.stdout + first.stderr
    files = manifest_files(bundle)
    assert "claude/projects/sample/memory/fact.md" in files
    assert "codex/memories/memory_summary.md" in files
    assert "codex_sqlite/memories_1.sqlite" in files
    assert "claude/.credentials.json" not in files
    assert "codex/auth.json" not in files
    assert "claude/sessions/old.jsonl" not in files
    assert "codex/sessions/old.jsonl" not in files
    assert "codex/installation_id" not in files
    # Essential is what a reinstall needs: no state of the app, no plugins Codex installs itself.
    assert "claude.json" not in files
    assert "codex/plugins/cache/plugin.json" not in files
    # Without a chat list Essential carries no chats, as before.
    assert not any(relative.startswith("claude_app/") for relative in files)
    assert f"claude/projects/sample/{KEEP_CLI}.jsonl" not in files

    for relative, entry in files.items():
        digest = hashlib.sha256((bundle / Path(relative)).read_bytes()).hexdigest()
        assert digest == entry["sha256"]
    with closing(sqlite3.connect(bundle / "codex_sqlite" / "memories_1.sqlite")) as connection:
        assert connection.execute("SELECT value FROM memory ORDER BY rowid").fetchall() == [
            ("from-wal",),
            ("committed-while-open",),
        ]

    stale = bundle / "claude" / "stale.txt"
    stale.write_text("must disappear", encoding="utf-8")
    second = run_tool(profile, "Export", bundle)
    assert second.returncode == 0, second.stdout + second.stderr
    assert not stale.exists()


def test_full_bundle_respects_restore_scope_and_auth_opt_in(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    exported = run_tool(source, "Export", bundle, "-Full", "-IncludeAuth")
    assert exported.returncode == 0, exported.stdout + exported.stderr
    files = manifest_files(bundle)
    assert "claude/sessions/old.jsonl" in files
    assert "codex/sessions/old.jsonl" in files
    assert files["codex/auth.json"]["category"] == "auth"
    # Without a chat list Full carries every chat, terminal sessions too.
    for relative in chat_files("keep", KEEP_CLI) + chat_files("skip", SKIP_CLI) + [f"claude/projects/sample/{TERMINAL_CLI}.jsonl"]:
        assert files[relative]["category"] == "chat"
    assert "claude_app/config.json" not in files

    target = make_profile(tmp_path / "target")
    target_chat = target["appdata"] / "Claude" / "claude-code-sessions" / "account" / "workspace" / "local_keep.json"
    target_chat.unlink()
    (target["claude"] / "settings.json").write_text('{"theme":"target"}\n', encoding="utf-8")
    with closing(sqlite3.connect(target["sqlite"] / "memories_1.sqlite")) as connection:
        connection.execute("UPDATE memory SET value = 'target'")
        connection.commit()
    for path in (
        target["claude"] / "sessions" / "old.jsonl",
        target["codex"] / "sessions" / "old.jsonl",
        target["claude"] / ".credentials.json",
        target["codex"] / "auth.json",
    ):
        path.unlink()

    essential = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps")
    assert essential.returncode == 0, essential.stdout + essential.stderr
    assert not (target["claude"] / "sessions" / "old.jsonl").exists()
    assert not (target["codex"] / "sessions" / "old.jsonl").exists()
    assert not (target["claude"] / ".credentials.json").exists()
    assert not (target["codex"] / "auth.json").exists()
    assert not target_chat.exists()
    assert (target["claude"] / "settings.json").read_text(encoding="utf-8") == '{"theme":"dark"}\n'
    with closing(sqlite3.connect(target["sqlite"] / "memories_1.sqlite")) as connection:
        assert connection.execute("SELECT value FROM memory").fetchone() == ("from-wal",)

    full = run_tool(target, "Import", bundle, "-Full", "-IncludeAuth", "-Yes", "-AllowRunningApps")
    assert full.returncode == 0, full.stdout + full.stderr
    assert (target["claude"] / "sessions" / "old.jsonl").read_text(encoding="utf-8") == "session\n"
    assert (target["codex"] / "sessions" / "old.jsonl").read_text(encoding="utf-8") == "session\n"
    assert (target["claude"] / ".credentials.json").is_file()
    assert (target["codex"] / "auth.json").is_file()
    assert json.loads(target_chat.read_text(encoding="utf-8"))["title"] == "keep chat"


def test_export_carries_only_the_ticked_chats_in_either_mode(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    keep, skip = chat_files("keep", KEEP_CLI), chat_files("skip", SKIP_CLI)
    terminal = f"claude/projects/sample/{TERMINAL_CLI}.jsonl"

    essential = tmp_path / "essential"
    result = run_tool(source, "Export", essential, *chat_choice(tmp_path, "local_keep"))
    assert result.returncode == 0, result.stdout + result.stderr
    files = manifest_files(essential)
    assert all(relative in files for relative in keep)
    assert not any(relative in files for relative in skip)
    assert terminal not in files
    assert "claude/projects/sample/memory/fact.md" in files

    full = tmp_path / "full"
    result = run_tool(source, "Export", full, "-Full", *chat_choice(tmp_path, "local_keep"))
    assert result.returncode == 0, result.stdout + result.stderr
    files = manifest_files(full)
    assert all(relative in files for relative in keep)
    assert not any(relative in files for relative in skip)
    assert terminal in files
    assert "claude/sessions/old.jsonl" in files
    assert "claude.json" in files
    assert "codex/plugins/cache/plugin.json" in files


def test_import_restores_only_the_ticked_chats(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle, "-Full").returncode == 0

    target = make_profile(tmp_path / "target")
    shutil.rmtree(target["appdata"] / "Claude" / "claude-code-sessions")
    for cli in (KEEP_CLI, SKIP_CLI, TERMINAL_CLI):
        (target["claude"] / "projects" / "sample" / f"{cli}.jsonl").unlink()
    (target["appdata"] / "Claude" / "claude-code-sessions" / "account" / "workspace").mkdir(parents=True)

    def restored(relative: str) -> Path:
        if relative.startswith("claude_app/claude-code-sessions/"):
            return target["appdata"] / "Claude" / "claude-code-sessions" / relative.split("/", 2)[2]
        return target["claude"] / relative.split("/", 1)[1]

    essential = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps", *chat_choice(tmp_path, "local_skip"))
    assert essential.returncode == 0, essential.stdout + essential.stderr
    assert all(restored(relative).is_file() for relative in chat_files("skip", SKIP_CLI))
    assert not restored(chat_files("keep", KEEP_CLI)[0]).exists()
    assert not restored(chat_files("keep", KEEP_CLI)[1]).exists()
    assert not (target["claude"] / "projects" / "sample" / f"{TERMINAL_CLI}.jsonl").exists()

    full = run_tool(target, "Import", bundle, "-Full", "-Yes", "-AllowRunningApps", *chat_choice(tmp_path))
    assert full.returncode == 0, full.stdout + full.stderr
    assert not restored(chat_files("keep", KEEP_CLI)[1]).exists()
    # A transcript no chat claims is a terminal session and goes with Full.
    assert (target["claude"] / "projects" / "sample" / f"{TERMINAL_CLI}.jsonl").is_file()


def test_schema_1_bundle_still_restores_chosen_chats(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle, "-Full").returncode == 0
    manifest_path = bundle / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["schema_version"] = 1
    for entry in payload["files"]:
        if entry["category"] == "chat":
            entry["category"] = "full"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    target = make_profile(tmp_path / "target")
    (target["claude"] / "projects" / "sample" / f"{KEEP_CLI}.jsonl").unlink()
    result = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps", *chat_choice(tmp_path, "local_keep"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert (target["claude"] / "projects" / "sample" / f"{KEEP_CLI}.jsonl").read_text(encoding="utf-8") == "keep transcript\n"


def test_chat_list_lands_in_the_only_workspace_of_a_reinstalled_app(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle, *chat_choice(tmp_path, "local_keep")).returncode == 0

    target = make_profile(tmp_path / "target")
    sessions = target["appdata"] / "Claude" / "claude-code-sessions"
    shutil.rmtree(sessions)
    (sessions / "new-account" / "new-workspace").mkdir(parents=True)
    result = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps", *chat_choice(tmp_path, "local_keep"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert (sessions / "new-account" / "new-workspace" / "local_keep.json").is_file()
    assert not (sessions / "account").exists()


def test_corrupt_bundle_is_rejected_before_profile_write(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle).returncode == 0
    (bundle / "claude" / "settings.json").write_text("tampered\n", encoding="utf-8")

    target = make_profile(tmp_path / "target")
    marker = target["claude"] / "settings.json"
    before = marker.read_bytes()
    result = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps")
    assert result.returncode != 0
    assert "SHA-256" in result.stdout + result.stderr or "Размер не совпал" in result.stdout + result.stderr
    assert marker.read_bytes() == before


def test_manifest_cannot_relabel_auth_as_essential(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle, "-IncludeAuth").returncode == 0
    manifest_path = bundle / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    auth = next(entry for entry in payload["files"] if entry["path"] == "codex/auth.json")
    auth["category"] = "essential"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    target = make_profile(tmp_path / "target")
    before = (target["codex"] / "auth.json").read_bytes()
    result = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps")
    assert result.returncode != 0
    assert "manifest" in result.stdout + result.stderr
    assert (target["codex"] / "auth.json").read_bytes() == before


def test_bundle_cannot_overlap_a_live_profile(tmp_path: Path) -> None:
    profile = make_profile(tmp_path / "profile")
    inside = run_tool(profile, "Export", profile["codex"] / "backup")
    assert inside.returncode != 0
    assert "пересекаться" in (inside.stdout + inside.stderr)
    assert not (profile["codex"] / "backup").exists()

    parent = run_tool(profile, "Export", profile["codex"].parent)
    assert parent.returncode != 0
    assert "пересекаться" in (parent.stdout + parent.stderr)


def test_foreign_absolute_paths_require_explicit_permission(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    (source["codex"] / "config.toml").write_text('model = "test"\nnotes = "X:\\\\OldPC\\\\notes"\n', encoding="utf-8")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle).returncode == 0

    target = make_profile(tmp_path / "target")
    blocked = run_tool(target, "Import", bundle, "-Yes", "-AllowRunningApps")
    assert blocked.returncode != 0
    assert "-AllowForeignPaths" in blocked.stdout + blocked.stderr

    preview = run_tool(target, "Import", bundle, "-DryRun")
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert "Dry run" in preview.stdout
    assert "OldPC" not in (target["codex"] / "config.toml").read_text(encoding="utf-8")


def test_claude_merge_preserves_conflicts_until_overwrite_is_explicit(tmp_path: Path) -> None:
    source = make_profile(tmp_path / "source")
    bundle = tmp_path / "bundle"
    assert run_tool(source, "Export", bundle).returncode == 0

    target = make_profile(tmp_path / "target")
    memory = target["claude"] / "projects" / "sample" / "memory"
    (memory / "fact.md").write_text("local fact\n", encoding="utf-8")
    (memory / "second.md").unlink()

    merged = run_tool(target, "Merge", bundle, "-AllowRunningApps")
    assert merged.returncode == 0, merged.stdout + merged.stderr
    assert (memory / "fact.md").read_text(encoding="utf-8") == "local fact\n"
    assert (memory / "second.md").read_text(encoding="utf-8") == "second fact\n"

    overwritten = run_tool(target, "Merge", bundle, "-Overwrite", "-AllowRunningApps")
    assert overwritten.returncode == 0, overwritten.stdout + overwritten.stderr
    assert (memory / "fact.md").read_text(encoding="utf-8") == "portable fact\n"


@pytest.fixture
def service_project(tmp_path: Path) -> Path:
    for name in ("config", "input", "output", "logs", "report"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "tools" / "ai_backup").mkdir(parents=True)
    return tmp_path


def run_service(project: Path, monkeypatch: pytest.MonkeyPatch, **parameters: Any) -> dict[str, Any]:
    recorded: dict[str, Any] = {}

    def fake_run_ps1(context, script, parameters=None, **kwargs):
        recorded.update(parameters or {})

    monkeypatch.setattr(devops, "run_ps1", fake_run_ps1)
    operation = Operation(
        id="ai_backup_probe",
        title="AI backup probe",
        description="",
        service="system_core.services.devops_tools:ai_backup",
        parameters=parameters,
    )
    context = JobContext(
        paths=get_project_paths(project),
        operation=operation,
        log_file=project / "logs" / "probe.log",
        report_dir=project / "report",
    )
    devops.ai_backup(context)
    return recorded


def test_gui_service_maps_the_same_restore_controls_as_cli(service_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parameters = run_service(
        service_project,
        monkeypatch,
        mode="import",
        essentials=False,
        include_auth=True,
        dry_run=True,
        allow_foreign_paths=True,
        allow_legacy=True,
    )
    assert parameters == {
        "Mode": "Import",
        "Path": str(service_project / "input"),
        "Full": True,
        "IncludeAuth": True,
        "DryRun": True,
        "AllowForeignPaths": True,
        "AllowLegacy": True,
        "Yes": True,
    }


def test_gui_service_hands_the_ticked_chats_over_as_a_file(service_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parameters = run_service(service_project, monkeypatch, mode="export", export_chats=["local_a", "", "local_b"])
    chosen = Path(parameters["ChatListFile"])
    assert json.loads(chosen.read_text(encoding="utf-8")) == ["local_a", "local_b"]

    parameters = run_service(service_project, monkeypatch, mode="import", import_chats=[])
    assert json.loads(Path(parameters["ChatListFile"]).read_text(encoding="utf-8")) == []

    parameters = run_service(service_project, monkeypatch, mode="merge", import_chats=["local_a"])
    assert "ChatListFile" not in parameters


def test_chat_options_show_real_titles_grouped_by_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = make_profile(tmp_path / "live")
    monkeypatch.setenv("APPDATA", str(profile["appdata"]))
    monkeypatch.setenv("LOCALAPPDATA", str(profile["user"] / "AppData" / "Local"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(profile["claude"]))
    options = devops.ai_backup_live_chat_options()
    assert {option["value"] for option in options} == {"local_keep", "local_skip"}
    keep = next(option for option in options if option["value"] == "local_keep")
    assert keep["label"].startswith("keep chat · ")
    assert keep["group"] == "E:\\Work"
    assert keep["default"] is True
    assert "E:\\Work" in keep["hint"]

    project = tmp_path / "project"
    bundle_chats = project / "input" / "claude_app" / "claude-code-sessions" / "a" / "w"
    bundle_chats.mkdir(parents=True)
    (bundle_chats / "local_old.json").write_text(json.dumps({"title": "old chat", "cliSessionId": KEEP_CLI}), encoding="utf-8")
    (project / "input" / "manifest.json").write_text(
        json.dumps({"files": [{"path": f"claude/projects/x/{KEEP_CLI}.jsonl", "size": 3 * 1048576}]}), encoding="utf-8"
    )
    options = devops.ai_backup_bundle_chat_options(project)
    assert [option["label"] for option in options] == ["old chat"]
    assert "3.0 MB" in options[0]["hint"]

    (project / "input" / "manifest.json").unlink()
    shutil.rmtree(project / "input" / "claude_app")
    assert devops.ai_backup_bundle_chat_options(project)[0]["value"] == ""


def test_chat_list_is_found_in_the_package_of_the_store_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The Claude app of Microsoft Store may keep its chats only inside its package; %APPDATA%\\Claude has none.
    local = tmp_path / "Local"
    sessions = local / "Packages" / "Claude_pzs8sxrjxfjjc" / "LocalCache" / "Roaming" / "Claude" / "claude-code-sessions" / "a" / "w"
    sessions.mkdir(parents=True)
    (sessions / "local_store.json").write_text(json.dumps({"title": "store chat"}), encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert devops.claude_app_sessions_root() == sessions.parents[1]
    assert [option["value"] for option in devops.ai_backup_live_chat_options()] == ["local_store"]

    # Nothing anywhere: the empty list says where it looked.
    shutil.rmtree(local / "Packages")
    options = devops.ai_backup_live_chat_options()
    assert options[0]["value"] == "" and str(tmp_path / "Roaming") in options[0]["label_ru"]


def test_gui_service_rejects_unknown_mode(service_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="Unknown AI Backup mode"):
        run_service(service_project, monkeypatch, mode="guess")


def test_manifest_scopes_fields_to_the_relevant_operation() -> None:
    manifest = load_manifest(PROJECT_ROOT / "tests/fixtures/legacy_ai_manifest.yaml")

    def walk(nodes):
        for node in nodes:
            yield node
            yield from walk(node.children)

    nodes = {node.id: node for node in walk(manifest.operation_groups)}
    export_fields = {field["id"] for field in nodes["ai_backup_export"].fields}
    import_fields = {field["id"] for field in nodes["ai_backup_import"].fields}
    merge_fields = {field["id"] for field in nodes["ai_backup_merge"].fields}
    assert export_fields == {"essentials", "include_auth", "export_chats"}
    assert import_fields == {"essentials", "include_auth", "dry_run", "import_chats", "allow_foreign_paths", "allow_legacy"}
    assert merge_fields == {"overwrite", "dry_run", "allow_legacy"}


def test_wrappers_use_project_powershell_and_propagate_exit_code() -> None:
    for name in ("backup.cmd", "restore.cmd", "merge.cmd"):
        text = (TOOL_ROOT / "wrappers" / name).read_text(encoding="utf-8")
        assert "%PROJECT%\\App\\AudionPs.exe" in text
        assert "system_core\\powershell" not in text
        assert "S:\\Audion" not in text
        assert "E:\\Audion" not in text
        assert "exit /b %EXIT_CODE%" in text


@pytest.mark.skipif(sys.platform != "win32", reason="CMD wrapper is Windows-only")
def test_backup_wrapper_returns_the_script_failure(tmp_path: Path) -> None:
    env = os.environ.copy()
    env.update(
        {
            "USERPROFILE": str(tmp_path / "user"),
            "CLAUDE_CONFIG_DIR": str(tmp_path / "missing-claude"),
            "CODEX_HOME": str(tmp_path / "missing-codex"),
            "CODEX_SQLITE_HOME": str(tmp_path / "missing-sqlite"),
            "AUDION_NO_PAUSE": "1",
        }
    )
    wrapper = TOOL_ROOT / "wrappers" / "backup.cmd"
    command = subprocess.list2cmdline([str(wrapper), "-Path", str(tmp_path / "bundle")])
    result = subprocess.run(["cmd.exe", "/d", "/s", "/c", command], env=env, capture_output=True)
    assert result.returncode != 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell is Windows-only")
def test_script_parses_in_windows_powershell_51() -> None:
    executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    command = (
        "$null=$tokens=$errors=$null;"
        f"[System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}',[ref]$tokens,[ref]$errors)|Out-Null;"
        "if($errors.Count){$errors|ForEach-Object{$_.ToString()};exit 1}"
    )
    result = subprocess.run([str(executable), "-NoProfile", "-Command", command], capture_output=True)
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    assert result.returncode == 0, output
