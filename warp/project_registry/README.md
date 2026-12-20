# Session Composer project registry

Run from the repository root on Linux with Python 3.9 or later. Only the
standard library is required. The registry manages directory references.
It never launches tools, reads account data, or modifies project contents.
Supply only project names and directory paths. Both are stored in plain text.

## CLI

This Bash example uses a disposable configuration directory. The subshell
keeps your usual XDG settings intact. The temporary directory remains for inspection.

```bash
(
  set -eu
  demo=$(mktemp -d)
  export XDG_CONFIG_HOME="$demo/config"
  mkdir -p "$demo/projects/Example API" "$demo/projects/Other"
  registry() { python3 -m warp.project_registry "$@"; }
  registry discover --root "$demo/projects"
  registry add "$demo/projects/Example API" --name "API"
  registry list
  id=$(registry list --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["id"])')
  registry update "$id" --name "Backend"
  mv "$demo/projects/Example API" "$demo/projects/Moved"
  registry list
  registry update "$id" --path "$demo/projects/Moved"
  registry discover --root "$demo/projects"
  registry remove "$id"
  registry list
  test -d "$demo/projects/Moved"
  echo "$demo"
)
```

Append `--json` to any subcommand. Add, update and remove return one record
with `id`, `name` and `path`. List returns an array with an additional
`exists` flag. Discover returns an array with `name`, `path` and `registered`.
Update accepts either or both options. Exit codes are 0 for success, 1 for
registry errors and 2 for invalid CLI syntax. Errors go to stderr.

## Python API

```python
from warp.project_registry import ProjectRegistry, RegistryError

registry = ProjectRegistry()
for candidate in registry.discover():
    print(candidate.name, candidate.path, candidate.registered)
```

- `ProjectRegistry(config_path=None)` selects XDG storage. An explicit file
  path overrides XDG for isolated clients and tests. Use a dedicated registry file.
- `register(path, name=None) -> Project` expands tilde and resolves relative
  paths and symlinks. Requires an existing directory. The default name is
  the target basename. Display names can repeat. Canonical paths must be unique.
- `list_projects() -> list[Project]` sorts by case-insensitive name then path.
- `get(project_id) -> Project` looks up a UUID string.
- `update(project_id, *, name=None, path=None) -> Project` preserves the UUID
  and omitted fields. A new path must exist. Unavailable projects can still
  be listed, renamed, relocated or removed.
- `remove(project_id) -> Project` returns the removed record. Files stay in place.
- `discover(root="~/projects") -> list[Candidate]` lists visible immediate
  child directories, skipping symlinks and files. Results are ordered by
  case-folded basename then original spelling. Discovery never registers entries.

Project and Candidate are immutable. Both expose a string name and a pathlib
Path. Project also exposes a string id, a live boolean exists property and
record() for JSON serialization. Candidate includes a boolean registered flag.
Catch RegistryError or its subclasses InvalidProjectError, DuplicateProjectError,
ProjectNotFoundError and RegistryStorageError.

## Storage and tests

The default file is `$XDG_CONFIG_HOME/session-composer/projects.json`.
Unset, empty or relative XDG roots use `~/.config`. The default path must be
outside this checkout. Version 1 stores a JSON object with integer `version`
and a `projects` array of records. A missing file means an empty registry.
Invalid or unsupported data requires manual review before writes can resume.

Writers hold an advisory lock on the persistent sibling `projects.json.lock`
throughout each transaction. Leave the lock file in place. Readers see a
complete snapshot via atomic replacement of a flushed, fsynced mode-0600
temporary file in the same directory. Use a local filesystem supporting
flock and atomic rename. External editors must coordinate with writers.

```bash
python3 -B -m unittest discover -s warp/project_registry/tests -v
```
