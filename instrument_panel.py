"""Standalone launcher for the CalculanatorOS instrument panel."""
from CalculanatorOS import instruments


def main():
    print("Instrument Panel — PC readings are marked simulated; Wi-Fi/Bluetooth use host tools.")
    instruments()


if __name__ == "__main__":
    main()
