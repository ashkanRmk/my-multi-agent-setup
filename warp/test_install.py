import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from warp.install import install
from warp.install_state import InstalledFiles
from warp.uninstall import uninstall


class InstallerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="composer café '")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.data = self.home / "xdg data"
        tools = self.home / "tools"
        tools.mkdir()
        for provider in ("claude", "codex"):
            executable = tools / provider
            executable.write_text(
                '#!/usr/bin/env python3\nimport json, os, sys\n'
                'keys = ["CLAUDE_CONFIG_DIR", "CODEX_HOME", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN"]\n'
                'print(json.dumps([sys.argv[1:], [os.getenv(key) for key in keys]]))\n',
                encoding="utf-8",
            )
            executable.chmod(0o700)
        mime = tools / "xdg-mime"
        mime.write_text("#!/bin/sh\necho dev.warp.Warp.desktop\n", encoding="utf-8")
        mime.chmod(0o700)
        environ = patch.dict(os.environ, {
            "HOME": str(self.home),
            "XDG_DATA_HOME": str(self.data),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "MULTI_AGENT_ACCOUNTS_FILE": "",
            "PATH": f"{tools}:{os.environ['PATH']}",
            "CLAUDE_CONFIG_DIR": "/other-claude",
            "CODEX_HOME": "/other-codex",
            "OPENAI_API_KEY": "synthetic",
            "ANTHROPIC_AUTH_TOKEN": "synthetic",
        })
        environ.start()
        self.addCleanup(environ.stop)
        prepared = patch("warp.install.prepare_python", return_value=Path(sys.executable))
        prepared.start()
        self.addCleanup(prepared.stop)

    def run_install(self, *accounts, accounts_file=None):
        with contextlib.redirect_stdout(io.StringIO()):
            install(argparse.Namespace(accounts_file=accounts_file, account=accounts))

    def run_uninstall(self, dry_run=False):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            uninstall(dry_run)
        return output.getvalue()

    def test_next_steps_use_short_names_only_when_path_finds_them(self):
        def next_steps():
            with contextlib.redirect_stdout(io.StringIO()) as output:
                install(argparse.Namespace(accounts_file=None, account=["claude-personal"]))
            return output.getvalue().split("Next steps:")[1]

        local_bin = self.home / ".local/bin"
        with patch.dict(os.environ, {"PATH": f"{local_bin}:{os.environ['PATH']}"}):
            steps = next_steps()
        self.assertIn("Sign in:  claude-personal login", steps)
        self.assertIn("Open:     session-composer ", steps)
        self.assertNotIn("Add ", steps)

        steps = next_steps()
        self.assertIn(shlex.quote(str(self.data / "session-composer/bin/claude-personal")) + " login", steps)
        self.assertIn(f"Add {local_bin} to PATH", steps)

    def test_new_codex_config_starts_with_the_hud_table_and_is_removed(self):
        self.run_install("codex-work")
        config = self.home / ".codex-work/config.toml"
        self.assertTrue(config.read_text().startswith("[mcp_servers.multi-agent-indigo]\n"))
        self.run_uninstall()
        self.assertFalse(config.exists())

    def test_missing_warp_handler_stops_before_creating_install_files(self):
        (self.home / "tools/xdg-mime").write_text("#!/bin/sh\nexit 0\n")
        with self.assertRaisesRegex(RuntimeError, "warp:// desktop handler"):
            self.run_install("claude-personal")
        self.assertFalse(self.data.exists())

    def test_custom_profiles_survive_updates_and_keep_logins(self):
        from warp.composer.profiles import Profiles
        from warp.composer.state import Preferences
        from warp.launch_session import load_accounts, _request

        self.run_install()
        base, _ = load_accounts()
        prefs = Preferences()
        profiles = Profiles(base, prefs)
        for provider in ("claude", "codex"):
            key = profiles.add(provider, "Design Team")
            self.assertEqual(key, provider + "-design-team")
            account = profiles.visible[key]
            self.assertEqual(account.home.stat().st_mode & 0o777, 0o700)
            launcher = self.home / ".local/bin" / key
            args, env = json.loads(subprocess.check_output([launcher, "login"]))
            self.assertEqual(args, ["auth", "login"] if provider == "claude" else ["login"])
            self.assertIn(str(account.home), env)
            request, _ = _request(self.home, key, None, None, "", profiles.path,
                                  expected_account=account)
            self.assertEqual(request["home"], str(account.home))
        composer = self.home / ".local/bin/session-composer"
        output = subprocess.check_output([composer, "start", key, "--here"], cwd=self.home, text=True)
        self.assertIn(str(account.home), json.loads(output)[1])
        auth = account.home / "auth.json"
        auth.write_text("synthetic")
        profiles.toggle(key)
        profiles.toggle("claude-work")
        self.run_install()
        profiles = Profiles(base, prefs)
        self.assertNotIn(key, profiles.visible)
        self.assertNotIn("claude-work", profiles.visible)
        profiles.toggle(key)
        self.assertEqual(profiles.visible[key], account)
        self.run_uninstall()
        self.assertFalse(launcher.exists())
        self.assertEqual(auth.read_text(), "synthetic")
        self.run_install()
        self.assertTrue(launcher.exists())

    def test_reject_unsafe_and_duplicate_profile_names(self):
        from warp.composer.profiles import Profiles
        from warp.composer.state import Preferences
        from warp.launch_session import load_accounts

        self.run_install()
        accounts, _ = load_accounts()
        profiles = Profiles(accounts, Preferences())
        (self.home / ".claude-used").mkdir()
        for name in ("", "work", "used", "../x", "a;echo", "a" * 25):
            with self.assertRaises(ValueError):
                profiles.add("claude", name)
        profiles.add("claude", "New Client")
        with self.assertRaises(ValueError):
            profiles.add("claude", "new-client")
        for key in list(profiles.visible)[1:]:
            profiles.toggle(key)
        with self.assertRaises(ValueError):
            profiles.toggle(next(iter(profiles.visible)))

    def test_profile_auth_shortcuts(self):
        self.run_install()
        for profile in ("claude-personal", "claude-work", "codex-personal", "codex-work"):
            for args in (["login"], ["login", "--email", "test@example.org"], ["logout"],
                         ["auth", "login"], ["--", "login"], ["login help"], []):
                with self.subTest(profile=profile, args=args):
                    wrapper = self.home / ".local/bin" / profile
                    actual, env = json.loads(subprocess.check_output([wrapper, *args]))
                    claude = profile.startswith("claude-")
                    shortcut = claude and args[:1] in (["login"], ["logout"])
                    self.assertEqual(actual, ["auth", *args] if shortcut else args)
                    self.assertEqual(env[0 if claude else 1], str(self.home / ("." + profile)))

    def test_launch_team_in_installed_composer(self):
        from warp.composer.profiles import Profiles
        from warp.composer.state import Preferences
        from warp.launch_session import load_accounts

        dispatcher = self.home / "tools/xdg-open"
        dispatcher.write_text('#!/bin/sh\nprintf "%s\\n" "$1"\n')
        dispatcher.chmod(0o700)
        self.run_install()
        project = self.home / "Example & café's project"
        project.mkdir()
        prefs = Preferences()
        base, _ = load_accounts(self.data / "session-composer/app/warp/accounts.example.json")
        profiles = Profiles(base, prefs)
        left, right = base["claude-personal"], base["codex-personal"]
        with self.assertRaises(ValueError):
            prefs.save_team(project, "Personal", "side", [left, left])
        prefs.save_team(project, "Personal", "side", [left, right])
        self.assertIsNone(Preferences().selected_team(self.home))
        start = [self.home / ".local/bin/session-composer", "--team", project]
        uri = subprocess.check_output(start, text=True)
        self.assertEqual(uri, subprocess.check_output(start, text=True))
        config, = (self.data / "warp-terminal/tab_configs").glob("*.toml")
        self.assertIn(config.stem, uri)
        layout = tomllib.loads(config.read_text())
        split, *panes = layout["panes"]
        self.assertEqual(split["split"], "horizontal")
        self.assertEqual(split["children"], ["p1", "p2"])
        for index, pane in enumerate(panes):
            self.assertEqual(pane["directory"], str(project))
            args, env = json.loads(subprocess.check_output(pane["commands"][0], shell=True, cwd=project))
            self.assertEqual(args, [] if index == 0 else ["-c", "check_for_update_on_startup=false"])
            self.assertEqual(env[index], str((left, right)[index].home))
            self.assertIsNone(env[1-index])
        self.assertFalse((project / ".session-composer").exists())
        for kind, count, directions in (("single", 1, []), ("stack", 2, ["vertical"]),
                                        ("three", 3, ["horizontal", "vertical"]),
                                        ("grid", 4, ["vertical", "horizontal", "horizontal"])):
            members = list(base.values())[:count]
            prefs.save_team(project, kind, kind, members)
            link = subprocess.check_output(start, text=True).strip()
            path = config.parent / (link.split("/")[-1] + ".toml")
            nodes = tomllib.loads(path.read_text())["panes"]
            self.assertEqual([n["split"] for n in nodes if "split" in n], directions)
            self.assertEqual([n["id"] for n in nodes[-count:]], [f"p{i+1}" for i in range(count)])
            for node, member in zip(nodes[-count:], members):
                _, env = json.loads(subprocess.check_output(node["commands"][0], shell=True))
                self.assertIn(str(member.home), env)
        self.assertEqual(subprocess.check_output([*start, "--team-name", "Personal"], text=True), uri)
        for name in ("single", "stack", "three", "grid"):
            prefs.remove_team(project, name)
        self.assertEqual(Preferences().selected_team(project), "Personal")
        profiles.toggle(right.id)
        self.assertNotEqual(subprocess.run(start, capture_output=True).returncode, 0)
        extra = profiles.add("codex", "Studio")
        prefs.save_team(project, "Studio", "side", [profiles.visible[extra], left], "Personal")
        old = subprocess.run(panes[0]["commands"][0], shell=True, capture_output=True)
        self.assertNotEqual(old.returncode, 0)
        uri = subprocess.check_output(start, text=True).strip()
        custom = config.parent / (uri.split("/")[-1] + ".toml")
        command = tomllib.loads(custom.read_text())["panes"][1]["commands"][0]
        self.assertEqual(json.loads(subprocess.check_output(command, shell=True))[1][1],
                         str(profiles.visible[extra].home))
        prefs.remove_team(project, "Studio")
        self.assertNotEqual(subprocess.run(start, capture_output=True).returncode, 0)

    def test_one_command_saves_and_reopens_a_project_layout(self):
        dispatcher = self.home / "tools/xdg-open"
        dispatcher.write_text('#!/bin/sh\nprintf "%s\\n" "$1"\n')
        dispatcher.chmod(0o700)
        self.run_install()
        start = self.home / ".local/bin/session-composer"
        project = self.home / "Another project"
        project.mkdir()
        command = [start, "layout", "--name", "Another Project"]
        first = subprocess.check_output(command, cwd=project, text=True)
        second = subprocess.check_output(command, cwd=project, text=True)
        self.assertEqual(first, second)
        config, = (self.data / "warp-terminal/tab_configs").glob("*.toml")
        self.assertIn(f"warp://tab_config/{config.stem}", first)
        layout = tomllib.loads(config.read_text())
        self.assertEqual(layout["name"], "Another Project — Four Accounts")
        self.assertEqual(layout["panes"][0]["children"], ["claude", "codex"])
        leaves = layout["panes"][3:]
        self.assertEqual([pane["id"] for pane in leaves],
                         ["claude-personal", "claude-work", "codex-personal", "codex-work"])
        self.assertTrue(all(pane["directory"] == str(project) for pane in leaves))
        for pane in leaves:
            argv = shlex.split(pane["commands"][0])
            self.assertEqual(argv[:3], ["env", "-u", "NO_COLOR"])
            self.assertEqual(Path(argv[3]), self.data / "session-composer/bin" / pane["id"])
        self.assertFalse((project / ".session-composer").exists())

    def test_selected_accounts_receive_huds_and_launchers_on_repeatable_install(self):
        claude = self.home / "Claude home"
        codex = self.home / "Codex home"
        accounts_file = self.home / "my account metadata.json"
        accounts_file.write_text(json.dumps({"accounts": [
            {"id": "claude-personal", "provider": "claude", "label": "Claude Personal",
             "home": "~/Claude home"},
            {"id": "codex-work", "provider": "codex", "label": "Codex Work",
             "home": "$HOME/Codex home"},
            {"id": "claude-work", "provider": "claude", "label": "Claude Work",
             "home": "~/.claude-work"},
        ]}))
        claude.mkdir()
        codex.mkdir()
        settings = claude / "settings.json"
        settings.write_text('{"permissions":{"defaultMode":"default"}}\n')
        config = codex / "config.toml"
        initial_codex = b'# Keep this comment\nmodel = "test"\n[tui]\nstatus_line = ["model"]\n'
        config.write_bytes(initial_codex)
        credential = codex / "auth.json"
        credential.write_bytes(b'{"token":"synthetic"}')
        credential_before = credential.stat()

        self.run_install("claude-personal", "codex-work", accounts_file=accounts_file)
        self.assertFalse((self.home / ".claude-work").exists())
        self.assertFalse((self.home / ".codex-personal").exists())
        claude_config = json.loads(settings.read_text())
        self.assertEqual(claude_config["permissions"], {"defaultMode": "default"})
        self.assertIn("warp/statusline.sh", claude_config["statusLine"]["command"])
        self.assertTrue(config.read_bytes().startswith(initial_codex))
        mcp = tomllib.loads(config.read_text())["mcp_servers"]["multi-agent-indigo"]
        self.assertEqual(mcp["env"]["CODEX_HOME"], str(codex))
        self.assertEqual(credential.read_bytes(), b'{"token":"synthetic"}')
        self.assertEqual(credential.stat().st_ino, credential_before.st_ino)
        self.assertEqual(credential.stat().st_mtime_ns, credential_before.st_mtime_ns)

        self.assertFalse((self.data / "warp-terminal/tab_configs").exists())
        root = self.data / "session-composer"
        wrapper = root / "bin/codex-work"
        launcher_help = subprocess.check_output(
            [sys.executable, "-B", "-m", "warp.launch_session", "--help"], cwd=root / "app", text=True
        )
        self.assertIn("--handoff", launcher_help)
        project = self.home / "Project with spaces"
        project.mkdir()
        start = self.home / ".local/bin/session-composer"
        result = subprocess.check_output([start, "start", "codex-work", "--here"],
                                         cwd=project, text=True)
        argv, env = json.loads(result)
        self.assertIn(".session-composer/handoff.md", argv[-1])
        self.assertEqual(env, [None, str(codex), None, None])
        self.assertTrue((project / ".session-composer/handoff.md").is_file())
        argument = "café ' & $(false)"
        result = subprocess.check_output([wrapper, "--resume", argument], cwd=self.home, text=True)
        self.assertEqual(json.loads(result), [["--resume", argument], [None, str(codex), None, None]])

        tracked = (accounts_file, settings, config, wrapper)
        snapshot = [(path.read_bytes(), path.stat().st_mtime_ns) for path in tracked]
        self.run_install("claude-personal", "codex-work", accounts_file=accounts_file)
        self.assertEqual([(path.read_bytes(), path.stat().st_mtime_ns) for path in tracked], snapshot)

    def test_existing_hud_and_user_files_take_precedence(self):
        home = self.home / ".claude-work"
        home.mkdir()
        settings = home / "settings.json"
        theme = self.data / "warp-terminal/themes/multi-agent-indigo.yaml"
        theme.parent.mkdir(parents=True)
        command = self.home / ".local/bin/claude-work"
        command.parent.mkdir(parents=True)
        existing = {
            settings: b'{"statusLine":{"type":"command","command":"echo custom"}}\n',
            theme: b"# Custom theme\n",
            command: b"#!/bin/bash\necho custom launcher\n",
        }
        for path, content in existing.items():
            path.write_bytes(content)

        self.run_install("claude-work")
        for path, content in existing.items():
            self.assertEqual(path.read_bytes(), content)
        wrapper = self.data / "session-composer/bin/claude-work"
        self.assertEqual(json.loads(subprocess.check_output([wrapper], text=True))[1],
                         [str(home), None, None, None])
        self.run_uninstall()
        for path, content in existing.items():
            self.assertEqual(path.read_bytes(), content)

    def test_upgrade_retires_only_unchanged_obsolete_files(self):
        self.run_install("claude-work")
        manifest = self.data / "session-composer/installed-files.json"
        files = InstalledFiles(manifest)
        tabs = self.data / "warp-terminal/tab_configs"
        managed = tabs / "multi_agent_claude_work.toml"
        edited = tabs / "multi_agent_codex_personal.toml"
        custom = tabs / "my_tab_config_1.toml"
        registry = manifest.parent / "app/warp/project_registry/cli.py"
        self.assertFalse(registry.parent.exists())
        files.write(managed, b'original')
        files.write(edited, b'original')
        files.write(registry, b'original')
        edited.write_bytes(b'changed')
        custom.write_bytes(b'name = "Multi-Agent Development"')

        self.run_install("claude-work")
        self.assertFalse(managed.exists())
        self.assertFalse(registry.exists())
        self.assertNotIn(str(managed), InstalledFiles(manifest).hashes)
        self.assertEqual(edited.read_bytes(), b'changed')
        self.assertEqual(custom.read_bytes(), b'name = "Multi-Agent Development"')

    def test_uninstall_reverses_install_and_preserves_profile_and_project_files(self):
        claude = self.home / ".claude-personal"
        codex = self.home / ".codex-personal"
        claude.mkdir()
        codex.mkdir()
        settings = claude / "settings.json"
        original_settings = b'{\n  "effortLevel": "low"\n}\n'
        settings.write_bytes(original_settings)
        config = codex / "config.toml"
        original_config = b'# Original settings\nmodel = "test"\n'
        config.write_bytes(original_config)
        root = self.data / "session-composer"
        desktop = self.data / "applications/io.github.my-multi-agent-setup.SessionComposer.desktop"
        theme = self.data / "warp-terminal/themes/multi-agent-indigo.yaml"
        project = self.home / "project"
        project.mkdir()
        history = codex / "sessions"
        history.mkdir()
        prefs = self.home / ".config/session-composer"
        prefs.mkdir(parents=True)
        (project / ".session-composer").mkdir()
        user_files = [codex / "auth.json", claude / ".credentials.json", history / "thread.jsonl",
                      project / ".session-composer/handoff.md", prefs / "projects.json"]
        for path in user_files:
            path.write_bytes(b"synthetic user content")

        def create_venv(venv):
            executable = venv / "bin/python"
            executable.parent.mkdir(parents=True)
            executable.symlink_to(sys.executable)
            (venv / "pyvenv.cfg").write_text("synthetic")
            return executable

        with patch("warp.install.prepare_python", side_effect=create_venv):
            self.run_install("claude-personal", "codex-personal", "claude-work")
        installed_config = config.read_bytes()
        later = b'\n[tui]\nstatus_line = ["model"]\n'
        config.write_bytes(installed_config + later)
        tabs = self.data / "warp-terminal/tab_configs"
        tabs.mkdir(parents=True, exist_ok=True)

        def tab_config(launcher, digest):
            command = shlex.join([str(launcher), "--team", str(project), "--pane", "p1", "--revision", digest])
            path = tabs / f"composer_team_{digest}.toml"
            path.write_text(f'name = "t"\n[[panes]]\nid = "p1"\ncommands = [{json.dumps(command)}]\n')
            return path

        team = tab_config(root / "bin/session-composer", "a" * 20)
        foreign = tab_config(self.home / "other/session-composer", "b" * 20)
        self.assertIn(f"Would remove {team}", self.run_uninstall(dry_run=True))
        self.assertTrue(desktop.exists())
        self.assertTrue(team.exists())
        self.assertEqual(config.read_bytes(), installed_config + later)

        self.run_uninstall()
        self.assertEqual(settings.read_bytes(), original_settings)
        self.assertEqual(config.read_bytes(), original_config + later)
        self.assertEqual([path.read_bytes() for path in user_files],
                         [b"synthetic user content"] * len(user_files))
        self.assertFalse((self.home / ".claude-work/settings.json").exists())
        self.assertTrue((self.home / ".claude-work").is_dir())
        for path in (desktop, theme, root / "venv", root / "app/warp/statusline.sh",
                     self.home / ".local/bin/session-composer", team,
                     root / "install.lock", root / "teams.lock"):
            self.assertFalse(path.exists(), path)
        self.assertTrue(foreign.exists())
        self.assertIn("No Linux installation records", self.run_uninstall())

    def test_uninstall_preserves_edited_hud_and_reused_venv(self):
        root = self.data / "session-composer"
        venv = root / "venv"
        venv.mkdir(parents=True)
        extra = venv / "user-file"
        extra.write_text("user-owned")
        self.run_install("claude-work")
        settings = self.home / ".claude-work/settings.json"
        current = json.loads(settings.read_text())
        current["statusLine"]["refreshInterval"] = 60
        edited = json.dumps(current)
        settings.write_text(edited)
        theme = self.data / "warp-terminal/themes/multi-agent-indigo.yaml"
        theme.write_text("# Edited theme\n")
        self.run_uninstall()
        self.assertEqual(settings.read_text(), edited)
        self.assertEqual(theme.read_text(), "# Edited theme\n")
        self.assertEqual(extra.read_text(), "user-owned")
        self.assertTrue((root / "app/warp/statusline.sh").is_file())
        self.assertFalse((self.home / ".local/bin/session-composer").exists())

    def test_uninstall_removes_reformatted_claude_entry_and_keeps_later_settings(self):
        self.run_install("claude-work")
        settings = self.home / ".claude-work/settings.json"
        current = json.loads(settings.read_text())
        updated = {"effortLevel": "high", **current, "env": {"FIXTURE": "local"}}
        settings.write_text(json.dumps(updated, indent=4))
        self.run_uninstall()
        self.assertEqual(json.loads(settings.read_text()),
                         {"effortLevel": "high", "env": {"FIXTURE": "local"}})

    def test_uninstall_does_not_guess_ownership_for_legacy_huds(self):
        self.run_install("claude-work")
        root = self.data / "session-composer"
        (root / "installed-components.json").unlink()
        settings = self.home / ".claude-work/settings.json"
        original = settings.read_bytes()
        self.assertIn("legacy HUD", self.run_uninstall())
        self.assertEqual(settings.read_bytes(), original)
        self.assertTrue((root / "app/warp/statusline.sh").is_file())
        self.assertFalse((self.home / ".local/bin/session-composer").exists())

    def test_uninstall_preserves_a_replaced_launcher_and_its_symlink_target(self):
        self.run_install("codex-work")
        command = self.home / ".local/bin/codex-work"
        credential = self.home / ".codex-work/auth.json"
        credential.write_text("synthetic authentication")
        command.unlink()
        command.symlink_to(credential)
        self.run_uninstall()
        self.assertTrue(command.is_symlink())
        self.assertEqual(command.resolve(), credential)
        self.assertEqual(credential.read_text(), "synthetic authentication")
