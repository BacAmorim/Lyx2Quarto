"""Unit tests for cross-platform file-manager integrations and --check."""

from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path
import plistlib
import tempfile
import unittest

from lyx2quarto.cli import main as cli_main
from lyx2quarto.integrations import (
    MACOS_CONVERT_WORKFLOW,
    MACOS_PUBLISH_WORKFLOW,
    install_menu,
    uninstall_menu,
)


class TestIntegrations(unittest.TestCase):
    def test_kde_install_and_uninstall_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target, created = install_menu(
                "kde",
                base_dir=base,
                cli_entrypoint=Path("/usr/local/bin/lyx2quarto"),
            )
            self.assertEqual(target, "kde")
            self.assertEqual(len(created), 1)
            desktop = created[0]
            self.assertTrue(desktop.is_file())
            self.assertEqual(desktop.stat().st_mode & 0o777, 0o755)
            content = desktop.read_text(encoding="utf-8")
            self.assertIn("X-KDE-ServiceTypes=KonqPopupMenu/Plugin", content)
            self.assertIn("X-KDE-Priority=TopLevel", content)
            self.assertNotIn("X-KDE-Submenu", content)
            self.assertIn("/usr/local/bin/lyx2quarto --notify %f", content)
            self.assertIn("--publish --pause %f", content)

            _, removed = uninstall_menu("kde", base_dir=base)
            self.assertEqual(removed, [desktop])
            self.assertFalse(desktop.exists())

    def test_gnome_install_and_uninstall_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target, created = install_menu(
                "gnome",
                base_dir=base,
                cli_entrypoint=Path("/usr/local/bin/lyx2quarto"),
            )
            self.assertEqual(target, "gnome")
            self.assertEqual(len(created), 2)
            for script in created:
                self.assertTrue(script.is_file())
                self.assertEqual(script.stat().st_mode & 0o777, 0o755)
                txt = script.read_text(encoding="utf-8")
                self.assertTrue(txt.startswith("#!/usr/bin/env bash\n"))
                self.assertIn("*.lyx|*.LYX", txt)
                self.assertIn("/usr/local/bin/lyx2quarto", txt)

            self.assertIn("--notify", created[0].read_text(encoding="utf-8"))
            self.assertIn("--publish --pause", created[1].read_text(encoding="utf-8"))

            _, removed = uninstall_menu("gnome", base_dir=base)
            self.assertEqual(len(removed), 1)
            self.assertFalse((base / "LyX to Quarto").exists())

    def test_macos_install_and_uninstall_in_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target, created = install_menu(
                "macos",
                base_dir=base,
                cli_entrypoint=Path("/opt/homebrew/bin/lyx2quarto"),
            )
            self.assertEqual(target, "macos")
            self.assertEqual(len(created), 2)
            self.assertEqual(created[0].name, MACOS_CONVERT_WORKFLOW)
            self.assertEqual(created[1].name, MACOS_PUBLISH_WORKFLOW)

            for bundle in created:
                info_plist = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
                self.assertIn("NSServices", info_plist)
                svc = info_plist["NSServices"][0]
                self.assertIn("default", svc["NSMenuItem"])
                self.assertEqual(svc["NSSendFileTypes"], ["public.item"])
                self.assertEqual(
                    svc["NSRequiredContext"]["NSApplicationIdentifier"],
                    "com.apple.finder",
                )

                wflow = plistlib.loads((bundle / "Contents" / "document.wflow").read_bytes())
                action = wflow["actions"][0]["action"]
                self.assertEqual(action["ActionName"], "Run Shell Script")
                params = action["ActionParameters"]
                self.assertEqual(params["inputMethod"], 1)
                self.assertIn("/Applications/LyX.app/Contents/MacOS", params["COMMAND_STRING"])
                self.assertIn("/opt/homebrew/bin/lyx2quarto", params["COMMAND_STRING"])

            publish_cmd = plistlib.loads(
                (created[1] / "Contents" / "document.wflow").read_bytes()
            )["actions"][0]["action"]["ActionParameters"]["COMMAND_STRING"]
            self.assertIn("--publish --pause", publish_cmd)
            self.assertIn("osascript", publish_cmd)

            _, removed = uninstall_menu("macos", base_dir=base)
            self.assertEqual(len(removed), 2)
            self.assertFalse(created[0].exists())
            self.assertFalse(created[1].exists())

    def test_cli_check_command(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--check"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("[OK]      lyx:", out)
        self.assertIn("[OK]      pandoc:", out)
        self.assertIn("[OK]      quarto:", out)


if __name__ == "__main__":
    unittest.main()
