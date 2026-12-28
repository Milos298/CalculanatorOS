import unittest

import host_services


class HostServicesTests(unittest.TestCase):
    def test_system_snapshot_has_expected_read_only_fields(self):
        info = host_services.system_snapshot(".")
        for key in ("host", "os", "architecture", "python", "cpu_count", "memory", "disk", "uptime", "battery"):
            with self.subTest(key=key):
                self.assertIn(key, info)
                self.assertIsInstance(info[key], (str, int))

    def test_process_view_is_text_and_bounded(self):
        result = host_services.process_snapshot(3)
        self.assertIsInstance(result, str)
        self.assertLessEqual(len(result.splitlines()), 4)


if __name__ == "__main__":
    unittest.main()
