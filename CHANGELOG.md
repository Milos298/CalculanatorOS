# Changelog

## 0.8.0 BETA — 2026-11-28

- Restored the neon Cyberpunk visual identity and added a searchable desktop app launcher (`Ctrl+Space`).
- Added desktop Network Control Center, System Monitor, Calendar, Instrument Panel, File Manager, Security Center, Web Browser, and OS Python Editor.
- Added masked in-app password changes that verify the current local account password and continue storing only a salted hash.
- Added terminal apps for managing downloads, opening websites, and launching the Matrix animation; translated the standalone calculator and instrument scripts to English and connected them to the safe PC calculator/panel.
- Added read-only host memory, storage, uptime, battery, network, Wi-Fi, Bluetooth, and process information. PC GPIO and Pico sensors are clearly marked unavailable/simulated.
- Added sandboxed `FILE` operations for listing, reading, writing, creating, and deleting files inside `CalculanatorOS_Files` only.
- Added persistent simple command shortcuts (`ALIAS`) and in-memory, session-only command history (`HISTORY`).
- Added calendar and host-monitor terminal commands.
- Extended the updater to verify and install the complete PC application set, with backups and a repair path for missing or changed components.
- Fixed the boot-image builder to include the shared PC modules and made the ISO workflow run when those modules change.
- Added a Windows/Linux GitHub test workflow and offline PC tests for the Pico calculator and simulated LED driver.
- Added a release packager that generates the full source ZIP and checksummed multi-file updater manifest.
- Updated the Pico firmware edition to 0.7.1 BETA with bounded onboard LED blinking and Wi-Fi radio controls/help.

CalculanatorOS remains a Python desktop/firmware project rather than a custom kernel. The PC ISO is based on Debian Live; the Pico edition runs on MicroPython.
