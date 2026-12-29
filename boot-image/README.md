# Building the CalculanatorOS VirtualBox/PC image

The desktop launcher appends its startup output to
`~/CalculanatorOS_Files/boot.log`. This log covers desktop startup, while
kernel messages remain in the Debian system journal.

The live ISO is read-only. Files created during a live session disappear after
shutdown unless the session has a separately configured Debian Live persistence
volume. VirtualBox can provide a separate virtual disk for that purpose.

The ISO uses the Czech keyboard layout and includes Firefox ESR. The build
workflow runs calculator tests before creating the image.

This folder builds an **x86-64 Debian Live ISO**. After first registration,
the PC image opens the CalculanatorOS graphical desktop. The desktop detects
the display size, fits its layout and terminal window to that screen, and
offers a theme and custom wallpaper picker. Use **Ctrl+Space** or **APPS** in
the header to find Calculator, Notes, Network, System Monitor, Calendar, File
Manager, Instruments, Personalize, Web Browser, and the OS Python Editor. The
command shell remains available from the Terminal card or by choosing `shell`
as startup. The internal File Manager is limited to `CalculanatorOS_Files`.

The ISO is for 64-bit PCs and VirtualBox. It is separate from the MicroPython
firmware for Raspberry Pi Pico 2 W. A Pico UF2 image cannot boot as a
VirtualBox PC image, and this x86-64 ISO cannot boot on the Pico.

## Build on Debian 13 (Trixie)

Install the build tools:

```sh
sudo apt update
sudo apt install live-build debootstrap debian-archive-keyring xorriso squashfs-tools isolinux syslinux-common grub-pc-bin grub-efi-amd64-bin mtools dosfstools
```

From the root of the downloaded CalculanatorOS source tree, build the image:

```sh
sudo bash ./boot-image/build-iso.sh
```

The resulting ISO and its SHA-256 file are written to `dist/`:

```text
dist/CalculanatorOS-live-amd64.iso
dist/CalculanatorOS-live-amd64.iso.sha256
```

Use Debian 13 (Trixie) for a local build so the host's `live-build` version
matches the target distribution. GitHub Actions builds inside a Debian Trixie
container. The first build downloads Debian packages and needs an internet
connection and several gigabytes of free disk space.

The PC ISO contains NetworkManager (`nmcli`), BlueZ, Bleak, and common Intel,
Realtek, Broadcom, and Atheros Wi-Fi firmware. A few adapters may need extra
firmware. Type `WIFI HELP` for commands and `WIFI CHECK` for adapter diagnostics.

In VirtualBox, NAT and bridged networking give the guest network access but the
guest sees its virtual adapter as a wired interface. `WIFI SCAN` needs a USB
Wi-Fi adapter attached directly to the guest; the default virtual network
adapter cannot list nearby wireless networks.

## Boot it in VirtualBox

Create a Linux/Debian (64-bit) VM, attach the ISO as its optical disk, and
start it with at least 2 GB RAM. The graphical desktop starts after registration.
Press **Esc** or **F11** to leave full screen. In VirtualBox, **Right Ctrl**
releases the host key; **Alt+F4** or the desktop's Return to Shell option closes
the desktop.

Type `DESKTOP` from the shell to reopen the UI. `SCREEN` shows the detected
display resolution and terminal dimensions. `WALLPAPER <path>` selects an
image and `WALLPAPER DEFAULT` resets it; the Personalize card opens visual
settings. PNG, JPG, GIF, BMP, and WEBP images are supported when Pillow is
installed. The desktop scales its cards and terminal window to the current
display size.

The System Monitor displays host memory, storage, battery, uptime, and a
read-only process list. The Network Control Center reports host interfaces,
Wi-Fi and Bluetooth status, and optional BLE scans. The Python Editor edits
top-level CalculanatorOS `.py` files, checks syntax before saving, and creates
a dated backup in `CalculanatorOS_Files/Backups`.

The shell has `SHUTDOWN` and `REBOOT` commands with a confirmation prompt.
`CALC SUDO` re-checks the CalculanatorOS password and requires an exact command
confirmation for SHUTDOWN, REBOOT, APT UPDATE, or APT INSTALL. It does not
provide an unrestricted root shell. Debian may separately request its system
account password. A Live session is temporary: saved files and settings are
lost at shutdown unless persistence or a writable system disk is configured.

## Automated build in GitHub Actions

The repository workflow at `.github/workflows/build-calculanatoros-iso.yml`
builds the ISO on pushes to `main` that change the PC app, its shared modules,
or image builder. It can also be started manually and uploads the ISO and
checksum as a workflow artifact. Publish that artifact as a GitHub Release
asset when ready to distribute a version publicly.
