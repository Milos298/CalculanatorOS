# CalculanatorOS

CalculanatorOS is an experimental Python project with two separate editions: MicroPython firmware for Raspberry Pi Pico 2 W/WH and a Debian-based PC edition. The PC ISO boots Debian and opens the CalculanatorOS desktop; the Pico version runs as firmware through a USB serial console. These are separate builds, and neither is a custom operating-system kernel.

## Raspberry Pi Pico 2 W / WH

- [`Pico-Modular/`](Pico-Modular/): learning version split into modules. Copy all `.py` files to the Pico and keep `main.py` beside the other modules.
- [`Pico-SingleFile/calculanator_os.py`](Pico-SingleFile/calculanator_os.py): standalone version; upload it to the Pico as `main.py`.
- [`PICO-README.md`](PICO-README.md): Pico setup steps, commands, storage, hardware notes, and limitations.

The Pico edition has a system dashboard, app launcher, settings saved in flash, calculator, notes, files and network tools. `LED ON/OFF/BLINK` controls the onboard LED, and `WIFI HELP` lists radio, scan, connection, and status commands. Its LED, Wi-Fi, Bluetooth LE, and RP2350 chip-temperature sensor use the board hardware. The Pico board has no built-in screen, so its text appears in Thonny or another USB serial terminal; the PC terminal controls its window size and colors.

`SHUTDOWN` explains how to turn off the board by unplugging its USB power. `REBOOT` restarts after a confirmation. `EXIT` returns to the MicroPython prompt while leaving the board powered.

## PC edition

The root [`CalculanatorOS.py`](CalculanatorOS.py) file provides the command shell. [`CalculanatorOS_Desktop.py`](CalculanatorOS_Desktop.py) adds a responsive desktop with calculator, notes, files, themes, and a custom wallpaper picker. Use **Esc** or **F11** to leave full screen.

The PC edition now starts with a neon Cyberpunk theme. Change it in Personalize or with `SETTINGS THEME CYBERPUNK`. Press **Ctrl+Space** or choose **APPS** in the desktop header to search the app launcher. The desktop includes a calculator, notes, confined file manager, calendar, network center, live system monitor, instrument panel, Security Center, browser, and settings. The Security Center can change the local app password after verifying the current one. The **OS Python Editor** is also available in the app launcher; it syntax-checks edits and saves a backup before changing a top-level Python source file.

The terminal app menu can launch the calculator, notes, settings, simulated instrument panel, unit converter, dashboard, password generator, stopwatch, confined file manager, downloads manager, browser, Matrix animation, Python editor, desktop, system tools, process monitor, network center, and calendar. The desktop launcher has its own simple registry in `CalculanatorOS_Desktop.py`; add a tuple with an app key, title, description, and callback to `self.app_registry`. `SYSINFO`, `MEMORY`, `PROCESSES`, `BATTERY`, `NETWORK`, `CALENDAR`, `ALIAS`, and `HISTORY` provide additional host tools. `FILE LIST/READ/WRITE/MKDIR/TOUCH/DELETE` works only inside `CalculanatorOS_Files`; delete and overwrite operations ask for confirmation. `ALIAS` shortcuts are saved in settings, while `HISTORY` stays in memory for the current session and redacts note text, addresses, and file paths.

The `WIFI` command shows adapter status; use `WIFI CHECK` for diagnostics, `WIFI HELP` for commands, and `WIFI SCAN` to list nearby networks. Linux uses NetworkManager, while Windows uses `netsh`. The boot ISO includes NetworkManager, BlueZ, and common Wi-Fi firmware; some adapters may need additional firmware.

VirtualBox's usual NAT or bridged adapter provides network access to the guest but does not expose nearby Wi-Fi networks to it. For `WIFI SCAN` inside a VM, attach a USB Wi-Fi adapter to the guest. Oracle's [VirtualBox networking guide](https://download.virtualbox.org/virtualbox/7.2.22/UserManual.pdf) explains its guest adapter and bridged networking.

The shell has `SHUTDOWN` and `REBOOT` with confirmation, `DESKTOP` to reopen the UI, and `SCREEN` to show the detected resolution. `CALC SUDO` requires the app password and an exact confirmation for limited APT and power actions; it does not open an unrestricted root shell. The OS Python Editor only edits source files next to the desktop app, validates syntax, and creates a backup before saving. Restart CalculanatorOS for source changes to take effect.

The [`boot-image/`](boot-image/) folder builds an x86-64 Debian Live ISO for a PC or VirtualBox. It is separate from the Pico firmware. A live session is temporary unless persistence or a writable system disk is configured. See [`boot-image/README.md`](boot-image/README.md) for build and boot instructions.

Run the PC and offline Pico checks with `python -m unittest discover -s tests -v`. The Pico tests use a fake LED driver on the PC; Wi-Fi, BLE, temperature sensing, and boot behavior still need a real Pico 2 W/WH for hardware validation.

The GitHub Actions workflow builds the ISO when the PC app, shared modules, or image builder changes. It uploads the ISO and checksum as workflow artifacts; it does not automatically create a public release.

Before a PC release, run `python tools/package_release.py`. It creates a source ZIP and refreshes the four checksummed PC files plus `calculanatoros-update.json` in `release-assets/`. Upload those five items individually as GitHub Release assets; also attach the built Debian ISO and its `.sha256` file. The PC `UPDATE` command verifies and installs all four application files, saves backups, and can repair missing or changed files.

Download published PC and Pico builds from the [CalculanatorOS Releases page](https://github.com/Milos298/CalculanatorOS/releases). The source ZIP contains both the Debian PC edition and the Pico firmware folders.
