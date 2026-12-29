import importlib.util
import pathlib
import types
import unittest
from unittest.mock import patch


path = pathlib.Path(__file__).resolve().parents[1] / "Pico-Modular" / "lab_tools.py"
spec = importlib.util.spec_from_file_location("pico_lab", path)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class FakeADC:
    def __init__(self, pin):
        self.pin = pin

    def read_u16(self):
        return 32768


class FakePWM:
    def __init__(self, pin):
        self.pin = pin
        self.frequency = None
        self.duty = None
        self.stopped = False

    def freq(self, value):
        self.frequency = value

    def duty_u16(self, value):
        self.duty = value

    def deinit(self):
        self.stopped = True


class PicoLabTests(unittest.TestCase):
    def test_adc_range(self):
        machine = types.SimpleNamespace(ADC=FakeADC)
        with patch.dict("sys.modules", machine=machine):
            self.assertAlmostEqual(lab.adc_voltage(26), 1.65, places=3)
            with self.assertRaises(ValueError):
                lab.adc_voltage(25)

    def test_pwm_lifecycle(self):
        machine = types.SimpleNamespace(Pin=lambda pin: pin, PWM=FakePWM)
        with patch.dict("sys.modules", machine=machine):
            lab.pwm_start(15, 1000, 50)
            pwm = lab._pwm
            self.assertEqual(pwm.frequency, 1000)
            self.assertAlmostEqual(pwm.duty, 32768, delta=1)
            lab.pwm_stop()
            self.assertTrue(pwm.stopped)
            self.assertIsNone(lab._pwm)

    def test_invalid_pwm(self):
        for values in ((24, 1000, 50), (15, 0, 50), (15, 1000, 101)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                lab.pwm_start(*values)


if __name__ == "__main__":
    unittest.main()
