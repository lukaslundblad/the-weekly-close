import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "private_artifact.sh"


@unittest.skipIf(os.name == "nt" or not (shutil.which("bash") and shutil.which("openssl")), "runs on the Linux runner only")
class PrivateArtifactTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = Path(folder.name) / "site"
        (self.site / "2026-52").mkdir(parents=True)
        (self.site / "2026-52" / "report.json").write_text("buy ABC", encoding="utf-8")
        self.locked = Path(f"{self.site}.locked")

    def _run(self, action: str, folder: Path, key: str = "") -> int:
        env = {**os.environ, "ARCHIVE_KEY": key}
        return subprocess.run(["bash", str(SCRIPT), action, str(folder)], env=env, capture_output=True).returncode

    def test_locked_and_unlocked_again(self):
        self.assertEqual(self._run("lock", self.site, "secret"), 0)
        self.assertEqual([path.name for path in self.locked.iterdir()], ["archive.enc"])
        self.assertNotIn(b"buy ABC", (self.locked / "archive.enc").read_bytes())
        self.assertEqual(self._run("unlock", self.locked, "secret"), 0)
        self.assertEqual((self.locked / "2026-52" / "report.json").read_text(encoding="utf-8"), "buy ABC")
        self.assertFalse((self.locked / "archive.enc").exists())

    def test_a_wrong_or_missing_key_stops_the_run(self):
        self._run("lock", self.site, "secret")
        self.assertNotEqual(self._run("unlock", self.locked, "other"), 0)
        self.assertNotEqual(self._run("unlock", self.locked), 0)

    def test_an_archive_from_before_the_key_still_opens(self):
        self.assertEqual(self._run("unlock", self.site, "secret"), 0)
        self.assertTrue((self.site / "2026-52" / "report.json").is_file())

    def test_nothing_is_kept_without_a_key(self):
        self.assertNotEqual(self._run("lock", self.site), 0)
        self.assertEqual(list(self.locked.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
