# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import io
import platform
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux installer")
class LinuxBootstrap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.temp = self.root / "temp dir"
        self.temp.mkdir()
        curl = self.root / "curl"
        curl.write_text(
            """#!/bin/sh
set -eu
while [ "$1" != "--output" ]; do shift; done
printf 'touch "$HOME/executed"\\n' > "$2"
exit "$RESULT"
"""
        )
        curl.chmod(0o755)

    def pipe(self, result):
        return subprocess.run(
            ["sh"],
            input=(ROOT / "install.sh").read_bytes(),
            env={
                "PATH": f"{self.root}:/usr/bin:/bin",
                "HOME": str(self.root),
                "TMPDIR": str(self.temp),
                "RESULT": str(result),
            },
            capture_output=True,
            timeout=10,
        )

    def offline(self, version, previous=None):
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("aquatune", "#!/bin/sh\nexit 0\n")
            archive.writestr("spotifast", "#!/bin/sh\necho " + version + "\n")
            archive.writestr("python/quickjs.py", "class Context: pass")
            archive.writestr("spotifast.svg", "<svg/>")
            archive.writestr("aquatune.png", b"icon")
            archive.write(ROOT / "packaging/aquatune.desktop", "aquatune.desktop")
        blob = data.getvalue()
        header = (ROOT / "packaging/linux/install-aquatune.sh").read_bytes()
        if previous is not None:
            header = header.replace(
                b"bf4e44991ebda18326d217974473053cd231ab5211f6d3d0d2a53be99dc1af63",
                hashlib.sha256(previous).hexdigest().encode(),
            )
        installer = self.root / "setup.sh"
        installer.write_bytes(
            header.replace(b"@SHA256@", hashlib.sha256(blob).hexdigest().encode()) + blob
        )
        return subprocess.run(
            ["sh", installer],
            env={"HOME": str(self.root), "PATH": f"{self.root}:/usr/bin:/bin", "TMPDIR": str(self.temp)},
            capture_output=True,
            timeout=15,
        )

    def test_linux_upgrade_and_foreign_destinations(self):
        prefix = self.root / ".local"
        binary = prefix / "share/aquatune/desktop/spotifast"
        entry = prefix / "share/applications/aquatune-spotifast.desktop"
        alias = prefix / "bin/spotifast"
        cli = prefix / "bin/aquatune"
        for path in (cli, entry, binary):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"foreign")
            with self.subTest(path=path):
                self.assertNotEqual(self.offline("one").returncode, 0)
                self.assertEqual(path.read_bytes(), b"foreign")
                if path != cli:
                    self.assertFalse(cli.exists())
            path.unlink()
        result = self.offline("one")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(alias.is_symlink() or alias.exists())
        self.assertTrue(cli.is_symlink())
        alias.write_bytes(b"stock")
        result = self.offline("two")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(subprocess.check_output([binary]), b"two\n")
        self.assertEqual(alias.read_bytes(), b"stock")
        binary.write_bytes(b"edited")
        self.assertNotEqual(self.offline("three").returncode, 0)
        self.assertEqual(binary.read_bytes(), b"edited")

    def test_only_known_source_cli_and_exact_desktop_entry_upgrade(self):
        prefix = self.root / ".local"
        cli = prefix / "bin/aquatune"
        player = prefix / "bin/spotifast"
        handler = prefix / "share/applications/aquatune.desktop"
        cli.parent.mkdir(parents=True)
        handler.parent.mkdir(parents=True)
        player.write_bytes(b"private player")
        with ZipFile(cli, "w") as archive:
            for name in (
                "__main__.py",
                "aquatune/__main__.py",
                "aquatune/clients.py",
                "aquatune/__init__.py",
            ):
                archive.writestr(name, b"")
        previous = cli.read_bytes()
        for quote in ('"', ""):
            with self.subTest(quote=quote):
                command = f"{quote}{cli}{quote} --spotifast-bin {quote}{player}{quote} open %u"
                entry = (
                    "[Desktop Entry]\nType=Application\nVersion=1.0\nName=AquaTune\n"
                    "GenericName=Music Player Customization\n"
                    "Comment=Manage extensions and themes for Spotify and Spotifast\n"
                    f"Exec={command}\nMimeType=x-scheme-handler/aquatune;\nNoDisplay=true\n"
                    "Icon=aquatune\nTerminal=false\nCategories=AudioVideo;Audio;\n"
                    "Keywords=Spotify;Spotifast;Marketplace;Extensions;Themes;\n"
                ).encode()
                handler.write_bytes(entry)
                self.assertNotEqual(self.offline("reject").returncode, 0)
                self.assertEqual(handler.read_bytes(), entry)
                handler.write_bytes(entry + b"X-User-Setting=1\n")
                self.assertNotEqual(self.offline("reject", previous).returncode, 0)
                self.assertEqual(handler.read_bytes(), entry + b"X-User-Setting=1\n")
                self.assertEqual(cli.read_bytes(), previous)
                handler.write_bytes(entry)
                result = self.offline("upgrade", previous)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(cli.resolve(), prefix / "share/aquatune/desktop/aquatune")
                fields = dict(
                    line.split("=", 1) for line in handler.read_text().splitlines() if "=" in line
                )
                self.assertEqual(shlex.split(fields["Exec"]), [str(cli), "open", "%u"])
                self.assertEqual(player.read_bytes(), b"private player")
                cli.unlink()
                cli.write_bytes(previous)

    def test_preserves_edits_made_while_staging(self):
        self.assertEqual(self.offline("first").returncode, 0)
        app = self.root / ".local/share/aquatune/desktop"
        receipt = (app / ".aquatune-files.json").read_bytes()
        # The staged player runs its version check after the original files were validated.
        result = self.offline('next\nprintf edited > "$HOME/.local/share/aquatune/desktop/spotifast"')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((app / "spotifast").read_bytes(), b"edited")
        self.assertEqual((app / ".aquatune-files.json").read_bytes(), receipt)

    def test_player_update_after_backup_is_preserved(self):
        self.assertEqual(self.offline("original").returncode, 0)
        app = self.root / ".local/share/aquatune/desktop"
        receipt = app / ".aquatune-files.json"
        previous = receipt.read_bytes()
        shim = self.root / "python3"
        shim.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
sys.argv = sys.argv[2:]
replace = Path.replace
def update(src, dst):
    replace(src, dst)
    if src.name == "spotifast" and dst.name == "spotifast.old":
        src.write_bytes(b"newer player")
Path.replace = update
exec(sys.stdin.read())
""")
        shim.chmod(0o755)
        self.assertNotEqual(self.offline("update").returncode, 0)
        self.assertEqual((app / "spotifast").read_bytes(), b"newer player")
        self.assertEqual(receipt.read_bytes(), previous)

    def test_late_failure_preserves_an_intervening_edit(self):
        self.assertEqual(self.offline("original").returncode, 0)
        app = self.root / ".local/share/aquatune/desktop"
        receipt = app / ".aquatune-files.json"
        previous = receipt.read_bytes()
        shim = self.root / "python3"
        shim.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
sys.argv = sys.argv[2:]
replace = Path.replace
def fail(src, dst):
    if dst.name == ".aquatune-files.json" and not src.name.endswith(".old"):
        (dst.parent / "spotifast").write_bytes(b"external")
        raise PermissionError(dst)
    return replace(src, dst)
Path.replace = fail
exec(sys.stdin.read())
""")
        shim.chmod(0o755)
        self.assertNotEqual(self.offline("update").returncode, 0)
        self.assertEqual((app / "spotifast").read_bytes(), b"external")
        self.assertEqual(receipt.read_bytes(), previous)

    def test_failed_deployment_restores_files_and_receipt(self):
        shim = self.root / "python3"
        fault = self.root / "fault"
        shim.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
sys.argv = sys.argv[2:]
replace = Path.replace
def fail(src, dst):
    fault = Path.home() / "fault"
    path = fault.read_text()
    if str(dst) == path:
        fault.write_text("")
        raise PermissionError(dst)
    replace(src, dst)
    if str(src) == path:
        fault.write_text("")
        raise KeyboardInterrupt
Path.replace = fail
exec(sys.stdin.read())
""")
        shim.chmod(0o755)
        prefix = self.root / ".local"
        app = prefix / "share/aquatune/desktop"
        fault.write_text(str(prefix / "share/applications/aquatune.desktop"))
        self.assertNotEqual(self.offline("first").returncode, 0)
        self.assertFalse((prefix / "bin/aquatune").is_symlink())
        self.assertFalse(app.exists())
        self.assertFalse((prefix / "share/applications/aquatune-spotifast.desktop").exists())
        result = self.offline("one")
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = app / ".aquatune-files.json"
        original = receipt.read_bytes()
        fault.write_text(str(receipt))
        self.assertNotEqual(self.offline("two").returncode, 0)
        self.assertEqual(receipt.read_bytes(), original)
        self.assertEqual(subprocess.check_output([app / "spotifast"]), b"one\n")
        for target in (app / "aquatune", app / "spotifast", receipt):
            with self.subTest(interrupt_after_move=target):
                fault.write_text(str(target))
                result = self.offline("two")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"KeyboardInterrupt", result.stderr)
                self.assertEqual(receipt.read_bytes(), original)
                self.assertEqual(subprocess.check_output([app / "spotifast"]), b"one\n")
                self.assertEqual(subprocess.check_output([prefix / "bin/aquatune"]), b"")
        shim.unlink()
        self.assertEqual(self.offline("two").returncode, 0)

    def test_checksum_failure_stops_execution(self):
        proc = self.pipe(0)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b"checksum mismatch", proc.stderr)
        self.assertFalse((self.root / "executed").exists())
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_download_failure_discards_partial_file(self):
        proc = self.pipe(22)
        self.assertEqual(proc.returncode, 22)
        self.assertFalse((self.root / "executed").exists())
        self.assertEqual(list(self.temp.iterdir()), [])
