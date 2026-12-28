import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pico_calculator = load_module("pico_calculator_under_test", ROOT / "Pico-Modular" / "calculator.py")
pico_devices = load_module("pico_devices_under_test", ROOT / "Pico-Modular" / "devices.py")


class PicoOfflineTests(unittest.TestCase):
    def test_pico_calculator_without_micro_python_runtime(self):
        self.assertEqual(pico_calculator.calculate("2*(3+4)"), 14)
        with self.assertRaisesRegex(ValueError, "Division by zero"):
            pico_calculator.calculate("4/0")

    def test_led_blink_uses_a_fake_board_and_leaves_led_off(self):
        values = []

        class FakePin:
            OUT = 1

            def __init__(self, _name, _mode):
                pass

            def value(self, state=None):
                if state is not None:
                    values.append(state)
                return 0

        fake_machine = types.ModuleType("machine")
        fake_machine.Pin = FakePin
        with mock.patch.dict(sys.modules, {"machine": fake_machine}), mock.patch.object(pico_devices.time, "sleep"):
            success, message = pico_devices.led_blink(2)
        self.assertTrue(success, message)
        self.assertEqual(values, [1, 0, 1, 0, 0])

    def test_led_blink_rejects_unbounded_counts(self):
        success, message = pico_devices.led_blink(21)
        self.assertFalse(success)
        self.assertIn("1 to 20", message)


if __name__ == "__main__":
    unittest.main()
