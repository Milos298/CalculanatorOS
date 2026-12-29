"""Arithmetic shared by the PC and MicroPython editions. Angles use radians."""
import math


class CalculatorParser:
    def __init__(self, expression):
        if not isinstance(expression, str) or not expression.strip():
            raise ValueError("Enter a mathematical expression.")
        if len(expression) > 256:
            raise ValueError("Expression is too long (maximum 256 characters).")
        # Preserve whitespace as a separator so '2 3' cannot become '23'.
        self.text = expression.lower().replace(",", ".")
        self.pos = 0
        self.depth = 0

    def peek(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def consume(self, char):
        if self.peek() == char:
            self.pos += 1
            return True
        return False

    def expression(self):
        value = self.term()
        while self.peek() in ("+", "-"):
            op = self.peek()
            self.pos += 1
            right = self.term()
            value = value + right if op == "+" else value - right
        return value

    def term(self):
        value = self.unary()
        while True:
            op = self.peek()
            if op not in ("*", "/") or self.text[self.pos:self.pos + 2] == "**":
                break
            self.pos += 1
            right = self.unary()
            if op == "/":
                if right == 0:
                    raise ValueError("Division by zero is not allowed.")
                value /= right
            else:
                value *= right
        return value

    def unary(self):
        sign = 1
        while self.peek() in ("+", "-"):
            if self.peek() == "-":
                sign = -sign
            self.pos += 1
        return sign * self.power()

    def power(self):
        value = self.atom()
        self.peek()
        if self.text[self.pos:self.pos + 2] == "**":
            self.pos += 2
        elif self.consume("^"):
            pass
        else:
            return value
        exponent = self.nested_unary()
        if abs(exponent) > 100:
            raise ValueError("Exponent must be between -100 and 100.")
        try:
            result = value ** exponent
            if isinstance(result, complex):
                raise ValueError("Complex results are not supported.")
            return result
        except (OverflowError, ZeroDivisionError):
            raise ValueError("Power is outside the supported range.")

    def nested_unary(self):
        self.depth += 1
        if self.depth > 24:
            raise ValueError("Expression is nested too deeply.")
        try:
            return self.unary()
        finally:
            self.depth -= 1

    def atom(self):
        if self.consume("("):
            self.depth += 1
            if self.depth > 24:
                raise ValueError("Expression is nested too deeply.")
            try:
                value = self.expression()
                if not self.consume(")"):
                    raise ValueError("Missing closing parenthesis.")
                return value
            finally:
                self.depth -= 1
        char = self.peek()
        start = self.pos
        if char.isalpha():
            while self.pos < len(self.text) and self.text[self.pos].isalpha():
                self.pos += 1
            name = self.text[start:self.pos]
            if name == "pi":
                return math.pi
            functions = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan}
            if name not in functions:
                raise ValueError("Unknown function: " + name)
            if not self.consume("("):
                raise ValueError("Expected an opening parenthesis.")
            self.depth += 1
            if self.depth > 24:
                raise ValueError("Expression is nested too deeply.")
            try:
                value = self.expression()
                if not self.consume(")"):
                    raise ValueError("Missing closing parenthesis.")
                return functions[name](value)
            finally:
                self.depth -= 1
        dot = False
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if "0" <= char <= "9":
                self.pos += 1
            elif char == "." and not dot:
                dot = True
                self.pos += 1
            else:
                break
        if self.pos == start:
            raise ValueError("Expected a number.")
        try:
            return float(self.text[start:self.pos])
        except ValueError:
            raise ValueError("Enter a valid number.")

    def parse(self):
        value = self.expression()
        if self.peek():
            raise ValueError("Unexpected character: " + self.text[self.pos])
        return value


def calculate(expression):
    return CalculatorParser(expression).parse()
