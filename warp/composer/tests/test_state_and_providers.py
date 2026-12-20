import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from warp.composer import providers
from warp.composer.state import Preferences
from warp.launch_session import LaunchError, launch, load_accounts


class ComposerStateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "preferences.json"
        self.prefs = Preferences(self.path)

    def test_legacy_pair_migrates_and_named_teams_are_project_local(self):
        from warp.launch_session import load_accounts
        base, _ = load_accounts()
        pair = [base["claude-personal"], base["codex-personal"]]
        self.prefs.data["teams"] = {str(self.root): [[a.id, str(a.home)] for a in pair]}
        self.path.write_text(json.dumps(self.prefs.data))
        prefs = Preferences(self.path)
        self.assertEqual(prefs.selected_team(self.root), "Personal")
        prefs.save_team(self.root, "Full Team", "grid", list(base.values()))
        with self.assertRaises(ValueError):
            prefs.save_team(self.root, "full team", "side", pair)
        with self.assertRaises(ValueError):
            prefs.save_team(self.root, "Incomplete", "grid", pair)
        second = self.root / "other"
        second.mkdir()
        prefs.save_team(second, "Personal", "single", pair[:1])
        prefs.select_team(self.root, "Personal")
        prefs.save_team(self.root, "Review", "stack", pair, "Personal")
        prefs = Preferences(self.path)
        self.assertEqual(prefs.selected_team(self.root), "Review")
        self.assertEqual(prefs.teams(second)["Personal"]["layout"], "single")
        prefs.remove_team(self.root, "Review")
        self.assertEqual(prefs.selected_team(self.root), "Full Team")

    def test_project_history_and_preference_precedence(self):
        project = self.root / "café example"
        project.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(project, target_is_directory=True)
        self.assertEqual(self.prefs.select(alias, recent=True), project)
        self.prefs.toggle_favorite(project)
        self.prefs.record_launch("codex-work", project, "model-a", "high")
        self.prefs.record_launch("codex-work", self.root, "model-b", "medium")
        reread = Preferences(self.path)
        self.assertEqual(reread.choices("codex-work", project), ["model-a", "high"])
        self.assertEqual(reread.choices("codex-work", alias), ["model-b", "medium"])
        self.assertEqual(reread.choices("codex-personal", project), (None, None))
        self.assertEqual(reread.projects("CAFÉ", favorites_first=True), [project])
        with patch("warp.composer.state.Path.home", return_value=self.root):
            self.assertEqual(reread.projects("~/CAFÉ"), [project])
        self.assertNotIn("prompt", self.path.read_text())
        reread.remove_recent(project)
        self.assertNotIn(str(project), reread.data["recents"])
        self.assertIn(str(project), reread.data["favorites"])
        self.assertTrue(project.is_dir())
        with self.assertRaises(ValueError):
            reread.select(self.root / "missing", recent=True)

    def test_recents_bound_and_no_lost_updates_between_instances(self):
        stale = Preferences(self.path)
        for index in range(11):
            folder = self.root / str(index)
            folder.mkdir()
            self.prefs.select(folder, recent=True)
        stale.toggle_favorite(self.root / "0")
        self.assertEqual(len(stale.data["recents"]), 10)
        self.assertEqual(stale.projects()[:2], [self.root / "10", self.root / "9"])
        self.assertEqual(stale.projects(favorites_first=True)[0], self.root / "0")

    def test_direct_script_from_another_directory(self):
        launcher = Path(__file__).resolve().parents[2] / "launch_session.py"
        result = subprocess.run([sys.executable, "-IB", str(launcher), "--help"],
                                cwd=self.root, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"--accounts-file", result.stdout)

    def test_changed_account_metadata_cannot_silently_redirect(self):
        account_file = self.root / "accounts.json"
        template = '{{"accounts":[{{"id":"claude-work","provider":"claude","label":"Work","home":"{}"}}]}}'
        account_file.write_text(template.format(self.root / "first"))
        accounts, _ = load_accounts(account_file)
        account_file.write_text(template.format(self.root / "second"))
        with patch("warp.launch_session.subprocess.run") as dispatch:
            with self.assertRaisesRegex(LaunchError, "metadata changed"):
                launch(self.root, "claude-work", accounts_file=account_file,
                       expected_account=accounts["claude-work"])
            dispatch.assert_not_called()


class ProviderTest(unittest.TestCase):
    def test_claude_effort_help_formats(self):
        self.assertEqual(providers.claude_efforts("  --effort <value> Set effort (low, medium, high)\n"),
                         ["low", "medium", "high"])
        self.assertEqual(providers.claude_efforts(
            '  --effort <value> Set effort\n      (choices: "low", "medium", "high", "xhigh")\n'),
            ["low", "medium", "high", "xhigh"])
        self.assertEqual(providers.claude_efforts("  --effort <value> Set effort\n"), [])

    def test_codex_uses_account_environment_and_reads_pages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            executable = root / "codex"
            executable.write_text(f"#!{sys.executable}\n" + """
import json, os, sys
assert sys.argv[1:] == ["app-server"]
assert os.environ["CODEX_HOME"].endswith("/work")
assert "CLAUDE_CONFIG_DIR" not in os.environ
for line in sys.stdin:
    call = json.loads(line)
    identity = call.get("id")
    if identity == 1:
        result = {}
    elif identity == 2:
        result = {"nextCursor":"page2", "data":[{"id":"hidden","hidden":True}]}
    elif identity == 3:
        assert call["params"] == {"cursor":"page2"}
        result = {"data":[{"model":"test-model", "displayName":"Test Model", "isDefault":True,
            "defaultReasoningEffort":"medium","supportedReasoningEfforts":[{"reasoningEffort":"high"}]}]}
    else:
        continue
    print(json.dumps({"id":identity,"result":result}), flush=True)
""")
            executable.chmod(0o700)
            account_file = root / "accounts.json"
            (root / "work").mkdir()
            account_file.write_text('{"accounts":[{"id":"codex-work","provider":"codex",'
                                    f'"label":"Work","home":"{root}/work"}}]}}')
            accounts, metadata = load_accounts(account_file)
            account = accounts["codex-work"]
            with patch.dict(os.environ, {"PATH": f"{root}:/usr/bin",
                                         "XDG_CACHE_HOME": str(root / "cache"),
                                         "CLAUDE_CONFIG_DIR": "/misrouted"}):
                result = providers.discover(account, metadata)
                self.assertEqual(result, providers.cached_catalog(account))
            self.assertEqual(result[0]["id"], "test-model")
            self.assertEqual(result[0]["efforts"], [{"id": "high", "detail": None}])
            self.assertTrue(result[0]["recommended"])
