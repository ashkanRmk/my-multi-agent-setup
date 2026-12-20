"""Start an interactive Claude Code or Codex session through Warp on Linux."""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from uuid import uuid4

HERE = Path(__file__).resolve().parent
PROFILES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
# Indigo's yellow is gold and closer in hue to Claude Work's orange than its pink-red.
TAB_COLORS = {"claude-personal": "magenta", "claude-work": "yellow",
              "codex-personal": "white", "codex-work": "cyan"}
AUTH_OVERRIDES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                  "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS",
                  "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
                  "OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL")
RUN_DIRECTORY = re.compile(r"(session_composer_[0-9a-f]{32})_[a-z0-9_]+")
REQUEST_LIFETIME = 24 * 60 * 60
DISPATCH_TIMEOUT = 15
HANDOFF_DIR = ".session-composer"
HANDOFF_FILE = "handoff.md"
HANDOFF_PROMPT = f"""Read {HANDOFF_DIR}/{HANDOFF_FILE} in this project before working. Use it as historical context for the current goal, completed work, decisions, checks, and next step. Check that the notes still match the working tree.

Keep that file concise and up to date at each meaningful checkpoint, including before your final reply. Record the goal, changes and decisions, checks run, blockers, and the next step. Leave out credentials, secrets, and raw conversation history."""


class LaunchError(Exception):
    """The selected session could not be prepared or started."""


@dataclass(frozen=True)
class Account:
    id: str
    provider: str
    label: str
    title: str
    home: Path
    accent: str
    badge: str = ""
    badge_background: str = ""


def load_accounts(accounts_file=None):
    """Read the display metadata and resolved homes used by the launcher."""
    from warp.files import unique_keys

    filename = Path(accounts_file or os.getenv("MULTI_AGENT_ACCOUNTS_FILE")
                    or HERE / "accounts.example.json").expanduser().resolve(strict=True)
    try:
        rows = json.loads(filename.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)["accounts"]
        if not isinstance(rows, list):
            raise ValueError
        accounts, homes = {}, set()
        for row in rows:
            key, provider, home = row["id"], row["provider"], row["home"]
            label = row.get("label") or row["title"]
            title = row.get("title") or label
            accent = row.get("accent", "#E5E7EB")
            if not isinstance(accent, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
                raise ValueError
            if (not isinstance(key, str) or not key or provider not in PROFILES
                    or not isinstance(label, str) or not label.strip()
                    or not isinstance(title, str) or not title.strip()):
                raise ValueError
            if home == "$HOME" or home.startswith("$HOME/"):
                home = str(Path.home()) + home[5:]
            home = Path(home).expanduser()
            if not home.is_absolute() or "\0" in str(home):
                raise ValueError
            home = home.resolve()
            if key in accounts or home in homes:
                raise ValueError
            if key in TAB_COLORS and provider != key.split("-", 1)[0]:
                raise ValueError
            badge = row.get("badge") or label
            background = row.get("badgeBackground") or ""
            if not isinstance(badge, str) or not isinstance(background, str):
                raise ValueError
            accounts[key] = Account(key, provider, label, title, home, accent, badge, background)
            homes.add(home)
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        raise LaunchError("Invalid account metadata or duplicate account ID/home") from None
    return accounts, filename


def _account(account_id, accounts_file):
    accounts, filename = load_accounts(accounts_file)
    if account_id not in accounts and filename == HERE / "accounts.example.json":
        from warp.files import xdg_root

        custom = xdg_root("XDG_CONFIG_HOME", ".config") / "session-composer/profiles.json"
        if custom.is_file():
            accounts, filename = load_accounts(custom)
    if account_id not in accounts:
        raise LaunchError("Selected account is absent from the account metadata")
    return accounts[account_id], filename


def _project_prompt(cwd, prompt):
    folder = cwd / HANDOFF_DIR
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name, initial in ((".gitignore", b"*\n"), (HANDOFF_FILE, b"")):
                try:
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600,
                                 dir_fd=directory)
                except FileExistsError:
                    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        raise LaunchError(f"{folder / name} must be a regular file")
                    continue
                with os.fdopen(fd, "wb") as file:
                    file.write(initial)
        finally:
            os.close(directory)
    except OSError as exc:
        raise LaunchError(f"Could not prepare the project handoff. {exc}") from exc
    task = prompt if prompt.strip() else (
        "If the handoff has an unfinished task, continue from its next step. "
        "Otherwise, ask me what to work on."
    )
    return f"{HANDOFF_PROMPT}\n\n{task}"


def _request(project, account_id, model, effort, prompt, accounts_file,
             expected_account=None, handoff=False):
    from warp.files import project_directory

    cwd = project_directory(project)
    account, filename = _account(account_id, accounts_file)
    if expected_account is not None and account != expected_account:
        raise LaunchError("Account metadata changed. Reopen Session Composer before launching.")
    provider, home = account.provider, account.home
    if not home.is_dir():
        raise LaunchError("Selected account home is unavailable. Set up that profile first.")
    binary = shutil.which(provider)
    if binary is None:
        raise LaunchError(f"{provider} executable unavailable on PATH")
    argv = [os.path.abspath(binary)]
    if model is not None:
        if not model or model.startswith("-") or "\0" in model:
            raise LaunchError("Invalid model")
        argv.extend(("--model", model))
    if effort is not None:
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", effort):
            raise LaunchError("Invalid reasoning effort")
        argv.extend(("--effort", effort) if provider == "claude"
                    else ("-c", f'model_reasoning_effort="{effort}"'))
    if "\0" in prompt:
        raise LaunchError("The initial prompt contains a NUL character")
    if handoff:
        prompt = _project_prompt(cwd, prompt)
    if prompt.strip():
        argv.extend(("--", prompt))
    return {
        "argv": argv, "cwd": str(cwd), "home": str(home),
        "variable": PROFILES[provider], "accounts_file": str(filename),
    }, f"{cwd.name or cwd} · {account.title}"


def _run(request):
    home, cwd = Path(request["home"]), Path(request["cwd"])
    if not home.is_dir() or home.resolve(strict=True) != home:
        raise LaunchError("Selected account home changed or is unavailable")
    if cwd.resolve(strict=True) != cwd:
        raise LaunchError("Selected project directory changed")
    os.chdir(cwd)
    env = account_environment(
        request["variable"], request["home"], request["accounts_file"]
    )
    if request.get("color") is True:
        env.pop("NO_COLOR", None)
    elif request.get("color") is False:
        env["NO_COLOR"] = "1"
    os.execve(request["argv"][0], request["argv"], env)


def account_environment(variable, home, accounts_file):
    env = os.environ.copy()
    for key in (*PROFILES.values(), *AUTH_OVERRIDES):
        env.pop(key, None)
    env[variable] = str(home)
    env["MULTI_AGENT_ACCOUNTS_FILE"] = str(accounts_file)
    return env


def request_directory(payload):
    match = RUN_DIRECTORY.fullmatch(payload.parent.name)
    if payload.name != "request.json" or not payload.is_absolute() or match is None:
        raise LaunchError("Invalid pending request path")
    info = payload.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise LaunchError("Pending request directory is not private")
    return match[1]


def _consume(payload, config=None, *, expired=False):
    stem = request_directory(payload)
    if expired and time.time() - payload.parent.stat().st_mtime < REQUEST_LIFETIME:
        return

    def checked_config(path):
        if (not path.is_absolute() or path.name != stem + ".toml"
                or path.parent.name != "tab_configs"
                or path.parent.parent.name not in {"warp-terminal", "warp-terminal-preview"}):
            raise LaunchError("Invalid pending tab configuration path")
        return path

    if config is not None:
        config = checked_config(config)
    fd = os.open(payload, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LaunchError("Pending request file is not private")
        payload.unlink()
        try:
            request = json.load(handle)
            if config is None:
                # Previously generated requests carry the tab path only in JSON.
                config = checked_config(Path(request["tab_config"]))
        finally:
            if config is not None:
                config.unlink(missing_ok=True)
            payload.parent.rmdir()
    if not expired:
        _run(request)


def _expire_requests(directory):
    for path in directory.glob("session_composer_*"):
        try:
            _consume(path / "request.json", expired=True)
        except (OSError, ValueError, KeyError, TypeError, LaunchError):
            continue


def _toml_string(value):
    # JSON's common escapes also work in TOML basic strings. Avoid JSON-only
    # surrogate pairs by writing Unicode directly.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


def _literal_warp_value(value):
    return "{{" not in value and all(unicodedata.category(char) not in {"Cc", "Cs"} for char in value)


def open_layout(project, name=None):
    """Save and open one Warp layout backed by the installed account launchers."""
    from warp.files import project_directory, xdg_root

    cwd = project_directory(project)
    folder_name = cwd.name or "Project"
    name = (name if name is not None else folder_name[0].upper() + folder_name[1:]).strip()
    bin_dir = HERE.parents[1] / "bin"
    accounts = tuple(TAB_COLORS)
    commands = {account: shlex.join(("env", "-u", "NO_COLOR", str(bin_dir / account)))
                for account in accounts}
    if not name or not all(map(_literal_warp_value, (name, str(cwd), *commands.values()))):
        raise LaunchError("Use a project path and name without control characters or '{{'")
    if missing := [key for key in accounts
                   if not (bin_dir / key).is_file() or not os.access(bin_dir / key, os.X_OK)]:
        raise LaunchError("Install these account launchers first: " + ", ".join(missing))

    lines = [f"name = {_toml_string(name + ' — Four Accounts')}",
             f"title = {_toml_string(name + ' · Four Accounts')}", 'color = "magenta"']
    for pane, direction, children in (("layout", "vertical", ("claude", "codex")),
                                      ("claude", "horizontal", accounts[:2]),
                                      ("codex", "horizontal", accounts[2:])):
        lines += ["", "[[panes]]", f'id = "{pane}"', f'split = "{direction}"',
                  f"children = {json.dumps(children)}"]
    for account, command in commands.items():
        lines += ["", "[[panes]]", f'id = "{account}"', 'type = "terminal"', 'shell = "bash"',
                  f"directory = {_toml_string(str(cwd))}", f"commands = [{_toml_string(command)}]"]
        if account == "codex-personal":
            lines.append("is_focused = true")

    tabs = xdg_root("XDG_DATA_HOME", ".local/share") / "warp-terminal/tab_configs"
    tabs.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:48] or "project"
    digest = hashlib.sha256(os.fsencode(cwd) + b"\0" + name.encode()).hexdigest()[:12]
    legacy = tabs / f"{slug}_four_accounts.toml"
    content = "\n".join(lines) + "\n"
    if (not legacy.is_symlink() and legacy.is_file()
            and legacy.read_text() == content.replace('id = "layout"', f'id = "{slug}"', 1)):
        config = legacy
    else:
        config = tabs / f"{slug}_{digest}_four_accounts.toml"
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=tabs,
                                         prefix=".layout_", delete=False) as handle:
            staged = Path(handle.name)
            handle.write(content)
        try:
            try:
                os.link(staged, config)
            except FileExistsError:
                if config.is_symlink() or not config.is_file() or config.read_text() != content:
                    raise LaunchError(f"A different layout already uses {config.name}. Choose another name.")
        finally:
            staged.unlink(missing_ok=True)
    subprocess.run(["xdg-open", f"warp://tab_config/{config.stem}"],
                   check=True, timeout=DISPATCH_TIMEOUT)
    return config


def launch(project, account_id, *, model=None, effort=None, prompt="",
           accounts_file=None, preview=False, expected_account=None, handoff=False, color=None):
    """Request a named Warp tab. Return its URI and paths for pending cleanup."""
    from warp.files import xdg_root

    request, title = _request(project, account_id, model, effort, prompt,
                              accounts_file, expected_account, handoff)
    if color is not None:
        request["color"] = color
    title = "".join(c if unicodedata.category(c) not in {"Cc", "Cf", "Cs"} else " "
                    for c in title)
    title = title.replace("{{", "｛｛").replace("}}", "｝｝")
    data_home = xdg_root("XDG_DATA_HOME", ".local/share")
    edition = "-preview" if preview else ""
    tabs = data_home / f"warp-terminal{edition}" / "tab_configs"
    tabs.mkdir(parents=True, exist_ok=True)
    stem = "session_composer_" + uuid4().hex
    config = tabs / (stem + ".toml")
    uri = f"warp{'preview' if preview else ''}://tab_config/{stem}"
    temp = Path(tempfile.gettempdir())
    _expire_requests(temp)
    run_dir = Path(tempfile.mkdtemp(prefix=stem + "_", dir=temp))
    payload = run_dir / "request.json"
    pending = None
    published = False
    try:
        request["tab_config"] = str(config)
        fd = os.open(payload, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(request, handle)
        # Only the interpreter, this file and the private request path enter
        # Bash. The project and all agent arguments travel in the request.
        command = shlex.join([sys.executable, "-IB", str(HERE / Path(__file__).name),
                              "--run-request", str(payload), str(config)])
        if any(c in command for c in "\r\n") or "{{" in command:
            raise LaunchError("Warp startup command paths cannot contain line breaks or '{{'")
        tab_color = TAB_COLORS.get(account_id)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=tabs,
                                         prefix=".session_composer_", delete=False) as handle:
            pending = Path(handle.name)
            handle.write(f"name = {_toml_string(title)}\ntitle = {_toml_string(title)}\n")
            if tab_color:
                handle.write(f'color = "{tab_color}"\n')
            handle.write('[[panes]]\nid = "main"\ntype = "terminal"\nshell = "bash"\n')
            cwd = request["cwd"]
            if _literal_warp_value(cwd):
                handle.write(f"directory = {_toml_string(cwd)}\n")
            handle.write(f'commands = [{_toml_string(command)}]\nis_focused = true\n')
        os.link(pending, config)
        published = True
        pending.unlink()
        subprocess.run(["xdg-open", uri], check=True, timeout=DISPATCH_TIMEOUT)
    except BaseException:
        if published:
            config.unlink(missing_ok=True)
        payload.unlink(missing_ok=True)
        try:
            run_dir.rmdir()
        except FileNotFoundError:
            pass
        raise
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)
    return uri, config, payload


def main():
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--run-request":
        try:
            _consume(*(Path(arg) for arg in sys.argv[2:]))
        except (OSError, LaunchError, ValueError, KeyError, TypeError, RuntimeError):
            print("Session Composer could not start the pending request.", file=sys.stderr)
            return 1
        return 0

    if not __package__:
        # The public direct-script entry point needs the checkout import root.
        sys.path.insert(0, str(HERE.parent))
    if sys.argv[1:2] == ["--layout"]:
        parser = argparse.ArgumentParser(prog="session-composer layout",
                                         description="Save and open a four-account Warp layout.")
        parser.add_argument("--project", default=".")
        parser.add_argument("--name", help="display name (defaults to the folder name)")
        args = parser.parse_args(sys.argv[2:])
        try:
            print(f"Saved Warp layout: {open_layout(args.project, args.name)}")
        except (LaunchError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            parser.exit(1, f"Session Composer: {exc}\n")
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account", help="exact account ID from the account metadata")
    parser.add_argument("--project", default=".")
    parser.add_argument("--model")
    parser.add_argument("--effort")
    parser.add_argument("--prompt-stdin", action="store_true", help="read the initial prompt from stdin")
    parser.add_argument("--handoff", action="store_true", help="continue from shared project notes")
    parser.add_argument("--color", action=argparse.BooleanOptionalAction,
                        help="enable or disable terminal colors for this session")
    parser.add_argument("--accounts-file")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--preview", action="store_true", help="target Warp Preview")
    destination.add_argument("--here", action="store_true", help="run in the current terminal")
    args = parser.parse_args()
    prompt = sys.stdin.read() if args.prompt_stdin else ""
    try:
        if args.here:
            request, _ = _request(args.project, args.account, args.model, args.effort,
                                  prompt, args.accounts_file, handoff=args.handoff)
            if args.color is not None:
                request["color"] = args.color
            _run(request)
        else:
            uri, config, payload = launch(args.project, args.account, model=args.model,
                                          effort=args.effort, prompt=prompt,
                                          accounts_file=args.accounts_file, preview=args.preview,
                                          handoff=args.handoff, color=args.color)
            print(f"Requested {uri}\nPending files until Warp starts the command:\n{config}\n{payload}")
    except (LaunchError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Session Composer: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
