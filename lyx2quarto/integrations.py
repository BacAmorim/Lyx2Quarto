"""Cross-platform right-click file-manager integrations (KDE Dolphin, GNOME Nautilus, macOS Finder)."""

from __future__ import annotations

import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import uuid


KDE_SERVICE_FILENAME = "lyx2quarto.desktop"
GNOME_SUBDIR_NAME = "LyX to Quarto"
MACOS_CONVERT_WORKFLOW = "LyX to Quarto - Convert to HTML.workflow"
MACOS_PUBLISH_WORKFLOW = "LyX to Quarto - Convert and Publish to Quarto Pub.workflow"


def resolve_cli_command(cli_entrypoint: Path | None = None) -> str:
    """Return the CLI executable path: prefer installed `lyx2quarto` on PATH, else repo script."""
    if cli_entrypoint is not None:
        return str(cli_entrypoint.expanduser().resolve())
    installed = shutil.which("lyx2quarto")
    if installed:
        return str(Path(installed).resolve())
    return str((Path(__file__).resolve().parent.parent / "lyx2quarto.py").resolve())


def detect_desktop() -> str:
    """Detect the user's desktop / OS target: 'macos', 'kde', 'gnome', or 'unknown'."""
    if sys.platform == "darwin":
        return "macos"
    desktop = " ".join(
        [
            os.environ.get("XDG_CURRENT_DESKTOP", ""),
            os.environ.get("DESKTOP_SESSION", ""),
        ]
    ).lower()
    if "kde" in desktop or "plasma" in desktop:
        return "kde"
    if "gnome" in desktop or "ubuntu" in desktop or "unity" in desktop:
        return "gnome"
    if shutil.which("dolphin"):
        return "kde"
    if shutil.which("nautilus"):
        return "gnome"
    return "unknown"


# ---------------------------------------------------------------------------
# KDE Dolphin
# ---------------------------------------------------------------------------


def default_kde_service_dir() -> Path:
    """Return the KDE ServiceMenus directory (Plasma 6 or Plasma 5)."""
    if os.environ.get("KDE_SESSION_VERSION") == "5":
        return Path.home() / ".local" / "share" / "kservices5" / "ServiceMenus"
    return Path.home() / ".local" / "share" / "kio" / "servicemenus"


def render_kde_desktop_entry(cli_cmd: str) -> str:
    """Render the KDE Dolphin ServiceMenu .desktop file contents."""
    exe = f'"{cli_cmd}"' if any(ch.isspace() for ch in cli_cmd) else cli_cmd
    return (
        "[Desktop Entry]\n"
        "Type=Service\n"
        "X-KDE-ServiceTypes=KonqPopupMenu/Plugin\n"
        "MimeType=application/x-lyx;\n"
        "Actions=ConvertToHTML;PublishToQuartoPub;\n"
        "X-KDE-Priority=TopLevel\n"
        "\n"
        "[Desktop Action ConvertToHTML]\n"
        "Name=LyX to Quarto: Convert to HTML\n"
        "Icon=text-html\n"
        f"Exec={exe} --notify %f\n"
        "\n"
        "[Desktop Action PublishToQuartoPub]\n"
        "Name=LyX to Quarto: Convert & Publish to Quarto Pub\n"
        "Icon=internet-web-browser\n"
        f"Exec=konsole -e {exe} --publish --pause %f\n"
    )


def _refresh_kde_cache() -> None:
    for cmd in ("kbuildsycoca6", "kbuildsycoca5"):
        if shutil.which(cmd):
            subprocess.run([cmd], capture_output=True, check=False)
            break


def _install_kde(base_dir: Path | None, cli_cmd: str) -> list[Path]:
    target_dir = (base_dir.expanduser().resolve() if base_dir else default_kde_service_dir())
    target_dir.mkdir(parents=True, exist_ok=True)
    dst = target_dir / KDE_SERVICE_FILENAME
    dst.write_text(render_kde_desktop_entry(cli_cmd), encoding="utf-8")
    dst.chmod(0o755)
    if base_dir is None:
        _refresh_kde_cache()
    return [dst]


def _uninstall_kde(base_dir: Path | None) -> list[Path]:
    dirs = (
        [base_dir.expanduser().resolve()]
        if base_dir is not None
        else [
            Path.home() / ".local" / "share" / "kio" / "servicemenus",
            Path.home() / ".local" / "share" / "kservices5" / "ServiceMenus",
        ]
    )
    removed: list[Path] = []
    for d in dirs:
        candidate = d / KDE_SERVICE_FILENAME
        if candidate.exists():
            candidate.unlink()
            removed.append(candidate)
    if base_dir is None and removed:
        _refresh_kde_cache()
    return removed


# ---------------------------------------------------------------------------
# GNOME Nautilus Scripts
# ---------------------------------------------------------------------------


def default_gnome_scripts_dir() -> Path:
    """Return the Nautilus user scripts directory."""
    return Path.home() / ".local" / "share" / "nautilus" / "scripts"


def _render_gnome_convert_script(cli_cmd: str) -> str:
    quoted_cli = shlex.quote(cli_cmd)
    return (
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"\n\n'
        "_show_err() {\n"
        "  if command -v zenity >/dev/null 2>&1; then\n"
        '    zenity --error --title="LyX to Quarto" --text="$1" 2>/dev/null || true\n'
        "  elif command -v notify-send >/dev/null 2>&1; then\n"
        '    notify-send -u critical "LyX to Quarto" "$1" || true\n'
        "  fi\n"
        "}\n\n"
        'files=()\n'
        'if [ "$#" -gt 0 ]; then\n'
        '  files=("$@")\n'
        'elif [ -n "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS:-}" ]; then\n'
        '  while IFS= read -r line; do\n'
        '    [ -n "$line" ] && files+=("$line")\n'
        '  done <<< "$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS"\n'
        "fi\n\n"
        "found=0\n"
        'for f in "${files[@]}"; do\n'
        '  case "$f" in\n'
        "    *.lyx|*.LYX)\n"
        "      found=1\n"
        f'      {quoted_cli} --notify "$f"\n'
        "      ;;\n"
        "  esac\n"
        "done\n\n"
        'if [ "$found" -eq 0 ]; then\n'
        '  _show_err "Please select a .lyx file."\n'
        "  exit 1\n"
        "fi\n"
    )


def _render_gnome_publish_script(cli_cmd: str) -> str:
    quoted_cli = shlex.quote(cli_cmd)
    return (
        "#!/usr/bin/env bash\n"
        "set -u\n"
        'export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"\n\n'
        "_show_err() {\n"
        "  if command -v zenity >/dev/null 2>&1; then\n"
        '    zenity --error --title="LyX to Quarto" --text="$1" 2>/dev/null || true\n'
        "  elif command -v notify-send >/dev/null 2>&1; then\n"
        '    notify-send -u critical "LyX to Quarto" "$1" || true\n'
        "  fi\n"
        "}\n\n"
        "_run_in_terminal() {\n"
        '  local target="$1"\n'
        "  if command -v kgx >/dev/null 2>&1; then\n"
        f'    kgx -e {quoted_cli} --publish --pause "$target"\n'
        "  elif command -v ptyxis >/dev/null 2>&1; then\n"
        f'    ptyxis -- {quoted_cli} --publish --pause "$target"\n'
        "  elif command -v gnome-terminal >/dev/null 2>&1; then\n"
        f'    gnome-terminal -- {quoted_cli} --publish --pause "$target"\n'
        "  elif command -v x-terminal-emulator >/dev/null 2>&1; then\n"
        f'    x-terminal-emulator -e {quoted_cli} --publish --pause "$target"\n'
        "  elif command -v konsole >/dev/null 2>&1; then\n"
        f'    konsole -e {quoted_cli} --publish --pause "$target"\n'
        "  else\n"
        '    _show_err "No supported terminal emulator found (tried kgx, ptyxis, gnome-terminal, x-terminal-emulator, konsole)."\n'
        "    return 1\n"
        "  fi\n"
        "}\n\n"
        'files=()\n'
        'if [ "$#" -gt 0 ]; then\n'
        '  files=("$@")\n'
        'elif [ -n "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS:-}" ]; then\n'
        '  while IFS= read -r line; do\n'
        '    [ -n "$line" ] && files+=("$line")\n'
        '  done <<< "$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS"\n'
        "fi\n\n"
        "found=0\n"
        'for f in "${files[@]}"; do\n'
        '  case "$f" in\n'
        "    *.lyx|*.LYX)\n"
        "      found=1\n"
        '      _run_in_terminal "$f"\n'
        "      ;;\n"
        "  esac\n"
        "done\n\n"
        'if [ "$found" -eq 0 ]; then\n'
        '  _show_err "Please select a .lyx file."\n'
        "  exit 1\n"
        "fi\n"
    )


def _install_gnome(base_dir: Path | None, cli_cmd: str) -> list[Path]:
    root = base_dir.expanduser().resolve() if base_dir else default_gnome_scripts_dir()
    menu_dir = root / GNOME_SUBDIR_NAME
    menu_dir.mkdir(parents=True, exist_ok=True)

    convert_script = menu_dir / "Convert to HTML"
    convert_script.write_text(_render_gnome_convert_script(cli_cmd), encoding="utf-8")
    convert_script.chmod(0o755)

    publish_script = menu_dir / "Convert & Publish to Quarto Pub"
    publish_script.write_text(_render_gnome_publish_script(cli_cmd), encoding="utf-8")
    publish_script.chmod(0o755)

    return [convert_script, publish_script]


def _uninstall_gnome(base_dir: Path | None) -> list[Path]:
    root = base_dir.expanduser().resolve() if base_dir else default_gnome_scripts_dir()
    menu_dir = root / GNOME_SUBDIR_NAME
    if menu_dir.exists():
        shutil.rmtree(menu_dir)
        return [menu_dir]
    return []


# ---------------------------------------------------------------------------
# macOS Finder Quick Actions (.workflow)
# ---------------------------------------------------------------------------


def default_macos_services_dir() -> Path:
    """Return the macOS user Services / Quick Actions directory."""
    return Path.home() / "Library" / "Services"


def _build_macos_info_plist(menu_title: str) -> bytes:
    payload = {
        "NSServices": [
            {
                "NSBackgroundColorName": "background",
                "NSIconName": "NSActionTemplate",
                "NSMenuItem": {"default": menu_title},
                "NSMessage": "runWorkflowAsService",
                "NSPortName": "Automator",
                "NSRequiredContext": {
                    "NSApplicationIdentifier": "com.apple.finder",
                },
                "NSSendFileTypes": ["public.item"],
            }
        ]
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=True)


def _build_macos_document_wflow(shell_script: str) -> bytes:
    action_uuid = str(uuid.uuid4()).upper()
    input_uuid = str(uuid.uuid4()).upper()
    output_uuid = str(uuid.uuid4()).upper()
    payload = {
        "AMApplicationBuild": "523",
        "AMApplicationVersion": "2.10",
        "AMDocumentVersion": "2",
        "actions": [
            {
                "action": {
                    "AMAccepts": {
                        "Container": "List",
                        "Optional": True,
                        "Types": ["com.apple.cocoa.string"],
                    },
                    "AMActionVersion": "2.0.3",
                    "AMApplication": ["Automator"],
                    "AMParameterProperties": {
                        "COMMAND_STRING": {},
                        "CheckedForUserDefaultShell": {},
                        "inputMethod": {},
                        "shell": {},
                        "source": {},
                    },
                    "AMProvides": {
                        "Container": "List",
                        "Types": ["com.apple.cocoa.string"],
                    },
                    "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
                    "ActionName": "Run Shell Script",
                    "ActionParameters": {
                        "COMMAND_STRING": shell_script,
                        "CheckedForUserDefaultShell": True,
                        "inputMethod": 1,
                        "shell": "/bin/zsh",
                        "source": "",
                    },
                    "BundleIdentifier": "com.apple.RunShellScript",
                    "CFBundleVersion": "2.0.3",
                    "CanShowSelectedItemsWhenRun": False,
                    "CanShowWhenRun": True,
                    "Category": ["AMCategoryUtilities"],
                    "Class Name": "RunShellScriptAction",
                    "InputUUID": input_uuid,
                    "Keywords": ["Shell", "Script", "Command", "Run", "Unix"],
                    "OutputUUID": output_uuid,
                    "UUID": action_uuid,
                    "UnlocalizedApplications": ["Automator"],
                    "arguments": {
                        "0": {
                            "default value": 1,
                            "name": "inputMethod",
                            "required": "0",
                            "type": "0",
                            "uuid": "0",
                        },
                        "1": {
                            "default value": "",
                            "name": "source",
                            "required": "0",
                            "type": "0",
                            "uuid": "1",
                        },
                        "2": {
                            "default value": False,
                            "name": "CheckedForUserDefaultShell",
                            "required": "0",
                            "type": "0",
                            "uuid": "2",
                        },
                        "3": {
                            "default value": "",
                            "name": "COMMAND_STRING",
                            "required": "0",
                            "type": "0",
                            "uuid": "3",
                        },
                        "4": {
                            "default value": "/bin/zsh",
                            "name": "shell",
                            "required": "0",
                            "type": "0",
                            "uuid": "4",
                        },
                    },
                    "isViewVisible": 1,
                    "location": "309.000000:305.000000",
                    "nibPath": "/System/Library/Automator/Run Shell Script.action/Contents/Resources/Base.lproj/main.nib",
                },
                "isViewVisible": 1,
            }
        ],
        "connectors": {},
        "workflowMetaData": {
            "applicationBundleID": "com.apple.finder",
            "applicationBundleIDsByPath": {
                "/System/Library/CoreServices/Finder.app": "com.apple.finder"
            },
            "applicationPath": "/System/Library/CoreServices/Finder.app",
            "applicationPaths": ["/System/Library/CoreServices/Finder.app"],
            "inputTypeIdentifier": "com.apple.Automator.fileSystemObject",
            "outputTypeIdentifier": "com.apple.Automator.nothing",
            "presentationMode": 15,
            "processesInput": 0,
            "serviceApplicationBundleID": "com.apple.finder",
            "serviceApplicationPath": "/System/Library/CoreServices/Finder.app",
            "serviceInputTypeIdentifier": "com.apple.Automator.fileSystemObject",
            "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
            "serviceProcessesInput": 0,
            "systemImageName": "NSActionTemplate",
            "useAutomaticInputType": 0,
            "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
        },
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=True)


def _render_macos_convert_script(cli_cmd: str) -> str:
    quoted_cli = shlex.quote(cli_cmd)
    return (
        'export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/LyX.app/Contents/MacOS:$HOME/.local/bin:$PATH"\n'
        "found=0\n"
        'for f in "$@"; do\n'
        '  case "$f" in\n'
        "    *.lyx|*.LYX)\n"
        "      found=1\n"
        f'      {quoted_cli} --notify "$f"\n'
        "      ;;\n"
        "  esac\n"
        "done\n"
        'if [ "$found" -eq 0 ]; then\n'
        '  osascript -e \'display alert "LyX to Quarto" message "Please select a .lyx file." as warning\'\n'
        "  exit 1\n"
        "fi\n"
    )


def _render_macos_publish_script(cli_cmd: str) -> str:
    quoted_cli = shlex.quote(cli_cmd)
    return (
        'export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/LyX.app/Contents/MacOS:$HOME/.local/bin:$PATH"\n'
        "found=0\n"
        'for f in "$@"; do\n'
        '  case "$f" in\n'
        "    *.lyx|*.LYX)\n"
        "      found=1\n"
        '      q_file=$(printf \'%q\' "$f")\n'
        f'      cmd="export PATH=\\"/opt/homebrew/bin:/usr/local/bin:/Applications/LyX.app/Contents/MacOS:$HOME/.local/bin:\\$PATH\\"; {quoted_cli} --publish --pause $q_file"\n'
        "      osascript -e 'on run argv' -e 'tell application \"Terminal\"' -e 'activate' -e 'do script (item 1 of argv)' -e 'end tell' -e 'end run' \"$cmd\"\n"
        "      ;;\n"
        "  esac\n"
        "done\n"
        'if [ "$found" -eq 0 ]; then\n'
        '  osascript -e \'display alert "LyX to Quarto" message "Please select a .lyx file." as warning\'\n'
        "  exit 1\n"
        "fi\n"
    )


def _write_macos_workflow(
    services_dir: Path,
    bundle_name: str,
    menu_title: str,
    shell_script: str,
) -> Path:
    bundle = services_dir / bundle_name
    contents = bundle / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    (contents / "Info.plist").write_bytes(_build_macos_info_plist(menu_title))
    (contents / "document.wflow").write_bytes(_build_macos_document_wflow(shell_script))
    return bundle


def _install_macos(base_dir: Path | None, cli_cmd: str) -> list[Path]:
    services_dir = base_dir.expanduser().resolve() if base_dir else default_macos_services_dir()
    b1 = _write_macos_workflow(
        services_dir,
        MACOS_CONVERT_WORKFLOW,
        "LyX to Quarto: Convert to HTML",
        _render_macos_convert_script(cli_cmd),
    )
    b2 = _write_macos_workflow(
        services_dir,
        MACOS_PUBLISH_WORKFLOW,
        "LyX to Quarto: Convert & Publish to Quarto Pub",
        _render_macos_publish_script(cli_cmd),
    )
    if base_dir is None and shutil.which("pbs"):
        subprocess.run(["pbs", "-update"], capture_output=True, check=False)
    return [b1, b2]


def _uninstall_macos(base_dir: Path | None) -> list[Path]:
    services_dir = base_dir.expanduser().resolve() if base_dir else default_macos_services_dir()
    removed: list[Path] = []
    for name in (MACOS_CONVERT_WORKFLOW, MACOS_PUBLISH_WORKFLOW):
        bundle = services_dir / name
        if bundle.exists():
            shutil.rmtree(bundle)
            removed.append(bundle)
    if base_dir is None and removed and shutil.which("pbs"):
        subprocess.run(["pbs", "-update"], capture_output=True, check=False)
    return removed


# ---------------------------------------------------------------------------
# Unified public entrypoints
# ---------------------------------------------------------------------------


def _resolve_target(target: str) -> str:
    if target == "auto":
        detected = detect_desktop()
        if detected == "unknown":
            raise RuntimeError(
                "Could not auto-detect desktop environment. "
                "Please specify --install-menu kde, gnome, or macos."
            )
        return detected
    if target not in ("kde", "gnome", "macos"):
        raise ValueError(f"Unsupported menu target: {target}")
    return target


def install_menu(
    target: str = "auto",
    *,
    base_dir: Path | None = None,
    cli_entrypoint: Path | None = None,
) -> tuple[str, list[Path]]:
    """Install the right-click file-manager menu for KDE, GNOME, or macOS."""
    resolved = _resolve_target(target)
    cli_cmd = resolve_cli_command(cli_entrypoint)
    if resolved == "kde":
        return resolved, _install_kde(base_dir, cli_cmd)
    if resolved == "gnome":
        return resolved, _install_gnome(base_dir, cli_cmd)
    return resolved, _install_macos(base_dir, cli_cmd)


def uninstall_menu(
    target: str = "auto",
    *,
    base_dir: Path | None = None,
) -> tuple[str, list[Path]]:
    """Remove the right-click file-manager menu for KDE, GNOME, or macOS."""
    resolved = _resolve_target(target)
    if resolved == "kde":
        return resolved, _uninstall_kde(base_dir)
    if resolved == "gnome":
        return resolved, _uninstall_gnome(base_dir)
    return resolved, _uninstall_macos(base_dir)
