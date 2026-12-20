import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CliTest(unittest.TestCase):
    def test_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            folder = root / "example folder"
            folder.mkdir(parents=True)

            def run(*args, expected=0):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "warp.project_registry", *args, "--json"],
                    cwd=Path(__file__).resolve().parents[3],
                    env=dict(os.environ, HOME=tmp, XDG_CONFIG_HOME=tmp),
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, expected, result.stderr)
                if expected == 0:
                    return json.loads(result.stdout)
                self.assertTrue(result.stderr)

            self.assertFalse(run("discover")[0]["registered"])
            uid = run("add", os.path.relpath(folder, Path(__file__).resolve().parents[3]))["id"]
            run("add", folder, expected=1)
            run("update", uid, expected=2)
            self.assertEqual(run("update", uid, "--name", "Demo")["id"], uid)
            self.assertEqual(run("list")[0]["name"], "Demo")
            run("remove", uid)
            self.assertEqual(run("list"), [])
            self.assertTrue(folder.exists())
