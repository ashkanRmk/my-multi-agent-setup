import tempfile
import unittest
from pathlib import Path

from warp.project_registry import (DuplicateProjectError, InvalidProjectError,
                                   ProjectNotFoundError, ProjectRegistry)


class RegistryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.config = self.root / "config/projects.json"
        self.registry = ProjectRegistry(self.config)
        self.folder = self.root / "پروژه café"
        self.folder.mkdir()

    def test_lifecycle(self):
        p = self.registry.register(self.folder)
        self.assertEqual(p.name, self.folder.name)
        self.assertEqual(ProjectRegistry(self.config).get(p.id), p)
        moved = self.root / "new location"
        self.folder.rename(moved)
        self.assertFalse(self.registry.list_projects()[0].exists)
        self.registry.update(p.id, name="New label")
        updated = self.registry.update(p.id, path=moved)
        self.assertEqual((updated.id, updated.name, updated.path), (p.id, "New label", moved))
        marker = moved / "keep"
        marker.write_text("safe")
        self.registry.remove(p.id)
        self.assertEqual(marker.read_text(), "safe")
        with self.assertRaises(ProjectNotFoundError):
            self.registry.remove(p.id)

    def test_aliases_and_duplicates(self):
        link = self.root / "alias"
        link.symlink_to(self.folder)
        p = self.registry.register(link)
        self.assertEqual(p.path, self.folder)
        for path in (link, self.folder, self.folder / ".." / self.folder.name):
            with self.assertRaises(DuplicateProjectError):
                self.registry.register(path)
        other = self.registry.register(self.root, p.name)
        with self.assertRaises(DuplicateProjectError):
            self.registry.update(other.id, path=link)
        self.assertEqual(self.registry.get(other.id), other)

    def test_invalid_inputs(self):
        file = self.root / "file"
        file.touch()
        for value in ("", file, self.root / "missing"):
            with self.assertRaises(InvalidProjectError):
                self.registry.register(value)
        with self.assertRaises(InvalidProjectError):
            self.registry.register(self.folder, "  ")
        self.assertFalse(self.config.exists())
