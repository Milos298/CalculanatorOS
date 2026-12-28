"""Standalone CalculanatorOS calculator using the safe OS expression parser."""
from CalculanatorOS import calculate


def main():
    print("CalculanatorOS Calculator — enter an expression or Q to return.")
    while True:
        expression = input("calc> ").strip()
        if expression.lower() in ("q", "quit", "exit"):
            print("Calculator closed.")
            return
        try:
            print("=", calculate(expression))
        except ValueError as error:
            print("Expression error:", error)


if __name__ == "__main__":
    main()
