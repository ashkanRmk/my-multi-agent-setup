"""Provider catalogs and read-only defaults for the Composer."""

import hashlib
import json
import os
import re
import selectors
import shutil
import subprocess
import time
import tomllib

from warp.files import atomic_json, xdg_root
from warp.launch_session import PROFILES, account_environment


CLAUDE_MODELS = (
    ("opus", "Opus 5.5", "Deep reasoning for complex engineering"),
    ("fable", "Fable 5.2", "Frontier model for the hardest problems"),
    ("sonnet", "Sonnet 5.5", "Fast, capable everyday coding"),
    ("haiku", "Haiku 5.5", "Quickest, for lightweight tasks"),
)
CLAUDE_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
EFFORT_DETAILS = {
    "minimal": "Fastest, least deliberate", "low": "Faster responses",
    "medium": "Balanced daily development", "high": "Complex engineering tasks",
    "xhigh": "Extended reasoning for hard problems", "max": "Maximum reasoning depth",
    "ultra": "Deepest reasoning available",
}
HIGHER_USAGE = {"xhigh", "max", "ultra", "persistent"}


def claude_catalog(efforts=None):
    return [dict(id=key, label=label, detail=detail,
                 efforts=[dict(id=e) for e in (efforts or CLAUDE_EFFORTS)])
            for key, label, detail in CLAUDE_MODELS]


def claude_efforts(help_text):
    match = re.search(r"(?m)^[ \t]*(?:-\w,\s*)?--effort(?:\s|=)([^\n]*"
                      r"(?:\n[ \t]+(?![ \t-])[^\n]+)*)", help_text)
    if not match:
        return []
    for group in re.findall(r"\(([^()]*)\)", match[1]):
        group = re.sub(r"^\s*choices?:\s*", "", group, flags=re.IGNORECASE)
        values = [value.strip().strip("'\"") for value in group.split(",")]
        if {"low", "medium", "high"}.issubset(values) and all(
                re.fullmatch(r"[a-z][a-z0-9_-]*", value) for value in values):
            return values
    return []


def defaults(account):
    try:
        if account.provider == "claude":
            with (account.home / "settings.json").open(encoding="utf-8") as handle:
                data = json.load(handle)
            effort_key = "effortLevel"
        else:
            with (account.home / "config.toml").open("rb") as handle:
                data = tomllib.load(handle)
            effort_key = "model_reasoning_effort"
        return tuple(v if isinstance(v, str) else None
                     for v in (data.get("model"), data.get(effort_key)))
    except (OSError, ValueError, AttributeError):
        return None, None


def cache_path(account):
    identity = f"{account.id}\0{account.home}"
    key = hashlib.sha256(os.fsencode(identity)).hexdigest()[:24]
    return xdg_root("XDG_CACHE_HOME", ".cache") / "session-composer" / f"catalog-{key}.json"


def cached_catalog(account):
    if account.provider == "claude":
        return claude_catalog()
    try:
        data = json.loads(cache_path(account).read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [
                row for row in data
                if isinstance(row, dict) and isinstance(row.get("id"), str)
                and isinstance(row.get("efforts", []), list)
                and all(isinstance(effort, dict) and isinstance(effort.get("id"), str)
                        for effort in row.get("efforts", []))
            ]
    except (OSError, ValueError):
        pass
    return []


def discover(account, metadata):
    binary = shutil.which(account.provider)
    if not binary:
        raise RuntimeError(f"{account.provider} was not found on PATH")
    if not account.home.is_dir():
        raise RuntimeError("The selected account directory is unavailable")
    env = account_environment(PROFILES[account.provider], account.home, metadata)
    if account.provider == "claude":
        result = subprocess.run([binary, "--help"], env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=15)
        levels = claude_efforts(result.stdout)
        if result.returncode or "--model" not in result.stdout or not levels:
            raise RuntimeError("Claude Code did not report its supported model and effort flags")
        return claude_catalog(levels)
    models = codex_catalog(binary, env)
    try:
        atomic_json(cache_path(account), models)
    except OSError:
        pass
    return models


def codex_catalog(binary, env, timeout=20):
    """Read model/list over stdio with a deadline across all pages."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen([binary, "app-server"], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                buffer = bytearray()

                def send(packet):
                    child.stdin.write(json.dumps(packet).encode() + b"\n")
                    child.stdin.flush()

                def reply(request_id):
                    while time.monotonic() < deadline:
                        if b"\n" not in buffer:
                            if not selector.select(max(0, deadline - time.monotonic())):
                                break
                            chunk = os.read(child.stdout.fileno(), 65536)
                            if not chunk:
                                break
                            buffer.extend(chunk)
                            if len(buffer) > 8 * 1024 * 1024:
                                raise RuntimeError("Codex catalog response exceeded the size limit")
                            continue
                        line, _, remaining = buffer.partition(b"\n")
                        buffer[:] = remaining
                        try:
                            message = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if isinstance(message, dict) and message.get("id") == request_id:
                            if not isinstance(message.get("result"), dict):
                                raise RuntimeError("Codex rejected the catalog request")
                            return message["result"]
                    raise RuntimeError("Codex did not return a catalog response in time")

                send(dict(id=1, method="initialize", params={"clientInfo": {
                    "name": "session-composer", "title": "Session Composer", "version": "1.0"}}))
                reply(1)
                send(dict(method="initialized"))
                models, params = {}, {}
                for request_id in range(2, 12):
                    send(dict(id=request_id, method="model/list", params=params))
                    result = reply(request_id)
                    for item in result.get("data") or []:
                        if not isinstance(item, dict):
                            continue
                        key = item.get("model") or item.get("id")
                        if not isinstance(key, str) or item.get("hidden"):
                            continue
                        models[key] = dict(
                            id=key, label=item.get("displayName") or key,
                            detail=item.get("description") or "",
                            recommended=item.get("isDefault") is True,
                            default_effort=item.get("defaultReasoningEffort"),
                            efforts=[dict(id=e["reasoningEffort"], detail=e.get("description"))
                                     for e in item.get("supportedReasoningEfforts") or []
                                     if isinstance(e, dict)
                                     and isinstance(e.get("reasoningEffort"), str)],
                        )
                    cursor = result.get("nextCursor")
                    if not cursor:
                        break
                    params = {"cursor": cursor}
                else:
                    raise RuntimeError("Codex catalog pagination exceeded the limit")
                if not models:
                    raise RuntimeError("Codex returned no visible models")
                return list(models.values())
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    child.kill()
