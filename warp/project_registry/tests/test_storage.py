import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from warp.project_registry import ProjectRegistry, RegistryStorageError
from warp.project_registry.storage import default_path


class StorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "projects.json"
        self.registry = ProjectRegistry(self.path)

    def test_xdg(self):
        with patch.dict(os.environ, {"HOME": str(self.root), "XDG_CONFIG_HOME": "relative"}):
            suffix = "session-composer/projects.json"
            self.assertEqual(default_path(), self.root / ".config" / suffix)
            os.environ["XDG_CONFIG_HOME"] = str(self.root)
            self.assertEqual(default_path(), self.root / suffix)

    def test_checkout_guard(self):
        (self.root / ".git").mkdir()
        module = self.root / "warp/project_registry/storage.py"
        with patch("warp.project_registry.storage.__file__", str(module)), \
                patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)}):
            with self.assertRaises(RegistryStorageError):
                ProjectRegistry()
        self.assertFalse((self.root / "session-composer").exists())

    def test_corruption(self):
        row = self.registry.register(self.root).record()
        for raw in ("{", "null", '{"version":2,"projects":[]}',
                    '{"version":1,"version":1,"projects":[]}',
                    '{"version":1,"projects":[{}]}',
                    json.dumps({"version": 1, "projects": [row, row]})):
            self.path.write_text(raw)
            with self.assertRaises(RegistryStorageError):
                self.registry.register(self.root)
            self.assertEqual(self.path.read_text(), raw)

    def test_replace_failure(self):
        p = self.registry.register(self.root)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        before = set(self.root.iterdir())
        with patch("os.replace", side_effect=OSError("failure")):
            with self.assertRaises(RegistryStorageError):
                self.registry.remove(p.id)
        self.assertEqual(self.registry.get(p.id), p)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_concurrent_writers(self):
        folders = [self.root / str(i) for i in range(16)]
        for folder in folders:
            folder.mkdir()
        with ThreadPoolExecutor(max_workers=8) as pool:
            added = list(pool.map(self.registry.register, folders))
        self.assertCountEqual(self.registry.list_projects(), added)

    def test_a_symlink_cannot_replace_the_registry_lock(self):
        existing = self.root / "other-file"
        existing.write_text("existing")
        self.path.with_name(self.path.name + ".lock").symlink_to(existing)
        with self.assertRaises(RegistryStorageError):
            self.registry.register(self.root)
        self.assertEqual(existing.read_text(), "existing")
        self.assertFalse(self.path.exists())
