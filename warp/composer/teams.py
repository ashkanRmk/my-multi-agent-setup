"""Saved project teams. Start interactive sessions without submitting a task."""

import hashlib
import json
import shlex
import subprocess

from warp.files import file_lock, project_directory, replace_file, xdg_root
from warp.launch_session import (
    DISPATCH_TIMEOUT, LaunchError, _literal_warp_value, _request, _run, _toml_string, load_accounts,
)
from .profiles import Profiles
from .state import Preferences


def split_tree(layout):
    if layout == "single":
        return []
    if layout in ("side", "stack"):
        return [("layout", "horizontal" if layout == "side" else "vertical", ["p1", "p2"])]
    if layout == "three":
        return [("layout", "horizontal", ["p1", "column"]),
                ("column", "vertical", ["p2", "p3"])]
    return [("layout", "vertical", ["top", "bottom"]),
            ("top", "horizontal", ["p1", "p2"]),
            ("bottom", "horizontal", ["p3", "p4"])]


def run_team(project, metadata, preview=False, pane=None, revision=None, name=None):
    """Validate all profiles before opening Warp and again when each pane starts."""
    project = project_directory(project)
    prefs = Preferences()
    base, metadata = load_accounts(metadata)
    profiles = Profiles(base, prefs)
    name = name or prefs.selected_team(project)
    team = prefs.teams(project).get(name)
    if not team:
        raise LaunchError("Team unavailable. Select or add a team in Session Composer.")
    members = team["members"]
    layout = team["layout"]
    requests = []
    for key, home in members:
        account = profiles.visible.get(key)
        if not account or str(account.home) != home:
            raise LaunchError(f"Restore {key} or edit this project's team before launching.")
        source = profiles.path if key in profiles.extra else metadata
        request, _ = _request(project, key, None, None, "", source, expected_account=account)
        # Keep unattended team starts at the prompt without editing user settings.
        if account.provider == "codex":
            request["argv"].extend(("-c", "check_for_update_on_startup=false"))
        request["color"] = True
        requests.append(request)

    identity = json.dumps([str(project), name, layout, members, str(metadata)]).encode()
    digest = hashlib.sha256(identity).hexdigest()[:20]
    sides = [f"p{i + 1}" for i in range(len(members))]
    if pane is not None:
        # Keep old two-pane Warp shortcuts pinned to their original profiles.
        if pane in ("left", "right") and layout == "side":
            legacy = json.dumps([str(project), members, str(metadata)]).encode()
            digest = hashlib.sha256(legacy).hexdigest()[:20]
            pane = "p1" if pane == "left" else "p2"
        if revision != digest or pane not in sides:
            raise LaunchError("The saved team changed. Launch the current team from Composer.")
        return _run(requests[sides.index(pane)])

    title = f"{project.name or 'Project'} · {name}"
    launcher = profiles.root / "bin/session-composer"
    if not launcher.is_file():
        raise LaunchError("Install Session Composer to launch a team.")
    lines = [f"name = {_toml_string(title)}", f"title = {_toml_string(title)}",
             'color = "magenta"']
    for node, direction, children in split_tree(layout):
        lines.extend(["", "[[panes]]", f'id = "{node}"', f'split = "{direction}"',
                      f"children = {json.dumps(children)}"])
    for side in sides:
        command = shlex.join([str(launcher), "--accounts-file", str(metadata), "--team",
                              str(project), f"--team-name={name}", "--pane", side, "--revision", digest])
        if not all(map(_literal_warp_value, (title, command))):
            raise LaunchError("Team names and paths cannot contain control characters or '{{'.")
        lines.extend(["", "[[panes]]", f'id = "{side}"', 'type = "terminal"', 'shell = "bash"',
                      f"directory = {_toml_string(str(project))}",
                      f"commands = [{_toml_string(command)}]"])
        if side == "p1":
            lines.append("is_focused = true")

    edition = "-preview" if preview else ""
    tabs = xdg_root("XDG_DATA_HOME", ".local/share") / f"warp-terminal{edition}/tab_configs"
    config = tabs / f"composer_team_{digest}.toml"
    content = ("\n".join(lines) + "\n").encode()
    with file_lock(profiles.root / "teams.lock"):
        if config.is_symlink() or (config.exists() and config.read_bytes() != content):
            raise LaunchError(f"Existing Warp layout differs. Check {config.name}.")
        if not config.exists():
            replace_file(config, content)
    subprocess.run(["xdg-open", f"warp{edition}://tab_config/{config.stem}"],
                   check=True, timeout=DISPATCH_TIMEOUT)
    return config
