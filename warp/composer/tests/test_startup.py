import importlib.util
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "PySide6 is unavailable")
class StartupTest(unittest.TestCase):
    def test_module_starts_and_second_invocation_reuses_instance(self):
        checkout = Path(__file__).resolve().parents[3]
        command = [
            sys.executable, "-B", "-m", "warp.composer", "--agent", "claude-personal",
            "--accounts-file", str(checkout / "warp/accounts.example.json"),
        ]
        with tempfile.TemporaryDirectory(prefix="composer-") as directory:
            root = Path(directory)
            runtime = root / "runtime"
            runtime.mkdir(mode=0o700)
            endpoint = runtime / "warp-session-composer"
            lock = runtime / "warp-session-composer.lock"
            env = dict(os.environ, HOME=directory, QT_QPA_PLATFORM="offscreen",
                       XDG_RUNTIME_DIR=str(runtime), XDG_CONFIG_HOME=str(root / "config"),
                       XDG_CACHE_HOME=str(root / "cache"))
            with subprocess.Popen(command, cwd=checkout, env=env, stderr=subprocess.PIPE,
                                  text=True) as first:
                try:
                    deadline = time.monotonic() + 5
                    while not endpoint.is_socket() and time.monotonic() < deadline:
                        if first.poll() is not None:
                            self.fail(first.communicate()[1])
                        time.sleep(0.02)
                    self.assertTrue(endpoint.is_socket(), "Composer activation socket did not open")
                    self.assertEqual(lock.read_text().splitlines()[0], str(first.pid))

                    second = subprocess.run(command, cwd=checkout, env=env,
                                            capture_output=True, text=True, timeout=5)
                    self.assertEqual(second.returncode, 0, second.stderr)
                    # The window's activation callback closes accepted connections.
                    with socket.socket(socket.AF_UNIX) as peer:
                        peer.settimeout(5)
                        peer.connect(str(endpoint))
                        self.assertEqual(peer.recv(1), b"")
                    self.assertIsNone(first.poll())
                    self.assertEqual(lock.read_text().splitlines()[0], str(first.pid))
                finally:
                    if first.poll() is None:
                        first.kill()
