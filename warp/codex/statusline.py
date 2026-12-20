"""A Codex statusline provider using newline-delimited MCP over stdio."""

import json
import math
import os
import subprocess
import time
from pathlib import Path
import sys


URI = "ui://multi-agent-indigo/footer"
TOOL = {
    "name": "statusline",
    "title": "Multi-Agent Indigo",
    "description": "Show the current model, workspace and usage in the Codex footer.",
    "inputSchema": {"type": "object", "properties": {}},
    "_meta": {
        "openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}
    },
}


HERE = Path(__file__).resolve().parent
SUPPORT = json.loads((HERE / "ui-extensions-versioning.json").read_text(encoding="utf-8"))
LABEL = "status-metadata"
BAR = 14
# ANSI black in Multi-Agent Indigo is a soft slate, used as the badge shade.
PILL = "black"
# A blank Braille cell keeps the gap row from being empty.
BLANK = "\u2800"
# JetBrainsMono Nerd Font glyphs, the same ones the Claude HUD uses.
FOLDER = "\uf413  "
BRANCH = "\uf418  "


def node(kind, *children, **props):
    return {"type": kind, "props": props, "children": list(children)}


def text(color, *parts, **props):
    # Codex trims spaces by default, which would glue " | " separators to their fields.
    return node("text", *parts, color=color, preserveWhitespace=True, **props)


def pill(label, color):
    """A rounded badge like the Claude HUD: Powerline half circles around a shaded label."""
    return node("row", text(PILL, "\ue0b6"),
                node("row", text(color, label), background=PILL, gap=0),
                text(PILL, "\ue0b4"), gap=0, wrap="nowrap")


def compact(value, size=24):
    name = " ".join("".join(c for c in value if c.isprintable()).split())
    return name if len(name) <= size else name[:size - 1] + "…"


def account_badge():
    filename = os.getenv("MULTI_AGENT_ACCOUNTS_FILE") or HERE.parent / "accounts.example.json"
    try:
        home = Path(os.getenv("CODEX_HOME") or "~/.codex").expanduser().resolve()
        accounts = json.loads(Path(filename).expanduser().read_text(encoding="utf-8"))["accounts"]
        for entry in accounts:
            if entry.get("provider") != "codex" or not entry.get("home"):
                continue
            profile = entry["home"]
            if profile == "$HOME" or profile.startswith("$HOME/"):
                profile = str(Path.home()) + profile[5:]
            if Path(profile).expanduser().resolve() != home:
                continue
            label = compact(entry.get("badge") or entry.get("label") or entry.get("title") or "", 12)
            if label:
                return pill(label, "cyan" if entry.get("id") == "codex-work" else "magenta")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
        return None


def branch(cwd):
    try:
        return subprocess.check_output(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=cwd, stderr=subprocess.DEVNULL, timeout=0.4,
            encoding="utf-8", errors="replace",
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        ).strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def level(percent):
    return "red" if percent >= 80 else "yellow" if percent >= 50 else "green"


def number(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value if value >= 0 else None


def context_meter(ctx):
    used = number(ctx.get("used_tokens"))
    size = number(ctx.get("context_window_size"))
    pct = number(ctx.get("used_percentage"))
    if pct is None and used is not None and size:
        pct = 100 * used / size
    if pct is None:
        return None
    fill = min(BAR, round(pct * BAR / 100))
    meter = [text(level(pct), "\U0001FB0B" * fill)] if fill else []
    if fill < BAR:
        meter.append(text(PILL, "\U0001FB0B" * (BAR - fill)))
    return text(LABEL, "CTX ", *meter, text(LABEL, " "), text(level(pct), f"{math.floor(pct)}%"))


def reset_time(timestamp, now):
    seconds = (timestamp - now) if timestamp is not None else 0
    if seconds <= 0:
        return ""
    minutes = math.ceil(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours >= 24:
        return f" ↻ {hours // 24}d{hours % 24}h"
    if hours:
        return f" ↻ {hours}h{minutes:02}m"
    return f" ↻ {minutes}m"


def limits(snapshots, now=None):
    # Avoid combining windows from different model-specific quotas.
    snapshots = [item for item in snapshots if isinstance(item, dict)]
    quota = next((s for s in snapshots if s.get("limit_id") == "codex"), None)
    if quota is None and len(snapshots) == 1:
        quota = snapshots[0]
    if not quota:
        return
    windows = {w["window_minutes"]: w for w in
               (quota.get("primary_limit"), quota.get("secondary_limit"))
               if isinstance(w, dict) and w.get("window_minutes")}
    now = time.time() if now is None else now
    for minutes, label in ((300, "5H"), (10080, "7D")):
        window = windows.get(minutes, {})
        pct = number(window.get("used_percent"))
        if pct is None:
            continue
        reset = reset_time(number(window.get("resets_at")), now)
        yield text(LABEL, label + " ", text(level(pct), f"{math.floor(pct)}%"), reset)


def joined(fields):
    """Separate fields with a dim bar, as the Claude HUD does."""
    out = []
    for field in fields:
        if field is not None:
            out.extend([text(LABEL, " | ")] if out else [])
            out.append(field)
    return out


def gap_row():
    # Codex rejects the whole footer if this row lacks the usual row settings.
    return node("row", text(LABEL, BLANK), gap=2, rowGap=0, wrap="wrap")


def line(left, right):
    """One HUD row: left group, right group pushed to the edge, wrapping when narrow."""
    groups = [node("row", *side, gap=0, wrap="nowrap") for side in (left, right) if side]
    if not groups:
        return None
    # One trailing cell keeps the branch off the pane edge, where Warp clips it, and
    # lines it up with Codex's own right-aligned hints such as "f2 to view".
    if right:
        groups[-1]["children"].append(text(LABEL, " "))
    return node("row", *groups, gap=2, rowGap=0, wrap="wrap", justify="between")


def render(state):
    version = (state.get("app") or {}).get("ui_extensions_version", 1)
    # All features used here shipped together in v1.
    if version < SUPPORT["version"]:
        return None
    thread = state.get("thread") or {}
    model = thread.get("model") or {}
    identity = []
    if name := model.get("display_name") or model.get("id"):
        identity.append(text("magenta", "◆ ", text("magenta", compact(name), weight="bold")))
    if effort := model.get("reasoning_level"):
        identity.append(text("yellow", compact(effort).capitalize()))
    identity = joined(identity)
    if badge := account_badge():
        identity += [text(LABEL, "  "), badge]
    workspace = []
    if cwd := (thread.get("workspace") or {}).get("cwd"):
        workspace.append(text("blue", FOLDER + compact(Path(cwd).name or "/")))
        if ref := branch(cwd):
            workspace.append(text("magenta", BRANCH + compact(ref, 36)))

    ctx = (thread.get("usage") or {}).get("context") or {}
    quotas = (state.get("account") or {}).get("rate_limits") or []
    rows = [r for r in (line(identity, joined(workspace)),
                        line(joined([context_meter(ctx)]), joined(limits(quotas)))) if r]
    # Claude shows four lines under its prompt (three HUD rows and its mode line) and
    # Codex three (two HUD rows and its key hints). A blank last row makes the footers
    # the same height, so side-by-side panes start their HUDs on the same line.
    return node("col", *rows, gap_row(), gap=0) if rows else None


def respond(method, params):
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "multi-agent-indigo", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise ValueError("Unknown tool name")
        return {
            "content": [{"type": "text", "text": f"The statusline resource is {URI}."}]
        }
    if method == "resources/list":
        return {
            "resources": [
                {"name": "footer", "uri": URI, "mimeType": "application/json"}
            ]
        }
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise ValueError("Unknown resource URI")
        state = params.get("_meta", {}).get("com.openai/codex-statusline-state", {})
        return {
            "contents": [
                {
                    "uri": URI,
                    "mimeType": "application/json",
                    "text": json.dumps(render(state), ensure_ascii=False),
                }
            ]
        }
    raise KeyError(method)


def main():
    for line in sys.stdin.buffer:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or not isinstance(
                request.get("method"), str
            ):
                reply["error"] = {"code": -32600, "message": "Invalid request"}
            elif "id" not in request:
                continue
            else:
                reply["id"] = request["id"]
                reply["result"] = respond(request["method"], request.get("params", {}))
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        except (TypeError, ValueError, AttributeError):
            reply["error"] = {"code": -32602, "message": "Invalid parameters"}
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
