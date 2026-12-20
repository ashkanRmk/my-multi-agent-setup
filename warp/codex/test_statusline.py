import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import statusline as hud  # noqa: E402


def exchange(home, *states):
    requests = [("initialize", {}), ("tools/list", {})]
    requests.extend(("resources/read", {
        "uri": hud.URI, "_meta": {"com.openai/codex-statusline-state": state}
    }) for state in states)
    data = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) + "\n"
                   for i, (m, p) in enumerate(requests))
    env = dict(os.environ, CODEX_HOME=str(home))
    env.pop("MULTI_AGENT_ACCOUNTS_FILE", None)
    output = subprocess.check_output([sys.executable, hud.__file__], input=data,
                                     text=True, env=env, timeout=5)
    results = [json.loads(line)["result"] for line in output.splitlines()]
    tool, = results[1]["tools"]
    assert tool["_meta"]["openai/ui"]["entrypoints"] == [
        {"type": "statusline", "resourceUri": hud.URI}]
    trees = []
    for result in results[2:]:
        resource, = result["contents"]
        assert resource["uri"] == hud.URI and resource["mimeType"] == "application/json"
        trees.append(json.loads(resource["text"]))
    assert len(trees) == len(states)
    return trees


class FooterTest(unittest.TestCase):
    def test_accounts(self):
        for suffix, color in (("personal", "magenta"), ("work", "cyan")):
            tree, = exchange(Path.home() / (".codex-" + suffix), {})
            left = tree["children"][0]["children"][0]
            pill = left["children"][-1]
            self.assertEqual(pill, hud.pill(suffix.upper(), color))
            cap, label, end = pill["children"]
            self.assertEqual((cap["children"], end["children"]), (["\ue0b6"], ["\ue0b4"]))
            self.assertEqual(label["props"]["background"], hud.PILL)

    def test_right_side_keeps_off_the_pane_edge(self):
        row = hud.line([hud.text("white", "a")], [hud.text("white", "b")])
        self.assertEqual(row["children"][-1]["children"][-1]["children"], [" "])

    def test_threads(self):
        with tempfile.TemporaryDirectory() as cwd:
            subprocess.run(["git", "init", "-q", "-b", "demo", cwd], check=True)
            state = {
                "app": {"ui_extensions_version": 1},
                "thread": {"id": "a", "workspace": {"cwd": cwd},
                           "model": {"display_name": "GPT", "reasoning_level": "high"},
                           "usage": {"context": {"used_tokens": 8000, "context_window_size": 10000}}},
                "account": {"rate_limits": [{"limit_id": "codex",
                    "secondary_limit": {"window_minutes": 300, "used_percent": 0, "resets_at": 1800000000},
                    "primary_limit": {"window_minutes": 10080, "used_percent": 110, "resets_at": None}}]},
            }
            tree, empty = exchange(cwd, state, {"thread": {"id": "b"}})
            self.assertIsNone(empty)
            identity, usage, spacer = tree["children"]
            self.assertEqual(spacer, hud.gap_row())
            for key in ("gap", "rowGap", "wrap"):
                self.assertIn(key, spacer["props"])
            for row in (identity, usage):
                self.assertEqual(row["props"]["justify"], "between")
                self.assertEqual(row["props"]["wrap"], "wrap")
            left, right = identity["children"]
            for item in ("◆ ", "GPT", "High", " | "):
                self.assertIn(item, str(left))
            for item in (hud.FOLDER + Path(cwd).name, hud.BRANCH + "demo", " | "):
                self.assertIn(item, json.dumps(right, ensure_ascii=False))
            ctx, quota = usage["children"]
            for item in ("CTX ", "80%", "red"):
                self.assertIn(item, str(ctx))
            for item in ("5H ", "0%", "↻", " | ", "7D ", "110%"):
                self.assertIn(item, str(quota))
            self.assertNotIn("left", str(tree))

    def test_spaces_are_kept(self):
        self.assertTrue(hud.text(hud.LABEL, " | ")["props"]["preserveWhitespace"])

    def test_partial(self):
        self.assertEqual(list(hud.limits([{"primary_limit": {"window_minutes": None,
                                                             "used_percent": 12}}])), [])
        fields = str(hud.context_meter({"used_percentage": 50}))
        self.assertIn("yellow", fields)
        self.assertIn("50%", fields)
        self.assertIsNone(hud.context_meter({}))

    def test_meter_has_a_visible_empty_track(self):
        state = {"thread": {"model": {"display_name": "GPT"},
                            "usage": {"context": {"used_percentage": 0}}}}
        tree, = exchange("/unconfigured", state)
        meter = json.dumps(tree, ensure_ascii=False)
        self.assertEqual(meter.count("\U0001FB0B"), hud.BAR)
        self.assertIn("0%", meter)
        self.assertNotIn("\ue0b6", meter)

    def test_reset_uses_the_remaining_duration(self):
        self.assertEqual(hud.reset_time(3699, 0), " ↻ 1h02m")
        self.assertEqual(hud.reset_time(39, 39), "")
