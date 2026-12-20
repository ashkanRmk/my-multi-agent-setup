import os
from pathlib import Path
import tempfile
import unittest

from warp.composer.sessions import open_accounts
from warp.launch_session import load_accounts


class SessionTests(unittest.TestCase):
    def test_only_live_warp_accounts_in_the_selected_projects_are_counted(self):
        accounts, _ = load_accounts()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root / "Example API"
            child = project / "worktree"
            unrelated = root / "Other"
            child.mkdir(parents=True)
            unrelated.mkdir()

            def process(pid, cwd, provider, profile, tty=42, term=b"WarpTerminal"):
                path = root / str(pid)
                path.mkdir()
                (path / "cwd").symlink_to(cwd)
                (path / "stat").write_text(f"{pid} ({provider}) S 1 1 1 {tty}\n")
                (path / "cmdline").write_bytes(provider.encode() + b"\0")
                variable = b"CODEX_HOME" if provider == "codex" else b"CLAUDE_CONFIG_DIR"
                (path / "environ").write_bytes(
                    b"TERM_PROGRAM=" + term + b"\0" + variable + b"="
                    + os.fsencode(accounts[profile].home) + b"\0"
                )
                return path

            first = process(10, project, "claude", "claude-work")
            process(11, child, "codex", "codex-personal")
            process(12, project, "codex", "codex-work", tty=0)
            process(13, project, "claude", "claude-personal", term=b"OtherTerminal")
            process(14, unrelated, "codex", "codex-work")
            self.assertEqual(open_accounts([project, child], accounts, root),
                             {project: {"claude-work"}, child: {"codex-personal"}})
            (first / "stat").write_text("10 (claude) Z 1 1 1 42\n")
            self.assertEqual(open_accounts([project], accounts, root), {project: {"codex-personal"}})
