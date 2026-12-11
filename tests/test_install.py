import json
import tempfile
import unittest
from pathlib import Path

from tools.ze.archive import sha256_file
from tools.ze.install import InstallError, install, restore

ORIGINAL = bytes(range(256)) * 16
PATCHED = bytes(reversed(range(256))) * 16


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.target = self.root / "game.bin"
        self.target.write_bytes(ORIGINAL)
        self.source = self.root / "patched.bin"
        self.source.write_bytes(PATCHED)
        self.backups = self.root / "backups"
        self.state = self.root / "state.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_install_backs_up_and_writes(self):
        report = install(self.source, self.target, self.backups, self.state, process_check=False)
        self.assertEqual(report["status"], "installed")
        self.assertEqual(self.target.read_bytes(), PATCHED)
        backup = Path(report["backup"])
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_bytes(), ORIGINAL)
        self.assertEqual(report["original_sha256"], sha256_file(backup))
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "installed")
        self.assertEqual(saved["installed_sha256"], sha256_file(self.source))

    def test_install_is_idempotent(self):
        install(self.source, self.target, self.backups, self.state, process_check=False)
        again = install(self.source, self.target, self.backups, self.state, process_check=False)
        self.assertEqual(again["status"], "already-installed")

    def test_reinstall_keeps_original_backup(self):
        install(self.source, self.target, self.backups, self.state, process_check=False)
        second = self.root / "patched2.bin"
        second.write_bytes(b"\xAA" * 4096)
        report = install(second, self.target, self.backups, self.state, process_check=False)
        backup = Path(report["backup"])
        self.assertEqual(backup.read_bytes(), ORIGINAL)
        self.assertEqual(self.target.read_bytes(), second.read_bytes())
        restored = restore(self.state)
        self.assertEqual(restored["status"], "restored")
        self.assertEqual(self.target.read_bytes(), ORIGINAL)

    def test_restore_refuses_when_target_changed(self):
        install(self.source, self.target, self.backups, self.state, process_check=False)
        self.target.write_bytes(b"unknown update")
        with self.assertRaises(InstallError):
            restore(self.state)
        self.assertEqual(self.target.read_bytes(), b"unknown update")

    def test_restore_force_restores_original(self):
        install(self.source, self.target, self.backups, self.state, process_check=False)
        self.target.write_bytes(b"unknown update")
        report = restore(self.state, force=True)
        self.assertEqual(report["status"], "restored")
        self.assertEqual(self.target.read_bytes(), ORIGINAL)
        saved = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "restored")


if __name__ == "__main__":
    unittest.main()
