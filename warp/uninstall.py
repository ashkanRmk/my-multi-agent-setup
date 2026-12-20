"""Remove the Linux/Warp files and HUD entries recorded by the installer."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import stat
import sys
import tomllib

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from warp.files import file_lock, replace_file, xdg_root
from warp.install_state import (
    InstalledFiles, SERVER, custom_profile_id, obsolete_files, references_runtime, regular_file, runtime_files,
    venv_inventory,
)
from warp.launch_session import TAB_COLORS


def allowed_files(data, root):
    commands = {"session-composer", *TAB_COLORS}
    return (
        {root / "app/warp" / name for name in (*runtime_files(), "accounts.example.json")}
        | {root / "bin" / name for name in commands}
        | {(Path.home() / ".local/bin").resolve() / name for name in commands}
        | obsolete_files(root)
        | {data / "warp-terminal/themes/multi-agent-indigo.yaml",
           data / "applications/io.github.my-multi-agent-setup.SessionComposer.desktop"}
    )


def json_without_status_line(text):
    """Remove a single top-level JSON property without rewriting other values."""
    decode = json.JSONDecoder().raw_decode

    def skip_space(index):
        while index < len(text) and text[index] in " \t\r\n":
            index += 1
        return index

    index = skip_space(skip_space(0) + 1)
    previous_comma = None
    target = None
    while text[index] != "}":
        key, key_end = decode(text, index)
        _, end = decode(text, skip_space(skip_space(key_end) + 1))
        separator = skip_space(end)
        if key == "statusLine":
            if target is not None:
                raise ValueError("Duplicate status line settings")
            if text[separator] == ",":
                target = (index, separator + 1)
            else:
                target = (previous_comma if previous_comma is not None else index, end)
        if text[separator] == "}":
            break
        previous_comma = separator
        index = skip_space(separator + 1)
    if target is None:
        raise ValueError("Status line setting was absent")
    start, end = target
    return text[:start] + text[end:]


def hud_reversion(original, mode, record):
    """Return whether the entry is gone, and the proposed bytes if it needs removal."""
    text = original.decode("utf-8")
    claude = record["provider"] == "claude"
    parse = json.loads if claude else tomllib.loads
    settings = parse(text)
    if not isinstance(settings, dict):
        raise ValueError("Profile settings must be an object")
    owner, key = (settings, "statusLine") if claude else (settings.get("mcp_servers", {}), SERVER)
    if not isinstance(owner, dict):
        raise ValueError("Invalid MCP settings")
    if key not in owner:
        return True, original
    if owner[key] != record["value"]:
        return False, original

    del owner[key]
    fragment = record["fragment"]
    if not isinstance(fragment, str) or not fragment:
        raise ValueError("Invalid HUD fragment")
    candidates = []
    if text.count(fragment) == 1:
        candidates.append(text.replace(fragment, "", 1))
    if claude:
        candidates.append(json_without_status_line(text))
    for updated in candidates:
        try:
            actual = parse(updated)
        except ValueError:
            continue
        if not claude and not owner and "mcp_servers" not in actual:
            settings.pop("mcp_servers", None)
        if actual == settings:
            if (record["created"] and mode == record.get("mode")
                    and hashlib.sha256(original).hexdigest() == record["installed_sha"]):
                return True, None
            return True, updated.encode("utf-8")
    return False, original


def remove_huds(files, dry_run):
    retained = False
    for name, record in list(files.components["huds"].items()):
        path = Path(name)
        try:
            filename = {"claude": "settings.json", "codex": "config.toml"}[record["provider"]]
            if not path.is_absolute() or path.name != filename:
                raise ValueError("Invalid HUD record path")
            if path.is_symlink() or path.exists():
                if not regular_file(path):
                    raise ValueError("Profile settings path changed")
                original = path.read_bytes()
                mode = stat.S_IMODE(path.stat().st_mode)
                if record.get("external"):
                    parse = json.loads if record["provider"] == "claude" else tomllib.loads
                    if references_runtime(parse(original.decode("utf-8")), files.path.parent):
                        raise ValueError("Existing HUD references the installed runtime")
                    done, updated = True, original
                else:
                    done, updated = hud_reversion(original, mode, record)
                if not done:
                    raise ValueError("HUD entry changed")
                if updated != original:
                    if not regular_file(path) or path.read_bytes() != original:
                        raise ValueError("Profile settings changed during removal")
                    if not dry_run:
                        if updated is None:
                            path.unlink()
                        else:
                            replace_file(path, updated, mode)
                    print(f"{'Would remove' if dry_run else 'Removed'} the installed HUD entry from {path}")
            del files.components["huds"][name]
            if not dry_run:
                files.save_components()
        except (KeyError, OSError, TypeError, ValueError):
            retained = True
            print(f"Keeping the HUD entry in {path} because its recorded change could not be reversed safely")
    return retained


def removable_files(files, data, root):
    allowed = allowed_files(data, root)
    unchanged = []
    keep_runtime = False
    for name, digest in list(files.hashes.items()):
        path = Path(name)
        custom = (path.parent in (root / "bin", (Path.home() / ".local/bin").resolve())
                  and custom_profile_id(path.name))
        if path not in allowed and not custom:
            print(f"Keeping unrecognized file record {path}")
            keep_runtime = True
        elif not path.exists() and not path.is_symlink():
            del files.hashes[name]
        elif not regular_file(path) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            print(f"Keeping changed file {path}")
            if path != data / "warp-terminal/themes/multi-agent-indigo.yaml":
                keep_runtime = True
        else:
            unchanged.append(path)
    return unchanged, keep_runtime


def remove_venv(files, venv, needed, dry_run):
    snapshot = files.components["venv"]
    if venv.is_symlink() or venv.exists():
        if needed or snapshot is None or venv.is_symlink() or not venv.is_dir() or venv.resolve() != venv:
            print(f"Keeping virtual environment at {venv}")
            return
        current = venv_inventory(venv, known=snapshot)
        if any(snapshot.get(name) != item or item == "special" for name, item in current.items()):
            print(f"Keeping modified virtual environment at {venv}")
            return
        print(f"{'Would remove' if dry_run else 'Removing'} installer-created virtual environment at {venv}")
        if not dry_run:
            for name in sorted(current, key=lambda item: (-item.count("/"), item)):
                path = venv / name
                if path.parent.resolve() != path.parent:
                    raise RuntimeError(f"Virtual environment directory changed during removal at {path.parent}")
                if current[name] == "dir":
                    path.rmdir()
                else:
                    path.unlink()
            venv.rmdir()
    files.components["venv"] = None


def team_configs(data, launcher):
    """Warp layouts that Composer wrote for saved teams and that run this launcher."""
    found = []
    for edition in ("", "-preview"):
        tabs = data / f"warp-terminal{edition}/tab_configs"
        for path in sorted(tabs.glob("composer_team_*.toml")) if tabs.is_dir() else ():
            digest = path.stem.removeprefix("composer_team_")
            if not re.fullmatch(r"[0-9a-f]{20}", digest) or not regular_file(path):
                continue
            try:
                panes = tomllib.loads(path.read_text(encoding="utf-8")).get("panes", [])
                commands = [shlex.split(c) for pane in panes for c in pane.get("commands", [])]
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ValueError):
                continue
            if commands and all(c[:1] == [str(launcher)] and c[-2:] == ["--revision", digest]
                                for c in commands):
                found.append(path)
    return found


def uninstall(dry_run=False):
    if sys.platform != "linux":
        raise RuntimeError("The Warp uninstaller requires Linux")
    data = xdg_root("XDG_DATA_HOME", ".local/share").resolve()
    root = data / "session-composer"
    manifest = root / "installed-files.json"
    components = root / "installed-components.json"
    if not any(path.exists() or path.is_symlink() for path in (manifest, components)):
        print("No Linux installation records found.")
        return
    if root.is_symlink():
        raise RuntimeError("Composer installation directory is a symbolic link")
    with file_lock(root / "install.lock", shared=dry_run, allow_missing=dry_run):
        files = InstalledFiles(manifest)
        protected = remove_huds(files, dry_run)
        unchanged, keep_runtime = removable_files(files, data, root)
        legacy = files.components["legacy"]
        if legacy:
            print("Keeping legacy HUD settings and their runtime because the earlier installer did not record those changes")
        if keep_runtime:
            print("Keeping the Composer runtime for retained launch files")
        hud_runtime = {root / "app/warp" / name for name in (
            "accounts.example.json", "statusline.sh", "codex/statusline.py",
            "codex/ui-extensions-versioning.json",
        )}
        for path in unchanged:
            if ((keep_runtime or protected) and path.is_relative_to(root)) or (legacy and path in hud_runtime):
                continue
            print(f"{'Would remove' if dry_run else 'Removed'} {path}")
            if not dry_run:
                path.unlink()
            del files.hashes[str(path)]
        launcher = root / "bin/session-composer"
        if launcher in unchanged and not (keep_runtime or protected):
            for path in team_configs(data, launcher):
                print(f"{'Would remove' if dry_run else 'Removed'} {path}")
                if not dry_run:
                    path.unlink()
        if not dry_run:
            files.save_files()
        remove_venv(files, root / "venv", legacy or protected or keep_runtime, dry_run)
        if not dry_run:
            if files.hashes or files.components["huds"] or files.components["venv"] is not None or legacy:
                files.save_components()
            else:
                manifest.unlink(missing_ok=True)
                components.unlink(missing_ok=True)
                for lock in ("teams.lock", "install.lock"):
                    (root / lock).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="show removals without changing files")
    args = parser.parse_args()
    try:
        uninstall(args.dry_run)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Linux uninstaller: {exc}\n")


if __name__ == "__main__":
    main()
