"""Command-line interface for Lyx2Quarto."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from .dolphin import (
    generate_dolphin_service,
    install_dolphin_service,
    uninstall_dolphin_service,
)
from .integrations import detect_desktop, install_menu, resolve_cli_command, uninstall_menu
from .pipeline import ConversionOptions, PipelineError, convert_lyx, find_tool


def _notify_success(html_path: Path) -> None:
    if sys.platform == "darwin" and shutil.which("osascript"):
        subprocess.run(
            [
                "osascript",
                "-e",
                "on run argv",
                "-e",
                'display notification ("Converted: " & (item 1 of argv)) with title "LyX to Quarto"',
                "-e",
                "end run",
                html_path.name,
            ],
            check=False,
        )
        return
    if shutil.which("notify-send"):
        subprocess.run(
            [
                "notify-send",
                "LyX to Quarto",
                f"Converted successfully:\n{html_path.name}",
            ],
            check=False,
        )


def _notify_error(message: str) -> None:
    if sys.platform == "darwin" and shutil.which("osascript"):
        subprocess.run(
            [
                "osascript",
                "-e",
                "on run argv",
                "-e",
                'display alert "LyX to Quarto Error" message (item 1 of argv) as critical',
                "-e",
                "end run",
                message,
            ],
            check=False,
        )
        return
    if shutil.which("kdialog"):
        subprocess.run(
            ["kdialog", "--title", "LyX to Quarto Error", "--error", message],
            check=False,
        )
    elif shutil.which("zenity"):
        subprocess.run(
            ["zenity", "--error", "--title=LyX to Quarto Error", f"--text={message}"],
            check=False,
        )
    elif shutil.which("notify-send"):
        subprocess.run(
            ["notify-send", "-u", "critical", "LyX to Quarto Error", message],
            check=False,
        )


def _run_check() -> int:
    """Check required and optional external tools and report desktop integration status."""
    required = ("lyx", "pandoc", "quarto")
    optional = ("pdftocairo",)
    missing_required: list[str] = []

    print(f"Python:   {sys.version.split()[0]} ({sys.executable})")
    print(f"CLI:      {resolve_cli_command()}")
    print(f"Desktop:  {detect_desktop()}")

    for tool in required:
        found = find_tool(tool)
        if found:
            print(f"[OK]      {tool}: {found}")
        else:
            print(f"[MISSING] {tool} (required)")
            missing_required.append(tool)

    for tool in optional:
        found = find_tool(tool)
        if found:
            print(f"[OK]      {tool}: {found}")
        else:
            print(f"[WARN]    {tool} (optional: needed to convert PDF figures to SVG)")

    if missing_required:
        print(
            "\nMissing required tools: " + ", ".join(missing_required),
            file=sys.stderr,
        )
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lyx2quarto",
        description="Convert a .lyx document to Quarto HTML via LaTeX and Pandoc.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        help="Path to the input .lyx file.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output .html file path (or directory).",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="Directory to export intermediate (.tex, .cleaned.tex, .qmd) and HTML files.",
    )
    parser.add_argument(
        "--stem",
        type=str,
        default=None,
        help="Override output base filename stem.",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep intermediate files in <input_dir>/<stem>_lyx2quarto/.",
    )
    parser.add_argument(
        "--math-method",
        choices=("mathjax", "katex"),
        default="mathjax",
        help="Math rendering engine for Quarto HTML (default: mathjax).",
    )
    embed_group = parser.add_mutually_exclusive_group()
    embed_group.add_argument(
        "--embed",
        dest="embed_resources",
        action="store_true",
        default=None,
        help="Produce a self-contained single-file HTML (default for local builds).",
    )
    embed_group.add_argument(
        "--no-embed",
        dest="embed_resources",
        action="store_false",
        default=None,
        help="Keep supporting resources in a *_files directory (default for --publish).",
    )
    parser.add_argument(
        "--no-toc",
        action="store_true",
        help="Disable table of contents in Quarto HTML.",
    )
    parser.add_argument(
        "--lyx-format",
        default="pdflatex",
        help="LyX export format short name (default: pdflatex).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Publish the generated .qmd to Quarto Pub via `quarto publish quarto-pub`.",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Show KDE desktop notifications (notify-send / kdialog) on completion or error.",
    )
    parser.add_argument(
        "--pause",
        action="store_true",
        help="Wait for Enter before exiting (useful for terminal launchers).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check required tools (lyx, pandoc, quarto, pdftocairo) and detected desktop.",
    )
    parser.add_argument(
        "--install-menu",
        nargs="?",
        const="auto",
        choices=("auto", "kde", "gnome", "macos"),
        default=None,
        help="Install right-click file manager menu (auto, kde, gnome, or macos).",
    )
    parser.add_argument(
        "--uninstall-menu",
        nargs="?",
        const="auto",
        choices=("auto", "kde", "gnome", "macos"),
        default=None,
        help="Uninstall right-click file manager menu (auto, kde, gnome, or macos).",
    )
    parser.add_argument(
        "--generate-dolphin-service",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        help="Generate the Dolphin ServiceMenu .desktop file without installing it.",
    )
    parser.add_argument(
        "--install-dolphin-service",
        action="store_true",
        help="Install the Dolphin ServiceMenu into ~/.local/share/kio/servicemenus/.",
    )
    parser.add_argument(
        "--uninstall-dolphin-service",
        action="store_true",
        help="Remove the installed Dolphin ServiceMenu file.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print stage commands and progress.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check:
        rc = _run_check()
        if args.input is None and not (
            args.generate_dolphin_service
            or args.install_dolphin_service
            or args.uninstall_dolphin_service
            or args.install_menu
            or args.uninstall_menu
        ):
            return rc

    if args.generate_dolphin_service is not None:
        target = (
            None
            if args.generate_dolphin_service == "__DEFAULT__"
            else Path(args.generate_dolphin_service)
        )
        out = generate_dolphin_service(target_path=target)
        print(f"Generated Dolphin service file: {out}")
        if args.input is None and not (
            args.install_dolphin_service or args.install_menu
        ):
            return 0

    if args.install_dolphin_service:
        installed = install_dolphin_service()
        print(f"Installed Dolphin service file: {installed}")
        if args.input is None:
            return 0

    if args.uninstall_dolphin_service:
        removed = uninstall_dolphin_service()
        if removed:
            for p in removed:
                print(f"Removed Dolphin service file: {p}")
        else:
            print("No Dolphin service file found to remove.")
        if args.input is None:
            return 0

    if args.install_menu is not None:
        try:
            target_name, paths = install_menu(args.install_menu)
        except (RuntimeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"Installed {target_name} menu integration:")
        for p in paths:
            print(f"  {p}")
        if args.input is None:
            return 0

    if args.uninstall_menu is not None:
        try:
            target_name, removed = uninstall_menu(args.uninstall_menu)
        except (RuntimeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if removed:
            print(f"Removed {target_name} menu integration:")
            for p in removed:
                print(f"  {p}")
        else:
            print(f"No {target_name} menu integration found to remove.")
        if args.input is None:
            return 0

    if args.input is None:
        parser.error("an input .lyx file is required unless running --check or a menu action")

    opts = ConversionOptions(
        input_path=args.input,
        output_path=args.output,
        work_dir=args.work_dir,
        stem=args.stem,
        keep_temp=args.keep_temp,
        math_method=args.math_method,
        embed_resources=args.embed_resources,
        toc=not args.no_toc,
        lyx_format=args.lyx_format,
        publish=args.publish,
        verbose=args.verbose,
    )

    try:
        res = convert_lyx(opts)
    except (PipelineError, OSError, ValueError) as exc:
        msg = str(exc)
        print(f"Error: {msg}", file=sys.stderr)
        if args.notify:
            _notify_error(msg)
        if args.pause:
            try:
                input("\nFailed. Press Enter to close...")
            except (EOFError, KeyboardInterrupt):
                pass
        return 1

    for warn in res.warnings:
        print(f"Warning: {warn}", file=sys.stderr)

    print(f"Generated HTML: {res.html_path}")
    if args.work_dir or args.keep_temp or args.publish:
        print(f"Build folder:   {res.work_dir}")

    if args.notify:
        _notify_success(res.html_path)
    if args.pause:
        try:
            input("\nDone! Press Enter to close...")
        except (EOFError, KeyboardInterrupt):
            pass
    return 0
