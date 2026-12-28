"""Interruptible text animation for the CalculanatorOS terminal."""
import random
import time


def main():
    print("Matrix mode — press Ctrl+C to stop.")
    try:
        for _ in range(30):
            print("".join(random.choice("01ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(70)))
            time.sleep(0.08)
    except KeyboardInterrupt:
        print("\nMatrix mode stopped.")


if __name__ == "__main__":
    main()
