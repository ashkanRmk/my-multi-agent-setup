"""User-created profiles live separately from installer-owned metadata."""

import hashlib
import json
from pathlib import Path
import re
import shutil

from warp.files import atomic_json, file_lock, unique_keys, xdg_root
from warp.install import install_profile, require_program
from warp.install_state import InstalledFiles, custom_profile_id
from warp.launch_session import Account, LaunchError, TAB_COLORS, load_accounts

COLORS = {"claude": "#E58B64", "codex": "#75D6C1"}


class Profiles:
    def __init__(self, base, prefs):
        self.base = dict(base)
        self.path = prefs.path.with_name("profiles.json")
        self.root = xdg_root("XDG_DATA_HOME", ".local/share").resolve() / "session-composer"
        self.extra = {}
        self.hidden = set()
        if self.path.exists():
            self.extra, _ = load_accounts(self.path)
            data = json.loads(self.path.read_text(), object_pairs_hook=unique_keys)
            hidden = data.get("hidden", [])
            if not isinstance(hidden, list) or not all(isinstance(k, str) for k in hidden):
                raise LaunchError("Invalid hidden account list.")
            self.hidden = set(hidden)
            for key, account in self.extra.items():
                if (not custom_profile_id(key) or key in TAB_COLORS
                        or not key.startswith(account.provider + "-")
                        or account.home != Path.home() / f".{key}"):
                    raise LaunchError("Unexpected custom profile name or folder.")
            if self.base.keys() & self.extra.keys() or (
                {a.home for a in base.values()} & {a.home for a in self.extra.values()}
            ):
                raise LaunchError("A custom profile conflicts with an installed account.")
        if not self.visible:
            # A reinstall can select a different subset of built-in accounts.
            self.hidden.discard(next(iter(self.base)))

    @property
    def all(self):
        return {**self.base, **self.extra}

    @property
    def visible(self):
        return {k: a for k, a in self.all.items() if k not in self.hidden}

    def _save(self, extra, hidden):
        rows = [dict(id=a.id, provider=a.provider, label=a.label, home=str(a.home),
                     accent=a.accent, badge=a.badge) for a in extra.values()]
        atomic_json(self.path, {"accounts": rows, "hidden": sorted(hidden)}, indent=2)
        self.extra, self.hidden = extra, hidden

    def toggle(self, key):
        if key not in self.all:
            raise ValueError("Unknown account.")
        if key in self.visible and len(self.visible) == 1:
            raise ValueError("Add or restore another account first.")
        self._save(self.extra, self.hidden ^ {key})

    def add(self, provider, name):
        name = name.strip()
        if provider not in COLORS or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 -]{0,23}", name):
            raise ValueError("Use 1–24 letters, numbers, spaces or hyphens. Start with a letter or number.")
        key = provider + "-" + re.sub(r"[ -]+", "-", name.lower())
        if key in self.hidden:
            raise ValueError("This account is hidden. Restore it from the list.")
        if key in self.all or key in TAB_COLORS:
            raise ValueError("This name is already in use or reserved.")
        binary = require_program(provider)
        label = f"{provider.title()} {name}"
        home = Path.home() / f".{key}"
        account = Account(key, provider, label, label, home, COLORS[provider], name.upper())
        root = self.root
        python = root / "venv/bin/python"
        if not (root / "installed-files.json").is_file() or root.is_symlink():
            raise ValueError("Install Session Composer before adding accounts.")
        with file_lock(root / "install.lock"):
            files = InstalledFiles(root / "installed-files.json")
            paths = [root / "bin" / key, Path.home() / ".local/bin" / key]
            if shutil.which(key) or any(p.exists() or p.is_symlink() for p in paths):
                raise ValueError(f"Command {key} already exists. Choose another name.")
            if home.exists() or home.is_symlink() or home in {a.home for a in self.all.values()}:
                raise ValueError("This profile folder already exists. Choose another name.")
            home.mkdir(mode=0o700)
            try:
                install_profile(account, binary, "#!/usr/bin/env bash\nset -e\n",
                                root, self.path, files, python)
                self._save({**self.extra, key: account}, self.hidden)
            except Exception:
                # Only undo new, unchanged launchers. Never delete profile data.
                for path in paths:
                    if (not path.is_symlink() and path.is_file() and
                            files.hashes.get(str(path)) == hashlib.sha256(path.read_bytes()).hexdigest()):
                        path.unlink()
                        del files.hashes[str(path)]
                files.save_files()
                raise
        return key
