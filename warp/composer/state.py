"""Path-based project history and launch preferences."""

from contextlib import contextmanager
import json
from pathlib import Path
import time

from warp.files import atomic_json, file_lock, project_directory, unique_keys, xdg_root


# Positions are in launch order, left to right within each row.
LAYOUTS = {
    "single": ("Single pane", ("Main",)),
    "side": ("Side by side", ("Left", "Right")),
    "stack": ("Stacked", ("Top", "Bottom")),
    "three": ("Three panes", ("Left", "Upper right", "Lower right")),
    "grid": ("2 × 2 grid", ("Upper left", "Upper right", "Lower left", "Lower right")),
}


def valid_name(name):
    return (isinstance(name, str) and 0 < len(name) <= 40 and name == name.strip()
            and name.isprintable() and "{{" not in name)


def validate_team(layout, members):
    if (not isinstance(layout, str) or layout not in LAYOUTS or not isinstance(members, list)
            or len(members) != len(LAYOUTS[layout][1])
            or any(not isinstance(member, list) or len(member) != 2
                   or not all(isinstance(part, str) and part for part in member)
                   or not Path(member[1]).is_absolute() for member in members)):
        raise ValueError("Invalid team layout or accounts.")
    if any(len(set(column)) != len(members) for column in zip(*members)):
        raise ValueError("Choose different accounts for each pane.")


def abbreviated_path(path):
    try:
        relative = Path(path).relative_to(Path.home())
    except ValueError:
        return str(path)
    return "~" if relative == Path(".") else f"~/{relative}"


class Preferences:
    def __init__(self, path=None):
        self.path = path or xdg_root("XDG_CONFIG_HOME", ".config") / "session-composer/preferences.json"
        self.data = self._read()

    def _read(self):
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = json.load(handle, object_pairs_hook=unique_keys)
        except FileNotFoundError:
            return dict(version=1, recents={}, favorites=[], accounts={}, projects={})
        if (not isinstance(data, dict) or type(data.get("version")) is not int
                or data["version"] != 1
                or any(not isinstance(data.get(key), dict)
                       for key in ("recents", "accounts", "projects"))
                or not isinstance(data.get("favorites"), list)):
            raise ValueError("Unsupported or damaged Composer preferences")
        if (any(not isinstance(path, str) or not Path(path).is_absolute()
                for path in [*data["recents"], *data["favorites"]])
                or any(type(stamp) not in (int, float) or not 0 <= stamp <= 253402300799
                       for stamp in data["recents"].values())
                or any(not isinstance(value, str) for value in
                       [data[key] for key in ("last_project", "last_account") if key in data])):
            raise ValueError("Invalid project history in Composer preferences")

        teams = data.get("teams", {})
        if not isinstance(teams, dict):
            raise ValueError("Invalid teams in Composer preferences")
        for path, group in teams.items():
            if isinstance(group, list):  # Original two-account preference.
                validate_team("side", group)
                name = "Personal" if all(k.endswith("-personal") for k, _ in group) else "Default"
                group = {"selected": name, "items": {name: {"layout": "side", "members": group}}}
                teams[path] = group
            if (not Path(path).is_absolute() or not isinstance(group, dict)
                    or not isinstance(group.get("items"), dict)
                    or not valid_name(group.get("selected"))
                    or group["selected"] not in group["items"]):
                raise ValueError("Invalid project teams in Composer preferences")
            for name, team in group["items"].items():
                if not valid_name(name) or not isinstance(team, dict):
                    raise ValueError("Invalid saved team")
                validate_team(team.get("layout"), team.get("members"))

        def valid_choice(choice):
            return (isinstance(choice, list) and len(choice) == 2
                    and all(value is None or isinstance(value, str) for value in choice))

        if (not all(valid_choice(choice) for choice in data["accounts"].values())
                or not all(isinstance(projects, dict) and all(
                    valid_choice(choice) for choice in projects.values())
                    for projects in data["projects"].values())):
            raise ValueError("Invalid account selections in Composer preferences")
        return data

    @contextmanager
    def _edit(self):
        with file_lock(self.path.with_suffix(".lock")):
            data = self._read()
            yield data
            atomic_json(self.path, data)
            self.data = data

    def choices(self, account, path):
        return self.data["projects"].get(account, {}).get(
            str(path), self.data["accounts"].get(account, (None, None))
        )

    @staticmethod
    def _touch(data, path):
        recents = data["recents"]
        recents[path] = time.time()
        data["recents"] = dict(sorted(recents.items(), key=lambda item: -item[1])[:10])

    def select(self, path, recent=False):
        path = str(project_directory(path) if recent else path)
        with self._edit() as data:
            data["last_project"] = path
            if recent:
                self._touch(data, path)
        return Path(path)

    def toggle_favorite(self, path):
        path = str(path)
        with self._edit() as data:
            favorites = data["favorites"]
            if path in favorites:
                favorites.remove(path)
            else:
                favorites.append(path)

    def remove_recent(self, path):
        path = str(path)
        with self._edit() as data:
            data["recents"].pop(path, None)
            if data.get("last_project") == path:
                data.pop("last_project")

    def teams(self, project):
        return self.data.get("teams", {}).get(str(project), {}).get("items", {})

    def selected_team(self, project):
        return self.data.get("teams", {}).get(str(project), {}).get("selected")

    def select_team(self, project, name):
        with self._edit() as data:
            group = data.get("teams", {}).get(str(project))
            if not group or name not in group["items"]:
                raise ValueError("This team no longer exists.")
            group["selected"] = name

    def save_team(self, project, name, layout, accounts, previous=None):
        path = str(project_directory(project))
        name = name.strip()
        if not valid_name(name):
            raise ValueError("Enter a team name of up to 40 printable characters without '{{'.")
        members = [[a.id, str(a.home)] for a in accounts]
        validate_team(layout, members)
        with self._edit() as data:
            group = data.setdefault("teams", {}).setdefault(path, {"items": {}})
            items = group["items"]
            if any(k != previous and k.casefold() == name.casefold() for k in items):
                raise ValueError("This project already has a team with that name.")
            if previous is not None:
                if previous not in items:
                    raise ValueError("This team no longer exists.")
                if previous != name:
                    del items[previous]
            items[name] = {"layout": layout, "members": members}
            group["selected"] = name
            data["last_project"] = path
            self._touch(data, path)

    def remove_team(self, project, name):
        with self._edit() as data:
            group = data.get("teams", {}).get(str(project))
            if group and name in group["items"]:
                del group["items"][name]
                if not group["items"]:
                    del data["teams"][str(project)]
                elif group["selected"] == name:
                    group["selected"] = next(iter(group["items"]))

    def record_launch(self, account, path, model, effort):
        path = str(path)
        with self._edit() as data:
            data["last_account"], data["last_project"] = account, path
            data["accounts"][account] = [model, effort]
            data["projects"].setdefault(account, {})[path] = [model, effort]
            self._touch(data, path)

    def projects(self, query="", favorites_first=False):
        recents = list(self.data["recents"])
        favorites = self.data["favorites"]
        ordered = dict.fromkeys(favorites + recents if favorites_first else recents + favorites)
        query = query.strip().casefold()
        return [Path(path) for path in ordered
                if query in path.casefold() or query in abbreviated_path(path).casefold()]
