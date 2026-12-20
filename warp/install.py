"""Install the Linux/Warp integration into the current user's home."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tomllib

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from warp.files import file_lock, replace_file, xdg_root
from warp.install_state import (
    InstalledFiles, SERVER, SOURCE, custom_profile_id, references_runtime, runtime_files, venv_inventory,
)
from warp.launch_session import (
    AUTH_OVERRIDES, PROFILES, TAB_COLORS, LaunchError, _toml_string, load_accounts,
)

QT_REQUIREMENT = "PySide6-Essentials==6.12.1"
VENV_CHECK = """
from pathlib import Path
import sys
assert sys.version_info >= (3, 11) and sys.prefix != sys.base_prefix
assert Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve()
"""
QT_CHECK = VENV_CHECK + "from PySide6 import QtCore, QtGui, QtNetwork, QtSvg, QtTest, QtWidgets"


def require_program(name):
    result = shutil.which(name)
    if result is None:
        raise RuntimeError(f"Install {name} and make it available on PATH")
    return os.path.abspath(result)


def prepare_python(venv):
    if venv.is_symlink():
        raise RuntimeError("Composer venv must be a local virtual environment directory")
    python = venv / "bin/python"
    pending = venv / ".composer-install-pending"
    if venv.exists():
        if not python.is_file() or not (venv / "pyvenv.cfg").is_file():
            raise RuntimeError(f"Existing path {venv} is not a Composer virtual environment")
        probe = subprocess.run([python, "-IB", "-c", QT_CHECK, venv], capture_output=True)
        if probe.returncode == 0:
            pending.unlink(missing_ok=True)
            print("Using existing Composer virtual environment")
            return python
        if not pending.is_file():
            raise RuntimeError(f"Existing Composer venv at {venv} needs Python 3.11+ and PySide6. "
                               "Repair it or move it aside before reinstalling.")

    uv = require_program("uv")
    if not venv.exists():
        print("Creating an isolated Python 3.11 Composer environment", flush=True)
        subprocess.run([uv, "venv", "--python", "3.11", venv], check=True)
        pending.touch(mode=0o600)
    subprocess.run([python, "-IB", "-c", VENV_CHECK, venv], check=True)
    subprocess.run([uv, "pip", "install", "--python", python, QT_REQUIREMENT], check=True)
    subprocess.run([python, "-IB", "-c", QT_CHECK, venv], check=True)
    pending.unlink()
    return python


def configure_hud(account, python, app, metadata, files):
    """Add only the installer setting. Preserve existing file text and mode."""
    claude = account.provider == "claude"
    path = account.home / ("settings.json" if claude else "config.toml")
    if path.resolve() != path or (path.exists() and not path.is_file()):
        print(f"{account.id}: kept existing {path.name} link or special file")
        return
    original = path.read_bytes() if path.exists() else None
    content = original.decode("utf-8") if original is not None else ("{}\n" if claude else "")

    def remember_existing(value):
        if (str(path) not in files.components["huds"]
                and references_runtime(value, app.parents[1])):
            files.components["huds"][str(path)] = {"provider": account.provider, "external": True}
            files.save_components()

    if claude:
        settings = json.loads(content)
        if not isinstance(settings, dict):
            raise ValueError
        if "statusLine" in settings:
            remember_existing(settings["statusLine"])
            print(f"{account.id}: kept existing Claude status line")
            return
        command = shlex.join(("env", f"MULTI_AGENT_ACCOUNTS_FILE={metadata}",
                              "bash", str(app / "statusline.sh")))
        value = json.dumps(dict(type="command", command=command, refreshInterval=30))
        end = content.rfind("}")
        before = content[:end].rstrip()
        comma = "," if settings else ""
        fragment = f'{comma}\n  "statusLine": {value}\n'
        updated = before + fragment + content[len(before):]
        json.loads(updated)
    else:
        settings = tomllib.loads(content)
        servers = settings.get("mcp_servers", {})
        if not isinstance(servers, dict):
            raise ValueError
        if SERVER in servers:
            remember_existing(servers[SERVER])
            print(f"{account.id}: kept existing Codex MCP server {SERVER}")
            return
        table = "mcp_servers." + SERVER
        separator = "\n\n" if content.strip() else ""
        fragment = (
            f"{separator}[{table}]\n"
            f"command = {_toml_string(str(python))}\n"
            f'args = ["-IBu", {_toml_string(str(app / "codex/statusline.py"))}]\n'
            f"\n[{table}.env]\n"
            f"CODEX_HOME = {_toml_string(str(account.home))}\n"
            f"MULTI_AGENT_ACCOUNTS_FILE = {_toml_string(str(metadata))}\n"
        )
        updated = content + fragment
        tomllib.loads(updated)
    if path.resolve() != path or (path.read_bytes() if path.exists() else None) != original:
        raise RuntimeError("profile settings changed during installation")
    mode = stat.S_IMODE(path.stat().st_mode) if original is not None else 0o600
    installed = updated.encode("utf-8")
    files.components["huds"][str(path)] = {
        "provider": account.provider,
        "fragment": fragment,
        "value": json.loads(value) if claude else tomllib.loads(fragment)["mcp_servers"][SERVER],
        "created": original is None,
        "mode": mode,
        "installed_sha": hashlib.sha256(installed).hexdigest(),
    }
    files.save_components()
    replace_file(path, installed, mode)
    print(f"{account.id}: added {'Claude HUD' if claude else 'Codex HUD provider'}")


def desktop_exec(path):
    # The desktop entry string layer unescapes before the Exec argument layer.
    escapes = {character: "\\" * 2 + character for character in '"`$'}
    escapes.update({"\\": "\\" * 4, "%": "%%"})
    value = str(path).translate(str.maketrans(escapes))
    return f'"{value}"'


def composer_launcher(python, app, metadata, directories):
    search_path = shlex.quote(":".join(directories))
    composer = shlex.join((str(python), "-B", "-m", "warp.composer",
                           "--accounts-file", str(metadata)))
    start = shlex.join((str(python), "-IB", str(app / "launch_session.py"),
                        "--accounts-file", str(metadata), "--handoff", "--color"))
    layout = shlex.join((str(python), "-IB", str(app / "launch_session.py"), "--layout"))
    return (
        f'#!/usr/bin/env bash\nset -e\nexport PATH={search_path}:"$PATH"\n'
        'unset PYTHONHOME PYTHONPATH\n'
        'if [[ ${1:-} == start ]]; then\n'
        f'    shift\n    exec {start} "$@"\n'
        'elif [[ ${1:-} == layout ]]; then\n'
        f'    shift\n    exec {layout} "$@"\n'
        'fi\n'
        f'cd -- {shlex.quote(str(app.parent))}\nexec {composer} "$@"\n'
    ).encode()


CLAUDE_AUTH_SHORTCUTS = 'case "${1-}" in login|logout) set -- auth "$@" ;; esac\n'


def install(args):
    if sys.platform != "linux":
        raise RuntimeError("The Warp installer requires Linux")
    chosen, _ = load_accounts(args.accounts_file)
    selection = args.account or list(chosen)
    if not selection or any(key not in chosen or key not in TAB_COLORS for key in selection):
        raise RuntimeError("Select known account IDs present in the account metadata")
    accounts = [chosen[key] for key in dict.fromkeys(selection)]
    binaries = {provider: require_program(provider) for provider in
                sorted({account.provider for account in accounts})}
    tools = [require_program(name) for name in ("bash", "xdg-open", "xdg-mime")]
    if "claude" in binaries:
        tools.append(require_program("jq"))
    mime = subprocess.run([tools[2], "query", "default", "x-scheme-handler/warp"],
                          capture_output=True, text=True, check=True)
    if not mime.stdout.strip():
        raise RuntimeError("Install Warp Stable and register its warp:// desktop handler")

    data = xdg_root("XDG_DATA_HOME", ".local/share").resolve()
    root = data / "session-composer"
    if any(char in str(root) for char in ("\r", "\n")) or "{{" in str(root):
        raise RuntimeError("The Composer data path cannot contain line breaks or '{{'")
    if root.is_symlink():
        raise RuntimeError("Composer installation directory is a symbolic link")
    with file_lock(root / "install.lock"):
        install_files(accounts, binaries, tools, root)


def install_files(accounts, binaries, tools, root):
    app = root / "app/warp"
    metadata = app / "accounts.example.json"
    local_bin = (Path.home() / ".local/bin").resolve()
    files = InstalledFiles(root / "installed-files.json")
    venv = root / "venv"
    new_venv = not venv.exists()
    if not files.components_path.exists():
        files.save_components()
    python = prepare_python(venv)
    if new_venv and venv.is_dir():
        files.components["venv"] = venv_inventory(venv)
        files.save_components()
    for relative in runtime_files():
        files.write(app / relative, (SOURCE / relative).read_bytes(), required=True)

    selected = [
        {"id": a.id, "provider": a.provider, "label": a.label, "title": a.title,
         "home": str(a.home), "accent": a.accent, "badge": a.badge,
         "badgeBackground": a.badge_background}
        for a in accounts
    ]
    files.write(metadata, (json.dumps({"accounts": selected}, indent=2) + "\n").encode(),
                0o600, required=True)

    directories = dict.fromkeys(str(Path(binary).parent) for binary in (*binaries.values(), *tools))
    search_path = shlex.quote(":".join(directories))
    header = f'#!/usr/bin/env bash\nset -e\nexport PATH={search_path}:"$PATH"\n'
    composer = root / "bin/session-composer"
    contents = composer_launcher(python, app, metadata, directories)
    files.write(composer, contents, 0o755, required=True)
    files.write(local_bin / composer.name, contents, 0o755)

    data = root.parent
    warp_data = data / "warp-terminal"
    theme = SOURCE / "themes/multi-agent-indigo.yaml"
    files.write(warp_data / "themes" / theme.name, theme.read_bytes())
    for account in accounts:
        account.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        if account.home.resolve(strict=True) != account.home:
            raise LaunchError(f"{account.id} profile directory changed during installation")
        install_profile(account, binaries[account.provider], header, root, metadata, files, python)

    # Recreate user launchers after uninstall, without copying profiles into
    # the installer-owned account list or changing an existing custom command.
    custom = xdg_root("XDG_CONFIG_HOME", ".config") / "session-composer/profiles.json"
    if custom.is_file():
        for key, account in load_accounts(custom)[0].items():
            if (not custom_profile_id(key) or key in TAB_COLORS
                    or not key.startswith(account.provider + "-")
                    or account.home != Path.home() / f".{key}" or not account.home.is_dir()
                    or account.provider not in binaries):
                continue
            install_profile(account, binaries[account.provider], header, root, custom, files, python)

    desktop = (
        "[Desktop Entry]\nType=Application\nName=Session Composer\n"
        "Comment=Start a Claude Code or Codex session in Warp\n"
        f"Exec={desktop_exec(composer)}\n"
        "Icon=utilities-terminal\nTerminal=false\nCategories=Development;\n"
    )
    files.write(data / "applications/io.github.my-multi-agent-setup.SessionComposer.desktop",
                desktop.encode())
    files.remove_obsolete()
    print_next_steps(accounts, local_bin, root)
    print("In Warp, select the Multi-Agent Indigo theme.")
    if "codex" in binaries:
        print("In each new Codex profile, use /statusline to select Multi-Agent Indigo if needed.")


def command_name(local_bin, root, name):
    """Use the short name when PATH finds the copy this install wrote to local_bin."""
    found = shutil.which(name)
    command = local_bin / name
    try:
        if (found and Path(found).resolve() == command.resolve()
                and command.read_bytes() == (root / "bin" / name).read_bytes()):
            return name
    except OSError:
        pass
    return shlex.quote(str(root / "bin" / name))


def print_next_steps(accounts, local_bin, root):
    names = [command_name(local_bin, root, account.id) for account in accounts]
    composer = command_name(local_bin, root, "session-composer")
    print("\nInstalled. Next steps:")
    for name in names:
        print(f"  Sign in:  {name} login")
    print(f"  Open:     {composer}   (or Session Composer in your application menu)")
    if composer != "session-composer" or any(n != a.id for n, a in zip(names, accounts)):
        print(f"  Add {local_bin} to PATH to use the short command names.")


def install_profile(account, binary, header, root, metadata, files, python):
    app = root / "app/warp"
    local_bin = (Path.home() / ".local/bin").resolve()
    variable = PROFILES[account.provider]
    home = shlex.quote(str(account.home))
    provider = shlex.quote(binary)
    wrapper = root / "bin" / account.id
    contents = (header + "unset " + " ".join((*PROFILES.values(), *AUTH_OVERRIDES)) + "\n"
                f'[[ $(cd -P -- {home} 2>/dev/null && pwd -P) == {home} ]] || '
                '{ printf "%s\\n" "Selected account home changed or is unavailable." >&2; exit 1; }\n'
                f"export {variable}={home}\n"
                f"export MULTI_AGENT_ACCOUNTS_FILE={shlex.quote(str(metadata))}\n"
                f"{CLAUDE_AUTH_SHORTCUTS if account.provider == 'claude' else ''}"
                f'exec {provider} "$@"\n').encode()
    files.write(wrapper, contents, 0o755, required=True)
    files.write(local_bin / account.id, contents, 0o755)

    try:
        configure_hud(account, python, app, metadata, files)
    except (OSError, ValueError, RuntimeError):
        print(f"{account.id}: could not safely add the HUD to the existing profile settings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", action="append", choices=TAB_COLORS,
                        help="install this account; repeat to select multiple (default: all in metadata)")
    parser.add_argument("--accounts-file", type=Path, help="custom account metadata")
    args = parser.parse_args()
    try:
        install(args)
    except (LaunchError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Linux installer: {exc}\n")


if __name__ == "__main__":
    main()
