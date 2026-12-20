import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from warp.project_registry import InvalidProjectError, ProjectRegistry


class DiscoveryTest(unittest.TestCase):
    def test_shallow_read_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HOME": tmp}):
            root = Path(tmp) / "projects"
            for name in ("Zulu/nested", "alpha", ".hidden", "Alpha"):
                (root / name).mkdir(parents=True)
            (root / "link").symlink_to(root / "Zulu")
            (root / "file").touch()
            config = Path(tmp) / "config/projects.json"
            registry = ProjectRegistry(config)
            self.assertEqual([c.name for c in registry.discover()], ["Alpha", "alpha", "Zulu"])
            self.assertFalse(config.parent.exists())
            registry.register("~/projects/Zulu")
            before = config.read_bytes()
            self.assertEqual([c.registered for c in registry.discover(root)], [False, False, True])
            self.assertEqual(before, config.read_bytes())
            with self.assertRaises(InvalidProjectError):
                registry.discover(root / "file")
