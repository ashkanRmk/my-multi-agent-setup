"""Find interactive local agent processes running in Warp."""

import os
from pathlib import Path

from warp.launch_session import PROFILES


def open_accounts(projects, accounts, proc=Path("/proc")):
    """Return the account IDs observed in each registered project."""
    roots = sorted(set(projects), key=lambda path: len(path.parts), reverse=True)
    if not roots:
        return {}
    profiles = {(account.provider, os.fsencode(account.home)): account.id
                for account in accounts.values()}
    active = {}
    try:
        processes = list(proc.iterdir())
    except OSError:
        return active
    for process in processes:
        if not process.name.isdecimal():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            # /proc/PID/stat fields after the command name start at field 3.
            state, _, _, _, tty, *_ = (process / "stat").read_text().rsplit(")", 1)[1].split()
            if tty == "0" or state == "Z":
                continue
            cwd = (process / "cwd").resolve(strict=True)
            project = next((root for root in roots if cwd.is_relative_to(root)), None)
            if project is None:
                continue
            argv = (process / "cmdline").read_bytes().split(b"\0")
            executable = os.path.basename(argv[0])
            if executable in {b"node", b"nodejs"} and len(argv) > 1:
                executable = os.path.basename(argv[1]).removesuffix(b".js")
            provider = os.fsdecode(executable)
            if provider not in PROFILES:
                continue
            variable = os.fsencode(PROFILES[provider])
            keys = {b"TERM_PROGRAM", variable}
            env = dict((key, value) for entry in (process / "environ").read_bytes().split(b"\0")
                       for key, _, value in (entry.partition(b"="),) if key in keys)
            if env.get(b"TERM_PROGRAM") != b"WarpTerminal":
                continue
            account = profiles.get((provider, env.get(variable)))
            if account is not None:
                active.setdefault(project, set()).add(account)
        except (OSError, ValueError, IndexError, RuntimeError):
            continue
    return active
