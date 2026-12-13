# SPDX-License-Identifier: GPL-3.0-only
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
