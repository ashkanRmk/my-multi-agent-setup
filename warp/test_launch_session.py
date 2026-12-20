import ast
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch

from warp.launch_session import DISPATCH_TIMEOUT, REQUEST_LIFETIME, LaunchError, launch


class LaunchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / """café ' " $HOME & ;"""
        self.project.mkdir()
        self.accounts = self.root / "accounts.json"
        self.rows = []
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.output = self.root / "agent.json"
        for provider in ("claude", "codex"):
            exe = self.bin / provider
            exe.write_text(f"#!{sys.executable}\n"
                           "import json, os, sys\n"
                           "with open(os.environ['FAKE_OUTPUT'], 'w') as f:\n"
                           "    json.dump([os.getcwd(), sys.argv[1:], "
                           "[os.getenv(k) for k in ('CLAUDE_CONFIG_DIR', 'CODEX_HOME', "
                           "'OPENAI_API_KEY', 'MULTI_AGENT_ACCOUNTS_FILE', "
                           "'ANTHROPIC_CUSTOM_HEADERS', 'OPENAI_BASE_URL')]], f)\n")
            exe.chmod(0o700)
            for profile in ("personal", "work"):
                key = f"{provider}-{profile}"
                home = self.root / f"{key} ' خانه"
                home.mkdir()
                self.rows.append(dict(id=key, provider=provider, home=str(home), label=key))
        self.accounts.write_text(json.dumps({"accounts": self.rows}))
        environ = patch.dict(os.environ, {
            "PATH": f"{self.bin}:/usr/bin:/bin", "XDG_DATA_HOME": str(self.root / "data"),
            "FAKE_OUTPUT": str(self.output), "CLAUDE_CONFIG_DIR": "/wrong",
            "CODEX_HOME": "/wrong", "OPENAI_API_KEY": "synthetic",
            "ANTHROPIC_CUSTOM_HEADERS": "synthetic", "OPENAI_BASE_URL": "https://example.invalid",
        })
        environ.start()
        self.addCleanup(environ.stop)
        patcher = patch("warp.launch_session.tempfile.tempdir", str(self.root))
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def command(config):
        line = next(line for line in config.read_text().splitlines() if line.startswith("commands = "))
        command, = ast.literal_eval(line.removeprefix("commands = "))
        return command

    def test_warp_handoff_and_agent_arguments_for_all_profiles(self):
        prompt = """-café "'" $(false); &\nline two\n"""
        for row, color in zip(self.rows, ("magenta", "yellow", "white", "cyan")):
            with self.subTest(account=row["id"]), patch("warp.launch_session.subprocess.run") as dispatch:
                uri, config, payload = launch(self.project, row["id"], model="test-model",
                                               effort="high", prompt=prompt,
                                               accounts_file=self.accounts)
                self.addCleanup(clean_pending_files, config, payload)
                dispatch.assert_called_once_with(["xdg-open", uri], check=True, timeout=DISPATCH_TIMEOUT)
            self.assertEqual(stat.S_IMODE(payload.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(payload.parent.stat().st_mode), 0o700)
            content = config.read_text()
            expected_color = f'color = "{color}"'
            self.assertIn(expected_color, content.splitlines())
            self.assertIn("café", content)
            self.assertEqual(tomllib.loads(content)["panes"][0]["directory"], str(self.project))
            self.assertNotIn("line two", content)
            self.assertNotIn("[params.", content)
            subprocess.run(["bash", "-c", self.command(config)], check=True, timeout=5)
            cwd, argv, env = json.loads(self.output.read_text())
            self.assertEqual(cwd, str(self.project))
            option = ["--effort", "high"] if row["provider"] == "claude" else [
                "-c", 'model_reasoning_effort="high"']
            self.assertEqual(argv, ["--model", "test-model", *option, "--", prompt])
            expected_homes = [row["home"], None] if row["provider"] == "claude" else [
                None, row["home"]]
            self.assertEqual(env, [*expected_homes, None, str(self.accounts), None, None])
            self.assertFalse(config.exists())
            self.assertFalse(payload.parent.exists())

    def test_project_handoff_survives_switching_accounts(self):
        project_note = self.project / ".session-composer/handoff.md"
        for account, task in (("claude-work", "Build the feature"), ("codex-personal", "")):
            with self.subTest(account=account), patch("warp.launch_session.subprocess.run"):
                _, config, payload = launch(self.project, account, prompt=task, handoff=True,
                                            accounts_file=self.accounts)
            self.addCleanup(clean_pending_files, config, payload)
            self.assertNotIn("handoff.md", config.read_text())
            subprocess.run(["bash", "-c", self.command(config)], check=True, timeout=5)
            cwd, argv, env = json.loads(self.output.read_text())
            self.assertEqual(cwd, str(self.project))
            self.assertEqual(project_note.with_name(".gitignore").read_text(), "*\n")
            self.assertIn("Read .session-composer/handoff.md", argv[-1])
            self.assertEqual(stat.S_IMODE(project_note.stat().st_mode), 0o600)
            if task:
                self.assertEqual(env[:2], [str(self.root / "claude-work ' خانه"), None])
                self.assertTrue(argv[-1].endswith(task))
                project_note.write_text("Parser implemented. Next: test invalid input.")
            else:
                self.assertEqual(env[:2], [None, str(self.root / "codex-personal ' خانه")])
                self.assertIn("continue from its next step", argv[-1])
                self.assertEqual(project_note.read_text(), "Parser implemented. Next: test invalid input.")

    def test_project_handoff_rejects_redirected_notes(self):
        notes = self.project / ".session-composer"
        notes.mkdir()
        (notes / "handoff.md").symlink_to(self.accounts)
        with patch("warp.launch_session.subprocess.run") as dispatch:
            with self.assertRaisesRegex(LaunchError, "must be a regular file"):
                launch(self.project, "claude-work", handoff=True, accounts_file=self.accounts)
            dispatch.assert_not_called()

    def test_invalid_profiles_do_not_dispatch(self):
        with patch("warp.launch_session.subprocess.run") as dispatch:
            with self.assertRaises(LaunchError):
                launch(self.project, "unknown", accounts_file=self.accounts)
            Path(self.rows[0]["home"]).rmdir()
            with self.assertRaises(LaunchError):
                launch(self.project, self.rows[0]["id"], accounts_file=self.accounts)
            Path(self.rows[0]["home"]).symlink_to(self.rows[1]["home"])
            with self.assertRaises(LaunchError):
                launch(self.project, self.rows[1]["id"], accounts_file=self.accounts)
            dispatch.assert_not_called()

    def test_preview_and_independent_pending_files(self):
        with patch("warp.launch_session.subprocess.run"):
            first = launch(self.project, self.rows[0]["id"], accounts_file=self.accounts,
                           preview=True)
            self.addCleanup(clean_pending_files, *first[1:])
            second = launch(self.project, self.rows[1]["id"], accounts_file=self.accounts,
                            preview=True)
            self.addCleanup(clean_pending_files, *second[1:])
        self.assertNotEqual(first, second)
        self.assertTrue(first[0].startswith("warppreview://tab_config/"))
        self.assertEqual(first[1].parent.name, "tab_configs")
        self.assertEqual(first[1].parent.parent.name, "warp-terminal-preview")
        self.assertEqual(len(json.loads(second[2].read_text())["argv"]), 1)

    def test_dispatch_failure_removes_staged_files(self):
        with patch("warp.launch_session.subprocess.run", side_effect=OSError):
            with self.assertRaises(OSError):
                launch(self.project, self.rows[0]["id"], accounts_file=self.accounts)
        self.assertEqual(list(self.root.rglob("session_composer_*")), [])

    def test_consumption_rejects_replaced_profile_and_cleans_up(self):
        with patch("warp.launch_session.subprocess.run"):
            _, config, payload = launch(self.project, self.rows[0]["id"], accounts_file=self.accounts)
        home = Path(self.rows[0]["home"])
        home.rmdir()
        home.symlink_to(self.rows[1]["home"])
        result = subprocess.run(["bash", "-c", self.command(config)], capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.output.exists())
        self.assertFalse(config.exists())
        self.assertFalse(payload.parent.exists())

    def test_malformed_and_expired_requests_are_removed_without_execution(self):
        with patch("warp.launch_session.subprocess.run"):
            _, malformed_config, malformed = launch(self.project, self.rows[0]["id"],
                                                     accounts_file=self.accounts)
            _, expired_config, expired = launch(self.project, self.rows[1]["id"],
                                                 accounts_file=self.accounts, preview=True)
        malformed.write_text("{", encoding="utf-8")
        result = subprocess.run(["bash", "-c", self.command(malformed_config)],
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(malformed_config.exists())
        self.assertFalse(malformed.parent.exists())
        old = time.time() - REQUEST_LIFETIME - 60
        os.utime(expired.parent, (old, old))
        with patch("warp.launch_session.subprocess.run"):
            _, fresh_config, fresh = launch(self.project, self.rows[0]["id"], accounts_file=self.accounts)
            self.addCleanup(clean_pending_files, fresh_config, fresh)
        self.assertFalse(expired_config.exists())
        self.assertFalse(expired.parent.exists())
        self.assertFalse(self.output.exists())


def clean_pending_files(config, payload):
    config.unlink(missing_ok=True)
    payload.unlink(missing_ok=True)
    if payload.parent.exists():
        payload.parent.rmdir()
