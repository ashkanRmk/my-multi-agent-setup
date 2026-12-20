import os
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFrame, QLabel
except ImportError:
    QApplication = None

from warp.composer.state import Preferences
from warp.launch_session import load_accounts


@unittest.skipIf(QApplication is None, "PySide6 is unavailable")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from warp.composer.window import ComposerWindow

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.project = root / "café project"
        self.project.mkdir()
        self.accounts, self.metadata = load_accounts()
        from dataclasses import replace
        for key, account in self.accounts.items():
            profile = root / key
            profile.mkdir()
            self.accounts[key] = replace(account, home=profile)
        self.prefs = Preferences(root / "preferences.json")
        self.discovery = patch.object(ComposerWindow, "_catalog")
        self.discovery.start()
        self.addCleanup(self.discovery.stop)
        self.window = ComposerWindow(self.accounts, self.metadata, self.prefs, "claude-personal")
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def test_worker_result_after_window_is_deleted_is_dropped(self):
        import shiboken6
        from warp.composer.window import ComposerWindow, deliver

        window = ComposerWindow(self.accounts, self.metadata, self.prefs, "claude-personal")
        signal = window.catalog_finished
        shiboken6.delete(window)
        with self.assertRaises(RuntimeError):
            signal.emit("claude-personal", None, "")
        deliver(signal, "claude-personal", None, "")

    def test_team_editor_and_one_click_launch(self):
        from PySide6.QtCore import QTimer

        window = self.window
        window._select_project(self.project, recent=True)
        self.assertFalse(window.team_launch.isVisible())
        def save():
            dialog = self.app.activeModalWidget()
            dialog.name.setText("Personal")
            dialog.save.click()
        QTimer.singleShot(0, save)
        window.team_add.click()
        self.assertEqual(window.team_picker.currentData(), "Personal")
        def grid():
            dialog = self.app.activeModalWidget()
            dialog.name.setText("Full Team")
            dialog.layout_choice.setCurrentIndex(dialog.layout_choice.findData("grid"))
            dialog.save.click()
        QTimer.singleShot(0, grid)
        window.team_add.click()
        self.assertEqual(window.team_picker.count(), 2)
        self.assertEqual(window.team_picker.currentData(), "Full Team")
        self.assertEqual(len(self.prefs.teams(self.project)["Full Team"]["members"]), 4)
        window.team_picker.activated.emit(0)
        self.assertEqual(window.team_picker.currentData(), "Personal")
        self.assertTrue(window.team_launch.isVisible())
        window.prompt.setPlainText("Keep this single-agent draft private")
        with patch("warp.composer.window.run_team") as run:
            window.team_launch.click()
            window.pool.waitForDone(2000)
            self.app.processEvents()
            run.assert_called_once_with(self.project, self.metadata, False, name="Personal")
        self.assertEqual(window.prompt.toPlainText(), "Keep this single-agent draft private")
        window._select_project(self.project.parent, recent=True)
        self.assertFalse(window.team_launch.isVisible())

    def test_manage_and_restore_profiles(self):
        from warp.composer.window import AccountManager
        from warp.launch_session import Account

        window = self.window
        dialog = AccountManager(window)
        self.addCleanup(dialog.close)
        dialog.show()
        dialog.name.setText("Studio")
        key = "codex-studio"
        extra = Account(key, "codex", "Codex Studio", "Codex Studio", self.project, "#75D6C1")
        dialog.provider.setCurrentIndex(1)
        with patch.object(window.profiles, "add", return_value=key) as add:
            window.profiles.extra[key] = extra
            dialog._add()
            add.assert_called_once_with("codex", "Studio")
        self.app.processEvents()
        self.assertEqual(window.account, extra)
        dialog._copy(key, "login")
        self.assertEqual(self.app.clipboard().text(), "codex-studio login")
        window._select_project(self.project, recent=True)
        window._copy_split_command()
        self.assertEqual(shlex.split(self.app.clipboard().text())[-2:],
                         ["--accounts-file", str(window.profiles.path)])
        dialog._toggle(key)
        self.assertNotIn(key, window.account_buttons)
        self.assertIn(window.account_id, window.accounts)
        window._receive_catalog(key, [], "")
        dialog._toggle(key)
        window.account_buttons[key].click()
        self.assertEqual(window.account, extra)

    def test_grid_shortcuts_and_project_browse(self):
        self.window._toggle_picker("account")
        picker = self.window.open_picker
        grid = picker.layout.itemAt(1).layout()
        for row, col, label in ((0, 0, "Claude Personal"), (0, 1, "Claude Work"),
                                (1, 0, "Codex Personal"), (1, 1, "Codex Work")):
            self.assertIn(label, grid.itemAtPosition(row, col).widget().text())
        QTest.keyClick(picker.rows[0], Qt.Key.Key_Right)
        QTest.keyClick(picker.rows[1], Qt.Key.Key_Return)
        self.assertEqual(self.window.account_id, "claude-work")
        self.assertIsNone(self.window.open_picker)
        with patch("warp.composer.window.QFileDialog.getExistingDirectory",
                   return_value=str(self.project)):
            self.window._browse()
        self.assertEqual(self.window.project, self.project)
        self.assertTrue(self.window.send.isEnabled())
        self.assertEqual(self.prefs.projects(), [self.project])

    def test_project_sidebar_and_visible_accounts_fit_the_minimum_size(self):
        projects = self.window.findChild(QFrame, "projectsPanel")
        self.assertLess(projects.geometry().right(), self.window.card.mapTo(self.window, QPoint()).x())
        self.window.account_buttons["codex-personal"].click()
        self.assertEqual(self.window.account_id, "codex-personal")
        self.assertTrue(self.window.account_buttons["codex-personal"].isChecked())
        self.assertFalse(self.window.account_buttons["claude-personal"].isChecked())
        self.window.resize(600, 560)
        self.app.processEvents()
        self.assertEqual(self.window.width(), 600)
        self.assertLess(self.window.send.mapTo(self.window.card, QPoint()).x()
                        + self.window.send.width(), self.window.card.width())

    def test_account_numbers_stay_the_same_in_a_subset(self):
        from PySide6.QtGui import QShortcut
        from warp.composer.window import ComposerWindow

        self.window.close()
        accounts = {key: self.accounts[key] for key in ("claude-work", "codex-work")}
        window = ComposerWindow(accounts, self.metadata, self.prefs, "claude-work")
        window.show()
        self.addCleanup(window.close)
        self.app.processEvents()
        keys = {shortcut.key().toString() for shortcut in window.findChildren(QShortcut)}
        self.assertIn("Ctrl+2", keys)
        self.assertIn("Ctrl+4", keys)
        self.assertNotIn("Ctrl+1", keys)
        window._toggle_picker("account")
        QTest.keyClick(window.open_picker.rows[0], Qt.Key.Key_4)
        self.assertEqual(window.account_id, "codex-work")

    def test_open_account_indicators_and_split_command(self):
        self.assertFalse(self.window.split_button.isVisible())
        self.assertTrue(self.window.findChild(QLabel, "empty").wordWrap())
        self.window._select_project(self.project, recent=True)
        with patch("warp.composer.window.sessions.open_accounts",
                   return_value={self.project: {"claude-work"}}):
            self.window._refresh_sessions()
        work = self.window.account_buttons["claude-work"]
        self.assertTrue(work.text().endswith("● open"))
        self.assertNotIn("\n", work.text())
        self.assertIn("Running in Warp", work.toolTip())
        self.assertNotIn("open", self.window.account_buttons["codex-personal"].text())
        self.assertNotIn("Running in Warp", self.window.account_buttons["codex-personal"].toolTip())
        self.assertTrue(self.window.split_button.isVisible())
        self.window.account_buttons["codex-personal"].click()
        self.window.split_button.click()
        command = shlex.split(self.app.clipboard().text())
        self.assertEqual(command, ["session-composer", "start", "codex-personal",
                                   "--here", "--project", str(self.project)])

    def test_project_search_survives_favorite_and_supports_keyboard_selection(self):
        self.window._select_project(self.project, recent=True)
        other = self.project.with_name("parallel docs")
        other.mkdir()
        self.window._select_project(other, recent=True)
        self.window._toggle_picker("project")
        picker = self.window.open_picker
        picker.search.setText("café")
        self.assertEqual(len(picker.rows), 1)
        self.window._project_action(self.prefs.toggle_favorite, self.project)
        self.assertIs(self.window.open_picker, picker)
        self.assertEqual(picker.search.text(), "café")
        self.assertEqual(len(picker.rows), 1)
        self.app.processEvents()
        QTest.keyClick(picker.search, Qt.Key.Key_Down)
        self.assertTrue(picker.rows[0].hasFocus())
        QTest.keyClick(picker.rows[0], Qt.Key.Key_Return)
        self.assertEqual(self.window.project, self.project)
        self.assertIsNone(self.window.open_picker)

    def test_control_enter_in_model_picker_launches_without_changing_model(self):
        self.window._select_project(self.project, recent=True)
        self.window.model = "sonnet"
        self.window._toggle_picker("model")
        default = self.window.open_picker.rows[0]
        with patch("warp.composer.window.launch") as launch:
            QTest.keyClick(default, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            self.assertTrue(self.window.pool.waitForDone(3000))
            self.app.processEvents()
        self.assertEqual(launch.call_args.kwargs["model"], "sonnet")

    def test_launch_error_keeps_prompt_then_success_persists_choices(self):
        self.window._select_project(self.project, recent=True)
        self.window.model, self.window.effort = "sonnet", "high"
        self.window.prompt.setPlainText("café 'quote'\nsecond line")
        with patch("warp.composer.window.launch", side_effect=OSError("Dispatch failed")) as launch:
            QTest.keyClick(self.window.prompt, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
            self.assertTrue(self.window.pool.waitForDone(3000))
            self.app.processEvents()
        self.assertTrue(launch.called)
        self.assertIn("Dispatch failed", self.window.status.text())
        self.assertEqual(self.window.prompt.toPlainText(), "café 'quote'\nsecond line")
        with patch("warp.composer.window.launch") as launch:
            self.window.send.click()
            self.assertTrue(self.window.pool.waitForDone(3000))
            self.app.processEvents()
        args, kwargs = launch.call_args
        self.assertEqual(args, (self.project, "claude-personal"))
        self.assertTrue(kwargs["handoff"])
        self.assertTrue(kwargs["color"])
        self.assertEqual((kwargs["model"], kwargs["effort"], kwargs["prompt"]),
                         ("sonnet", "high", "café 'quote'\nsecond line"))
        self.assertFalse(self.window.isVisible())
        self.assertEqual(self.prefs.choices("claude-personal", self.project), ["sonnet", "high"])
