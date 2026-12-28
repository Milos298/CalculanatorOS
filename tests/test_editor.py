import os
import tempfile
import unittest
from unittest import mock

import CalculanatorOS as os_shell


class SourceEditorTests(unittest.TestCase):
    def test_valid_edit_is_backed_up_and_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            data_folder = os.path.join(folder, "CalculanatorOS_Files")
            os.makedirs(data_folder)
            source_path = os.path.join(folder, "lesson.py")
            with open(source_path, "w", encoding="utf-8") as file:
                file.write("VALUE = 1\n")
            with mock.patch.object(os_shell, "BASE_DIR", folder), mock.patch.object(os_shell, "FILES_DIR", data_folder):
                backup = os_shell.save_source_file("lesson.py", "VALUE = 2\n")
            with open(source_path, "r", encoding="utf-8") as file:
                self.assertEqual(file.read(), "VALUE = 2\n")
            with open(backup, "r", encoding="utf-8") as file:
                self.assertEqual(file.read(), "VALUE = 1\n")

    def test_syntax_error_does_not_replace_original_source(self):
        with tempfile.TemporaryDirectory() as folder:
            data_folder = os.path.join(folder, "CalculanatorOS_Files")
            os.makedirs(data_folder)
            source_path = os.path.join(folder, "lesson.py")
            with open(source_path, "w", encoding="utf-8") as file:
                file.write("VALUE = 1\n")
            with mock.patch.object(os_shell, "BASE_DIR", folder), mock.patch.object(os_shell, "FILES_DIR", data_folder):
                with self.assertRaises(SyntaxError):
                    os_shell.save_source_file("lesson.py", "VALUE =\n")
            with open(source_path, "r", encoding="utf-8") as file:
                self.assertEqual(file.read(), "VALUE = 1\n")

    def test_source_editor_rejects_paths_and_non_python_names(self):
        with self.assertRaises(ValueError):
            os_shell.save_source_file("../outside.py", "VALUE = 1\n")
        with self.assertRaises(ValueError):
            os_shell.save_source_file("notes.txt", "not Python")


if __name__ == "__main__":
    unittest.main()
