import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import CalculanatorOS as os_shell


class ShellPreferenceTests(unittest.TestCase):
    def test_alias_shortcuts_cannot_shadow_system_commands(self):
        settings = {"aliases": {}}
        output = io.StringIO()
        with mock.patch.object(os_shell, "SETTINGS", settings), mock.patch.object(os_shell, "save_settings"), redirect_stdout(output):
            os_shell.alias_command("exit=APP desktop")
        self.assertNotIn("exit", settings["aliases"])
        self.assertIn("already used", output.getvalue())

    def test_alias_shortcuts_cannot_chain(self):
        settings = {"aliases": {"go": "START example.com"}}
        output = io.StringIO()
        with mock.patch.object(os_shell, "SETTINGS", settings), mock.patch.object(os_shell, "save_settings"), redirect_stdout(output):
            os_shell.alias_command("g=go")
        self.assertNotIn("g", settings["aliases"])
        self.assertIn("cannot point to another shortcut", output.getvalue())

    def test_sensitive_command_history_is_redacted(self):
        cases = {
            "NOTE my private note": "NOTE [text redacted]",
            "FILE WRITE private.txt": "FILE WRITE [path redacted]",
            "START https://example.com/?token=secret": "START [address redacted]",
            "UPDATE SOURCE https://example.com/source": "UPDATE [address redacted]",
            "HELP": "HELP",
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(os_shell.sanitize_history_entry(command), expected)

    def test_old_single_file_install_has_a_safe_missing_module_fallback(self):
        with mock.patch.object(os_shell, "host_services", None), mock.patch.object(os_shell, "workspace_files", None):
            snapshot = os_shell.host_system_snapshot()
            self.assertIn("disk", snapshot)
            output = io.StringIO()
            with redirect_stdout(output):
                os_shell.file_command("LIST")
            self.assertIn("complete CalculanatorOS package", output.getvalue())


if __name__ == "__main__":
    unittest.main()
