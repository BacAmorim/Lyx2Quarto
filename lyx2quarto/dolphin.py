"""Backwards-compatible wrapper around KDE Dolphin service menu helpers."""

from __future__ import annotations

from pathlib import Path

from .integrations import (
    KDE_SERVICE_FILENAME,
    default_kde_service_dir,
    install_menu,
    render_kde_desktop_entry,
    resolve_cli_command,
    uninstall_menu,
)


DEFAULT_SERVICE_FILENAME = KDE_SERVICE_FILENAME


def default_repo_service_path() -> Path:
    """Return the default in-repo path for the generated Dolphin .desktop file."""
    return Path(__file__).resolve().parent.parent / "dolphin" / DEFAULT_SERVICE_FILENAME


def default_kde_install_path() -> Path:
    """Return the KDE user ServiceMenu installation path."""
    return default_kde_service_dir() / DEFAULT_SERVICE_FILENAME


def render_desktop_entry(cli_entrypoint: Path | None = None) -> str:
    """Render the KDE Dolphin ServiceMenu .desktop file contents."""
    return render_kde_desktop_entry(resolve_cli_command(cli_entrypoint))


def generate_dolphin_service(
    target_path: Path | None = None,
    cli_entrypoint: Path | None = None,
) -> Path:
    """Write the Dolphin ServiceMenu .desktop file and mark it 0755 executable."""
    out_path = (target_path or default_repo_service_path()).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_desktop_entry(cli_entrypoint), encoding="utf-8")
    out_path.chmod(0o755)
    return out_path


def install_dolphin_service(
    source_path: Path | None = None,
    cli_entrypoint: Path | None = None,
) -> Path:
    """Install the Dolphin ServiceMenu into the user's KDE servicemenus folder."""
    if source_path is not None:
        dst = default_kde_install_path()
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(source_path.read_text(encoding="utf-8"), encoding="utf-8")
        dst.chmod(0o755)
        return dst
    _, paths = install_menu("kde", cli_entrypoint=cli_entrypoint)
    return paths[0]


def uninstall_dolphin_service() -> list[Path]:
    """Remove the installed Dolphin ServiceMenu file(s)."""
    _, removed = uninstall_menu("kde")
    return removed
