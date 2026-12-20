import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class ClaudeStatuslineTest(unittest.TestCase):
    def test_explicit_profile_beats_transcript_and_padded_width_is_decimal(self):
        bash = Path(__file__).with_name("statusline.sh")
        metadata = bash.with_name("accounts.example.json")
        with tempfile.TemporaryDirectory() as home:
            state = {
                "model": {"display_name": "Sonnet"},
                "transcript_path": f"{home}/.claude-work/projects/demo/session.jsonl",
                "context_window": {"used_percentage": 35},
            }
            env = dict(os.environ, HOME=home, CLAUDE_CONFIG_DIR=f"{home}/.claude-personal",
                       MULTI_AGENT_ACCOUNTS_FILE=str(metadata))
            for columns in ("120", "008"):
                result = subprocess.run(["bash", bash], input=json.dumps(state), text=True,
                                        env=dict(env, COLUMNS=columns), capture_output=True,
                                        check=True, timeout=5)
                self.assertEqual(result.stderr, "")
                self.assertIn("35%", result.stdout)
                if columns == "120":
                    self.assertIn("PERSONAL", result.stdout)
                    self.assertNotIn("WORK", result.stdout)


class ContextWindowTest(unittest.TestCase):
    def row(self, used, tokens, size):
        state = {"model": {"display_name": "Opus"}, "workspace": {"current_dir": "/tmp/x"},
                 "context_window": {"used_percentage": used, "total_input_tokens": tokens,
                                    "context_window_size": size}}
        result = subprocess.run(["bash", Path(__file__).with_name("statusline.sh")],
                                input=json.dumps(state), text=True, capture_output=True,
                                env=dict(os.environ, COLUMNS="120"), check=True, timeout=5)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        return "".join(part.split("m", 1)[-1] for part in lines[1].split("\x1b["))

    def test_tokens_count_against_the_auto_compact_window(self):
        # Claude reports 10% for 41K tokens: the window is about 410K, not the 1M maximum.
        self.assertIn("41K/410K", self.row(10, 41000, 1000000))

    def test_full_context_when_auto_compact_is_off(self):
        self.assertIn("500K/1M", self.row(50, 500000, 1000000))
        self.assertIn("90K/200K", self.row(45, 90000, 200000))

    def test_no_window_while_it_is_too_early_to_tell(self):
        row = self.row(2, 15000, 1000000)
        self.assertIn("15K", row)
        self.assertNotIn("/", row)
