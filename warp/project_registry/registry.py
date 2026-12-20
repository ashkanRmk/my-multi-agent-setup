from pathlib import Path
from uuid import uuid4

from .models import (Candidate, DuplicateProjectError, InvalidProjectError, Project,
                     ProjectNotFoundError, directory, display_name)
from .storage import Storage, default_path


def _find(projects, project_id):
    for project in projects:
        if project.id == project_id:
            return project
    raise ProjectNotFoundError(f"Unknown project: {project_id}")


def _current_path(project):
    try:
        return project.path.resolve(strict=True)
    except (OSError, RuntimeError):
        return project.path


def _check_path(projects, path):
    for project in projects:
        if path == project.path or path == _current_path(project):
            raise DuplicateProjectError(f"Directory already registered as {project.id}")


class ProjectRegistry:
    def __init__(self, config_path=None):
        self._storage = Storage(default_path() if config_path is None
                                else Path(config_path).expanduser().absolute())

    def list_projects(self) -> list[Project]:
        return sorted(self._storage.read(), key=lambda p: (p.name.casefold(), str(p.path)))

    def get(self, project_id: str) -> Project:
        return _find(self._storage.read(), project_id)

    def register(self, path, name=None) -> Project:
        with self._storage.transaction() as projects:
            target = directory(path)
            _check_path(projects, target)
            label = target.name or str(target)
            project = Project(str(uuid4()), display_name(label if name is None else name), target)
            if any(p.id == project.id for p in projects):
                raise DuplicateProjectError("Duplicate project ID")
            projects.append(project)
        return project

    def update(self, project_id: str, *, name=None, path=None) -> Project:
        with self._storage.transaction() as projects:
            old = _find(projects, project_id)
            target = old.path
            if path is not None:
                target = directory(path)
                _check_path((p for p in projects if p != old), target)
            project = Project(old.id, old.name if name is None else display_name(name), target)
            projects[projects.index(old)] = project
        return project

    def remove(self, project_id: str) -> Project:
        with self._storage.transaction() as projects:
            project = _find(projects, project_id)
            projects.remove(project)
        return project

    def discover(self, root="~/projects") -> list[Candidate]:
        registered = {_current_path(project) for project in self._storage.read()}
        base = directory(root)
        try:
            children = sorted(base.iterdir(), key=lambda p: (p.name.casefold(), p.name))
            return [Candidate(path.name, path, path in registered) for path in children
                    if not path.name.startswith(".") and not path.is_symlink() and path.is_dir()]
        except OSError as exc:
            raise InvalidProjectError(f"Cannot scan {base}: {exc}") from exc
