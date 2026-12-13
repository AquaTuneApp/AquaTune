# SPDX-License-Identifier: GPL-3.0-only
import hashlib
import io
import platform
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

    def offline(self, version):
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
        installer = self.root / "setup.sh"
        installer.write_bytes(
            header.replace(b"@SHA256@", hashlib.sha256(blob).hexdigest().encode()) + blob
        )
        return subprocess.run(
            ["sh", installer],
            env={"HOME": str(self.root), "PATH": "/usr/bin:/bin", "TMPDIR": str(self.temp)},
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
