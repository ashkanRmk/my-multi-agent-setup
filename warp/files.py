"""Private state files shared by the Linux tools."""

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile


def xdg_root(variable, fallback):
    path = Path(os.environ.get(variable, ""))
    return path if path.is_absolute() else Path.home() / fallback


def project_directory(value):
    try:
        if str(value).strip():
            path = Path(value).expanduser().resolve(strict=True)
            if path.is_dir():
                return path
    except (OSError, RuntimeError, TypeError, ValueError):
        pass
    raise ValueError(f"Expected an accessible directory: {value!r}")


@contextmanager
def file_lock(path, *, shared=False, allow_missing=False):
    if not shared:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_RDONLY if shared else os.O_RDWR | os.O_CREAT
    try:
        fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    except FileNotFoundError:
        if shared and allow_missing:
            yield
            return
        raise
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise OSError("Lock must be a regular file owned by the current user")
        fcntl.flock(handle, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield


def replace_file(path, content, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            os.fchmod(handle.fileno(), mode)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def atomic_json(path, data, *, indent=None, ensure_ascii=True):
    content = json.dumps(data, ensure_ascii=ensure_ascii, indent=indent) + "\n"
    replace_file(path, content.encode("utf-8"))


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result
