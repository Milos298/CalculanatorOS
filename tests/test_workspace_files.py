import os
import tempfile
import unittest
from unittest import mock

import workspace_files


class WorkspaceFileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root_patch = mock.patch.object(workspace_files, "USER_ROOT", self.temporary.name)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temporary.cleanup()

    def test_create_list_read_and_atomic_write(self):
        workspace_files.make_directory("Docs")
        workspace_files.create_file("Docs/lesson.txt")
        workspace_files.write_text("Docs/lesson.txt", "Hello, CalculanatorOS!\n")
        self.assertEqual(workspace_files.read_text("Docs/lesson.txt"), "Hello, CalculanatorOS!\n")
        self.assertIn(("lesson.txt", "file", len("Hello, CalculanatorOS!\n".encode("utf-8"))),
                      workspace_files.list_directory("Docs"))

    def test_parent_and_absolute_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Parent-folder"):
            workspace_files.resolve("../outside.txt")
        with self.assertRaisesRegex(ValueError, "relative path"):
            workspace_files.resolve(os.path.abspath("outside.txt"))

    def test_delete_only_removes_selected_regular_file(self):
        workspace_files.create_file("temporary.txt")
        workspace_files.delete_file("temporary.txt")
        with self.assertRaises(FileNotFoundError):
            workspace_files.read_text("temporary.txt")

    def test_size_limit_is_checked(self):
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            workspace_files.write_text("large.txt", "x" * (workspace_files.MAX_TEXT_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
