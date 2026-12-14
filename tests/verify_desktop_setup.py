"""Local configuration guarantees for the Docker Desktop helper."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pam_desktop as pam


class DesktopSetup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="lab with spaces ")
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        settings = patch.multiple(pam, FOLDER=home, ENV=home / "desktop.env", KEY=home / "operator")
        settings.start()
        self.addCleanup(settings.stop)

    def test_existing_volumes_require_original_secrets(self):
        with patch.object(pam, "call", return_value="existing-pgdata"), self.assertRaises(SystemExit):
            pam.initialize()
        self.assertFalse(pam.ENV.exists())

    def test_first_start_and_repeat(self):
        run = pam.call
        with patch.object(pam, "call", side_effect=lambda *cmd, **kw: "" if cmd[0] == "docker" else run(*cmd, **kw)):
            pam.initialize()
            before = (pam.ENV.read_bytes(), pam.KEY.read_bytes())
            pam.initialize()
            self.assertEqual(before, (pam.ENV.read_bytes(), pam.KEY.read_bytes()))
            if os.name == "posix":
                self.assertEqual(pam.ENV.stat().st_mode & 0o077, 0)
            pam.KEY.with_suffix(".pub").write_text("ssh-rsa wrong")
            with self.assertRaises(SystemExit):
                pam.initialize()


if __name__ == "__main__":
    unittest.main()
