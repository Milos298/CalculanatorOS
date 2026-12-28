import unittest

import CalculanatorOS as os_shell


class CalculatorTests(unittest.TestCase):
    def test_valid_precedence_and_parentheses(self):
        self.assertEqual(os_shell.calculate("2*(3+4)"), 14)
        self.assertEqual(os_shell.calculate("-3 + 2 * 5"), 7)

    def test_invalid_expressions_have_clear_errors(self):
        cases = ("1/0", "(2+3", "2+", "__import__('os')")
        for expression in cases:
            with self.subTest(expression=expression):
                with self.assertRaises(ValueError):
                    os_shell.calculate(expression)

    def test_long_expression_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "too long"):
            os_shell.calculate("1" * 257)


if __name__ == "__main__":
    unittest.main()
