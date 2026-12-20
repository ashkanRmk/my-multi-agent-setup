"""Files and profile settings owned by the Linux installer."""

import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import stat

from warp.files import atomic_json, replace_file, unique_keys

SOURCE = Path(__file__).resolve().parent
SERVER = "multi-agent-indigo"


def custom_profile_id(key):
    return bool(re.fullmatch(r"(claude|codex)-[a-z0-9][a-z0-9-]{0,23}", key))


def obsolete_files(root):
    tabs = root.parent / "warp-terminal/tab_configs"
    registry = root / "app/warp/project_registry"
    return (
        {tabs / f"multi_agent_{provider}_{profile}.toml"
         for provider in ("claude", "codex") for profile in ("personal", "work")}
        | {registry / f"{module}.py" for module in
           ("__init__", "__main__", "cli", "discovery", "models", "registry", "storage")}
    )


def regular_file(path):
    return not path.is_symlink() and path.is_file() and path.resolve() == path


class InstalledFiles:
    """Track only files created by the installer, with their installed contents."""

    def __init__(self, path):
        self.path = path
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise RuntimeError("Installer file records must be a regular file")
        self.hashes = (
            json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
            if path.exists() else {}
        )
        if not isinstance(self.hashes, dict) or not all(isinstance(value, str) for value in self.hashes.values()):
            raise RuntimeError("Invalid installer file records")
        self.components_path = path.with_name("installed-components.json")
        if self.components_path.is_symlink() or (
            self.components_path.exists() and not self.components_path.is_file()
        ):
            raise RuntimeError("Installer component records must be a regular file")
        self.components = (
            json.loads(self.components_path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
            if self.components_path.exists()
            else {"version": 1, "legacy": path.exists(), "huds": {}, "venv": None}
        )
        if (not isinstance(self.components, dict) or self.components.get("version") != 1
                or not isinstance(self.components.get("legacy"), bool)
                or not isinstance(self.components.get("huds"), dict)
                or not isinstance(self.components.get("venv"), (dict, type(None)))):
            raise RuntimeError("Invalid installer component records")

    def save_components(self):
        atomic_json(self.components_path, self.components, indent=2)

    def save_files(self):
        atomic_json(self.path, self.hashes, indent=2)

    def write(self, path, content, mode=0o644, *, required=False):
        digest = hashlib.sha256(content).hexdigest()
        key = str(path)
        occupied = path.is_symlink() or path.exists()
        if occupied and not path.is_symlink() and path.is_file():
            old = hashlib.sha256(path.read_bytes()).hexdigest()
            if old == digest and (not mode & 0o111 or os.access(path, os.X_OK)):
                return
            occupied = old != self.hashes.get(key)
        if occupied:
            message = f"Keeping existing file {path}"
            if required:
                raise RuntimeError(message + ". Choose a different install location or move that file aside.")
            print(message)
            return
        replace_file(path, content, mode)
        self.hashes[key] = digest
        self.save_files()

    def remove_obsolete(self):
        for path in sorted(obsolete_files(self.path.parent)):
            key = str(path)
            if key not in self.hashes:
                continue
            if (path.exists() or path.is_symlink()) and (
                not regular_file(path)
                or hashlib.sha256(path.read_bytes()).hexdigest() != self.hashes[key]
            ):
                print(f"Keeping changed file {path}")
                continue
            path.unlink(missing_ok=True)
            del self.hashes[key]
            self.save_files()


def venv_inventory(root, known=None):
    """Describe the files and links in an installer-created environment."""
    inventory = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if known is not None and relative not in known:
            inventory[relative] = "unrecorded"
            continue
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            entry = "link:" + os.readlink(path)
        elif stat.S_ISDIR(mode):
            entry = "dir"
        elif stat.S_ISREG(mode):
            with path.open("rb") as handle:
                entry = f"file:{stat.S_IMODE(mode):o}:" + hashlib.file_digest(handle, "sha256").hexdigest()
        else:
            entry = "special"
        inventory[relative] = entry
    return inventory


def references_runtime(value, root):
    if isinstance(value, dict):
        return any(references_runtime(item, root) for item in value.values())
    if isinstance(value, list):
        return any(references_runtime(item, root) for item in value)
    if isinstance(value, str):
        if str(root) in value:
            return True
        try:
            return any(str(root) in argument for argument in shlex.split(value))
        except ValueError:
            return False
    return False


def runtime_files():
    paths = ["install.py", "install_state.py", "files.py", "launch_session.py", "statusline.sh", "composer/style.qss", "codex/statusline.py",
             "codex/ui-extensions-versioning.json"]
    for pattern in ("composer/*.py", "composer/assets/*.svg"):
        paths.extend(str(path.relative_to(SOURCE)) for path in SOURCE.glob(pattern))
    return paths
