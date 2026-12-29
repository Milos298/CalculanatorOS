import importlib.util
import math
import pathlib
import unittest

from calc_math import calculate


class ExtendedCalculatorTests(unittest.TestCase):
    def test_numbers_and_operators(self):
        for expression, expected in (("2 + 3 * 4", 14), ("1,5 + 2.5", 4),
                                     ("2^3^2", 512), ("-2^2", -4),
                                     ("sqrt(9)", 3), ("sin(pi / 2)", 1),
                                     ("cos(0)", 1), ("tan(0)", 0)):
            with self.subTest(expression=expression):
                self.assertAlmostEqual(calculate(expression), expected)

    def test_invalid_input(self):
        for expression in ("2 3", "1.2.3", "2 / 0", "(2+3", "sqrt(-1)", "2^101", ""):
            with self.subTest(expression=expression):
                with self.assertRaises((ValueError, OverflowError)):
                    calculate(expression)

    def test_pico_modular_matches(self):
        path = pathlib.Path(__file__).resolve().parents[1] / "Pico-Modular" / "calculator.py"
        spec = importlib.util.spec_from_file_location("pico_calculator", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertAlmostEqual(module.calculate("sqrt(16) + pi"), 4 + math.pi)
        with self.assertRaises(ValueError):
            module.calculate("2 3")


if __name__ == "__main__":
    unittest.main()
