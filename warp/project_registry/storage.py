import json
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from warp.files import atomic_json, file_lock, unique_keys, xdg_root
from .models import Project, RegistryStorageError


def default_path() -> Path:
    path = xdg_root("XDG_CONFIG_HOME", ".config") / "session-composer/projects.json"
    try:
        checkout = Path(__file__).resolve().parents[2]
        if (checkout / ".git").exists() and checkout in path.resolve().parents:
            raise RegistryStorageError("Registry configuration must be outside the checkout")
    except (OSError, RuntimeError) as exc:
        raise RegistryStorageError(f"Cannot resolve {path}: {exc}") from exc
    return path


def _decode(raw: str) -> list[Project]:
    data = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(data, dict) or data.keys() != {"version", "projects"}:
        raise ValueError("invalid registry structure")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("unsupported registry version")
    if not isinstance(data["projects"], list):
        raise ValueError("expected a project list")
    projects = []
    ids, paths = set(), set()
    for row in data["projects"]:
        if (not isinstance(row, dict) or row.keys() != {"id", "name", "path"}
                or not all(isinstance(v, str) and v.strip() and "\0" not in v
                           for v in row.values())):
            raise ValueError("invalid project record")
        uid, name, path = row["id"], row["name"], Path(row["path"])
        if str(UUID(uid)) != uid or uid in ids:
            raise ValueError("invalid or duplicate project ID")
        # Validate spelling without requiring a currently mounted directory.
        if (not path.is_absolute() or path.anchor != "/" or ".." in path.parts
                or str(path) != row["path"] or path in paths):
            raise ValueError("invalid or duplicate project path")
        ids.add(uid)
        paths.add(path)
        projects.append(Project(uid, name, path))
    return projects


class Storage:
    def __init__(self, path: Path):
        self.path = path

    def read(self) -> list[Project]:
        try:
            if self.path.is_symlink():
                raise RegistryStorageError("Refusing a symbolic link as registry file")
            return _decode(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError) as exc:
            raise RegistryStorageError(f"Cannot read {self.path}: {exc}") from exc

    @contextmanager
    def transaction(self):
        try:
            # Lock a stable inode because the registry itself is replaced.
            with file_lock(self.path.with_name(self.path.name + ".lock")):
                projects = self.read()
                yield projects
                data = {"version": 1, "projects": [p.record() for p in projects]}
                atomic_json(self.path, data, indent=2, ensure_ascii=False)
        except (OSError, UnicodeError) as exc:
            raise RegistryStorageError(f"Cannot update {self.path}: {exc}") from exc
