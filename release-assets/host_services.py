"""Read-only host information shared by the PC shell and graphical desktop.

These helpers use the Python standard library and fixed operating-system
commands. They never invoke a shell or accept a command string from a user.
"""
import csv
import asyncio
import io
import os
import platform
import shutil
import socket
import subprocess
import time


def _run(arguments, timeout=8):
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, errors="replace",
                                check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, type(error).__name__
    output = (result.stdout or result.stderr or "").strip()
    if result.returncode:
        return None, output or "Command exited with code " + str(result.returncode)
    return output, None


def memory_usage():
    """Return (used_bytes, total_bytes), or (None, None) if unavailable."""
    if os.name == "nt":
        try:
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong), ("memory_load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                    ("avail_extended_virtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.total_phys - status.avail_phys, status.total_phys
        except Exception:
            return None, None
    try:
        values = {}
        with open("/proc/meminfo", "r", encoding="ascii") as file:
            for line in file:
                key, value = line.split(":", 1)
                parts = value.strip().split()
                if parts and parts[0].isdigit():
                    values[key] = int(parts[0]) * (1024 if len(parts) > 1 and parts[1] == "kB" else 1)
        total = values.get("MemTotal")
        available = values.get("MemAvailable", values.get("MemFree"))
        if total is not None and available is not None:
            return total - available, total
    except (OSError, ValueError):
        pass
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        total = page_size * os.sysconf("SC_PHYS_PAGES")
        available = page_size * os.sysconf("SC_AVPHYS_PAGES")
        return total - available, total
    except (AttributeError, OSError, ValueError):
        return None, None


def uptime_seconds():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
            return int(ctypes.windll.kernel32.GetTickCount64() // 1000)
        except Exception:
            return None
    try:
        with open("/proc/uptime", "r", encoding="ascii") as file:
            return int(float(file.read().split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def battery_status():
    """Describe a host battery when one is exposed by the operating system."""
    if os.name == "nt":
        try:
            import ctypes

            class PowerStatus(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("Reserved1", ctypes.c_ubyte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

            status = PowerStatus()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                if status.BatteryLifePercent <= 100:
                    power = "charging" if status.ACLineStatus == 1 else "on battery"
                    return str(status.BatteryLifePercent) + "%, " + power
                if status.ACLineStatus == 1:
                    return "AC power; battery percentage unavailable"
        except Exception:
            pass
        return "No battery information available (desktop or unavailable driver)."
    root = "/sys/class/power_supply"
    try:
        for name in sorted(os.listdir(root)):
            folder = os.path.join(root, name)
            try:
                with open(os.path.join(folder, "type"), "r", encoding="ascii") as file:
                    if file.read().strip() != "Battery":
                        continue
                with open(os.path.join(folder, "capacity"), "r", encoding="ascii") as file:
                    level = file.read().strip()
                try:
                    with open(os.path.join(folder, "status"), "r", encoding="ascii") as file:
                        state = file.read().strip().lower()
                except OSError:
                    state = "state unknown"
                return level + "%, " + state
            except OSError:
                continue
    except OSError:
        pass
    return "No battery detected (desktop or unsupported hardware)."


def system_snapshot(storage_path=None):
    storage_path = storage_path or os.getcwd()
    try:
        disk = shutil.disk_usage(storage_path)
        disk_text = "{:.1f} GiB free of {:.1f} GiB".format(
            disk.free / (1024 ** 3), disk.total / (1024 ** 3))
    except OSError:
        disk_text = "unavailable"
    used, total = memory_usage()
    if total:
        memory_text = "{:.1f} / {:.1f} GiB ({:.0f}%)".format(
            used / (1024 ** 3), total / (1024 ** 3), used * 100 / total)
    else:
        memory_text = "unavailable"
    uptime = uptime_seconds()
    if uptime is None:
        uptime_text = "unavailable"
    else:
        days, remainder = divmod(uptime, 86400)
        hours, remainder = divmod(remainder, 3600)
        minutes, seconds = divmod(remainder, 60)
        uptime_text = "{}d {:02d}:{:02d}:{:02d}".format(days, hours, minutes, seconds)
    try:
        host = socket.gethostname()
    except OSError:
        host = "unknown"
    return {
        "host": host,
        "os": platform.platform(),
        "architecture": platform.machine() or "unknown",
        "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 0,
        "memory": memory_text,
        "disk": disk_text,
        "uptime": uptime_text,
        "battery": battery_status(),
    }


def process_snapshot(limit=15):
    """Return a compact, read-only process list with OS-safe argument arrays."""
    limit = max(1, min(int(limit), 50))
    if os.name == "nt":
        output, error = _run(["tasklist", "/fo", "csv", "/nh"])
        if error:
            return "Process list unavailable: " + error
        rows = []
        for row in csv.reader(io.StringIO(output)):
            if len(row) >= 2:
                rows.append((row[0], row[1]))
        header = "IMAGE NAME                              PID"
        body = ["{:<38} {}".format(name[:38], pid) for name, pid in rows[:limit]]
    else:
        ps = shutil.which("ps")
        if not ps:
            return "The 'ps' utility is not installed."
        output, error = _run([ps, "-eo", "pid=,comm=,pcpu=,pmem=", "--sort=-pcpu"], timeout=12)
        if error:
            return "Process list unavailable: " + error
        header = "PID     PROCESS                         CPU%   MEM%"
        body = []
        for line in output.splitlines()[:limit]:
            fields = line.split(None, 3)
            if len(fields) == 4:
                body.append("{:<7} {:<30} {:>5} {:>6}".format(fields[0], fields[1][:30], fields[2], fields[3]))
    return "\n".join([header] + body) if body else "No process information was returned."


def network_snapshot():
    if os.name == "nt":
        output, error = _run(["ipconfig"])
    elif platform.system() == "Linux" and shutil.which("ip"):
        addresses, address_error = _run([shutil.which("ip"), "-brief", "address"])
        routes, route_error = _run([shutil.which("ip"), "route", "show", "default"])
        if addresses is None and routes is None:
            return "Network details unavailable: " + str(address_error or route_error)
        output = "INTERFACES\n{}\n\nDEFAULT ROUTE\n{}".format(
            addresses or "unavailable", routes or "No default route")
        error = None
    else:
        output, error = _run(["ifconfig"] if shutil.which("ifconfig") else ["ipconfig"])
    if error:
        try:
            addresses = sorted({item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None)
                                if item[0] in (socket.AF_INET, socket.AF_INET6)})
        except OSError:
            addresses = []
        return "Network command unavailable ({}). Host addresses: {}".format(
            error, ", ".join(addresses) if addresses else "unavailable")
    return output


def wifi_snapshot():
    """Read Wi-Fi adapter state without changing the connection."""
    if os.name == "nt":
        output, error = _run(["netsh", "wlan", "show", "interfaces"])
    elif platform.system() == "Linux" and shutil.which("nmcli"):
        output, error = _run([shutil.which("nmcli"), "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"])
    else:
        return "Wi-Fi status is not available on this operating system."
    if error:
        return "Wi-Fi status unavailable: " + error
    return output or "No Wi-Fi adapter information was returned."


def wifi_scan():
    """Return a visible-network scan, or a useful missing-adapter message."""
    if os.name == "nt":
        output, error = _run(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout=20)
    elif platform.system() == "Linux" and shutil.which("nmcli"):
        output, error = _run([shutil.which("nmcli"), "--fields", "IN-USE,SSID,SECURITY,SIGNAL",
                              "device", "wifi", "list"], timeout=25)
    else:
        return "Wi-Fi scan requires a supported Windows or Linux wireless adapter."
    if error:
        if platform.system() == "Linux":
            return "Wi-Fi scan failed: {}\nA VirtualBox NAT/bridged adapter is virtual Ethernet; attach a USB Wi-Fi adapter to scan nearby networks.".format(error)
        return "Wi-Fi scan failed: " + error
    return output or "No nearby Wi-Fi networks were found."


def bluetooth_snapshot():
    if os.name == "nt":
        command = ("Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | "
                   "Select-Object Status,FriendlyName | Format-Table -AutoSize")
        output, error = _run(["powershell", "-NoProfile", "-Command", command], timeout=15)
    elif shutil.which("bluetoothctl"):
        output, error = _run([shutil.which("bluetoothctl"), "show"])
    else:
        return "Bluetooth status unavailable: BlueZ tools are not installed."
    if error:
        return "Bluetooth status unavailable: " + error
    return output or "No Bluetooth adapter was reported by the host."


def bluetooth_scan(timeout=5):
    """Scan BLE advertisements when the optional Bleak adapter is installed."""
    try:
        from bleak import BleakScanner
    except ImportError:
        return "Bluetooth LE scanning requires the optional Python package 'bleak'."
    try:
        devices = asyncio.run(BleakScanner.discover(timeout=max(1, min(int(timeout), 10))))
    except RuntimeError as error:
        return "Bluetooth scan could not start: " + str(error)
    except Exception as error:
        return "Bluetooth scan failed: " + type(error).__name__ + ": " + str(error)
    if not devices:
        return "No Bluetooth LE advertisements were detected."
    rows = []
    for device in devices[:50]:
        rows.append("- {} | {} | RSSI {} dBm".format(
            getattr(device, "name", None) or "(unnamed)",
            getattr(device, "address", "unknown"), getattr(device, "rssi", "?")))
    return "\n".join(rows)
