"""CalculanatorOS PC command shell for the Debian Live and desktop editions.

GPIO and Pico sensors are not available in PC mode. Hardware-backed Pico
firmware lives in Pico-Modular and Pico-SingleFile.
"""
import datetime
import ast
import calendar as calendar_module
import getpass
import hashlib
import hmac
import json
import os
import platform
import random
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.parse
import urllib.error
import webbrowser
try:
    import host_services
except ImportError:
    host_services = None
try:
    import workspace_files
except ImportError:
    workspace_files = None

VERSION = "0.8.0 BETA"
BUILD = "2026.11.28"
UPDATE_SOURCE_DEFAULT = "https://github.com/Milos298/CalculanatorOS/releases/latest/download/calculanatoros-update.json"
LED_STATE = False
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.join(BASE_DIR, "CalculanatorOS_Files")
ACCOUNT_FILE = os.path.join(BASE_DIR, "CalculanatorOS_users.json")
SETTINGS_FILE = os.path.join(BASE_DIR, "CalculanatorOS_settings.json")
NOTES_FILE = os.path.join(FILES_DIR, "notes.txt")
DOWNLOAD_DIR = os.path.join(FILES_DIR, "Downloads")
PBKDF2_ITERATIONS = 600000
LEGACY_PBKDF2_ITERATIONS = 120000
SETTINGS = {
    "username": "", "theme": "cyberpunk", "startup": "desktop",
    "update_source": UPDATE_SOURCE_DEFAULT, "wallpaper": "", "aliases": {},
}
CURRENT_USER = ""
COMMAND_HISTORY = []
CURRENT_COLOR = "07"
DEFAULT_COLOR = "07"
COLOR_ENABLED = False

CMD_FOREGROUND = (30, 34, 32, 36, 31, 35, 33, 37, 90, 94, 92, 96, 91, 95, 93, 97)
CMD_BACKGROUND = (40, 44, 42, 46, 41, 45, 43, 47, 100, 104, 102, 106, 101, 105, 103, 107)


def enable_terminal_colors():
    """Enable ANSI colors in an attached terminal, including modern Windows consoles."""
    if not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    if os.name == "nt":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint()
            if not ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            if not (mode.value & 0x0004):
                if not ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004):
                    return False
        except Exception:
            return False
    return True


def ansi_color_sequence(code):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9A-Fa-f]{2}", code):
        raise ValueError("Use two hexadecimal digits, for example 0A or 1F.")
    background, foreground = (int(char, 16) for char in code.upper())
    if background == foreground:
        raise ValueError("Background and text colors must be different.")
    return "\033[" + str(CMD_BACKGROUND[background]) + ";" + str(CMD_FOREGROUND[foreground]) + "m"


def set_console_color(code):
    global CURRENT_COLOR
    sequence = ansi_color_sequence(code)
    CURRENT_COLOR = code.upper()
    if not COLOR_ENABLED:
        return False
    sys.stdout.write(sequence)
    sys.stdout.flush()
    return True


def color_command(argument=""):
    global CURRENT_COLOR
    value = argument.strip().upper()
    if value in ("HELP", "/?", "-?"):
        print("Usage: COLOR [background+text]")
        print("Examples: COLOR 0A = black background, green text; COLOR 1F = blue background, bright white text.")
        print("Codes: 0 black, 1 blue, 2 green, 3 aqua, 4 red, 5 purple, 6 yellow, 7 light gray,")
        print("       8 dark gray, 9 bright blue, A bright green, B bright aqua, C bright red,")
        print("       D bright purple, E bright yellow, F white.")
        print("Current color:", CURRENT_COLOR)
        return
    code = value or DEFAULT_COLOR
    try:
        set_console_color(code)
    except ValueError as error:
        print("Invalid color:", error)
        return
    if COLOR_ENABLED:
        print("Console color set to", CURRENT_COLOR + ".")
    else:
        print("Color code saved for this session, but this terminal does not support interactive colors.")


def reset_console_colors():
    if COLOR_ENABLED:
        sys.stdout.write("\033[0m")
        sys.stdout.flush()


def cyberpunk_banner():
    """Draw a compact neon boot banner that also fits a narrow terminal."""
    width = max(36, min(shutil.get_terminal_size((80, 24)).columns, 88))
    border = "+" + "=" * (width - 2) + "+"
    cyan = "\033[96m" if COLOR_ENABLED else ""
    magenta = "\033[95m" if COLOR_ENABLED else ""
    reset = "\033[0m" if COLOR_ENABLED else ""
    print(cyan + border + reset)
    print(cyan + "|" + reset + " CALCULANATOROS :: CYBERPUNK ".center(width - 2) + cyan + "|" + reset)
    print(magenta + "|" + reset + " PC ISO / DESKTOP ".center(width - 2) + magenta + "|" + reset)
    print(cyan + border + reset)
    print(magenta + "[ NEON TERMINAL ]" + reset, "| VERSION =", VERSION, "| BUILD =", BUILD)


def shell_prompt():
    label = (CURRENT_USER + "@calc>") if CURRENT_USER else "calc>"
    if COLOR_ENABLED:
        return "\033[96m" + label + "\033[0m" + ansi_color_sequence(CURRENT_COLOR) + " "
    return label + " "


def password_hash(password, salt, iterations=PBKDF2_ITERATIONS):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()


def save_account(account, account_file):
    """Replace the account file atomically so a partial write cannot corrupt it."""
    account_dir = os.path.dirname(os.path.abspath(account_file))
    os.makedirs(account_dir, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=account_dir,
                                         prefix=".calculanator-account-", suffix=".tmp",
                                         delete=False) as file:
            temp_path = file.name
            json.dump(account, file)
            file.flush()
            os.fsync(file.fileno())
        if os.name != "nt":
            os.chmod(temp_path, 0o600)
        os.replace(temp_path, account_file)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def authenticate(account_file=ACCOUNT_FILE):
    global CURRENT_USER
    try:
        with open(account_file, "r", encoding="utf-8") as file:
            account = json.load(file)
    except FileNotFoundError:
        account = None
    except Exception as error:
        print("Could not load the account file:", error)
        return False

    if account is None:
        print("FIRST LAUNCH — REGISTRATION")
        print("Create your own local account for CalculanatorOS.")
        while True:
            username = input("Username: ").strip()
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", username):
                print("Use 1–32 letters, numbers, dots, hyphens or underscores.")
                continue
            password = getpass.getpass("Password: ")
            confirmation = getpass.getpass("Confirm password: ")
            if len(password) < 8 or len(password) > 1024:
                print("Password must be 8–1024 characters long.")
                continue
            if password != confirmation:
                print("Passwords do not match. Try again.")
                continue
            salt = secrets.token_bytes(16)
            account = {
                "username": username,
                "salt": salt.hex(),
                "password_hash": password_hash(password, salt, PBKDF2_ITERATIONS),
                "iterations": PBKDF2_ITERATIONS,
            }
            try:
                save_account(account, account_file)
            except OSError as error:
                print("Could not save the account:", error)
                return False
            CURRENT_USER = username
            print("Registration complete. Welcome,", username + "!")
            return True

    print("SIGN IN")
    for _ in range(3):
        username = input("Username: ").strip()
        password = getpass.getpass("Password: ")
        try:
            if not isinstance(account, dict):
                raise ValueError("account data must be an object")
            stored_username = account["username"]
            if not isinstance(stored_username, str):
                raise ValueError("username must be text")
            salt = bytes.fromhex(account["salt"])
            stored_hash = account["password_hash"]
            if len(salt) != 16 or not isinstance(stored_hash, str) or len(stored_hash) != 64:
                raise ValueError("invalid password record")
            # Old accounts omit this field and were created with 120,000 rounds.
            iterations = account.get("iterations", LEGACY_PBKDF2_ITERATIONS)
            if iterations not in (LEGACY_PBKDF2_ITERATIONS, PBKDF2_ITERATIONS):
                raise ValueError("unsupported password hash version")
            expected = password_hash(password, salt, iterations)
            username_ok = hmac.compare_digest(username.casefold(), stored_username.casefold())
            password_ok = hmac.compare_digest(expected, stored_hash)
        except (KeyError, TypeError, ValueError) as error:
            print("The account file is invalid:", error)
            return False
        if username_ok and password_ok:
            # Upgrade old hashes after successful verification; never change the password.
            if iterations != PBKDF2_ITERATIONS:
                new_salt = secrets.token_bytes(16)
                upgraded = dict(account)
                upgraded.update({
                    "salt": new_salt.hex(),
                    "password_hash": password_hash(password, new_salt, PBKDF2_ITERATIONS),
                    "iterations": PBKDF2_ITERATIONS,
                })
                try:
                    save_account(upgraded, account_file)
                except OSError:
                    pass  # Keep the successful sign-in even if the upgrade cannot be saved.
            CURRENT_USER = stored_username
            print("Sign-in successful. Welcome,", stored_username + "!")
            return True
        print("Incorrect username or password.")
    print("Too many failed attempts.")
    return False


def change_password(account_file=ACCOUNT_FILE):
    """Change the local app password only after verifying the current password."""
    try:
        with open(account_file, "r", encoding="utf-8") as file:
            account = json.load(file)
        if not isinstance(account, dict):
            raise ValueError("invalid account record")
        salt = bytes.fromhex(account["salt"])
        stored_hash = account["password_hash"]
        iterations = account.get("iterations", LEGACY_PBKDF2_ITERATIONS)
        username = account["username"]
        if (len(salt) != 16 or not isinstance(stored_hash, str) or len(stored_hash) != 64
                or iterations not in (LEGACY_PBKDF2_ITERATIONS, PBKDF2_ITERATIONS)
                or not isinstance(username, str)):
            raise ValueError("invalid account record")
    except (OSError, ValueError, TypeError, KeyError):
        print("Could not read a valid account record.")
        return False
    if not hmac.compare_digest(CURRENT_USER.casefold(), username.casefold()):
        print("The signed-in username does not match the saved account.")
        return False
    current = getpass.getpass("Current password: ")
    expected = password_hash(current, salt, iterations)
    if not hmac.compare_digest(expected, stored_hash):
        print("Current password is incorrect.")
        return False
    new_password = getpass.getpass("New password (8–1024 characters): ")
    confirmation = getpass.getpass("Confirm new password: ")
    if len(new_password) < 8 or len(new_password) > 1024:
        print("Password must be 8–1024 characters long.")
        return False
    if new_password != confirmation:
        print("Passwords do not match.")
        return False
    new_salt = secrets.token_bytes(16)
    account.update({
        "salt": new_salt.hex(),
        "password_hash": password_hash(new_password, new_salt, PBKDF2_ITERATIONS),
        "iterations": PBKDF2_ITERATIONS,
    })
    try:
        save_account(account, account_file)
    except OSError as error:
        print("Could not save the new password:", error)
        return False
    print("Password updated.")
    return True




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




def load_settings():
    """Load known preference fields only; ignore malformed or unknown data."""
    global SETTINGS
    settings = dict(SETTINGS)
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            stored = json.load(file)
        if isinstance(stored, dict):
            if isinstance(stored.get("username"), str):
                settings["username"] = stored["username"][:32]
            if stored.get("theme") in ("cyberpunk", "green", "amber", "plain", "ocean", "violet"):
                settings["theme"] = stored["theme"]
            if stored.get("startup") in ("shell", "menu", "desktop"):
                settings["startup"] = stored["startup"]
            if isinstance(stored.get("wallpaper"), str):
                settings["wallpaper"] = stored["wallpaper"][:2048]
            aliases = stored.get("aliases", {})
            if isinstance(aliases, dict):
                for name, target in aliases.items():
                    if (isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", name)
                            and name.upper() not in RESERVED_ALIAS_NAMES
                            and isinstance(target, str) and 0 < len(target) <= 160
                            and "\n" not in target and "\r" not in target):
                        settings["aliases"][name] = target
            if isinstance(stored.get("update_source"), str):
                try:
                    settings["update_source"] = normalize_update_source(stored["update_source"])
                except ValueError:
                    print("Saved update source is invalid; updates are not configured.")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        print("Settings could not be read; using defaults.")
    SETTINGS = settings
    return SETTINGS


def save_settings():
    os.makedirs(BASE_DIR, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=BASE_DIR,
                                         prefix=".calculanator-settings-", suffix=".tmp",
                                         delete=False) as file:
            temp_path = file.name
            json.dump(SETTINGS, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        if os.name != "nt":
            os.chmod(temp_path, 0o600)
        os.replace(temp_path, SETTINGS_FILE)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def boot_log_text():
    path = os.path.join(FILES_DIR, "boot.log")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as file:
            from collections import deque
            return "".join(deque(file, maxlen=200)) or "The boot log is empty."
    except OSError:
        return "No desktop startup log is available at " + path


def settings_command(argument=""):
    load_settings()
    parts = argument.strip().split(maxsplit=1)
    if not parts:
        print("User:", SETTINGS.get("username") or "(not set)")
        print("Theme:", SETTINGS["theme"])
        print("Startup:", SETTINGS["startup"])
        print("Update source:", SETTINGS.get("update_source") or "(not configured)")
        print("Wallpaper:", SETTINGS.get("wallpaper") or "CalculanatorOS default")
        print("Command shortcuts:", len(SETTINGS.get("aliases", {})))
        print("Usage: SETTINGS THEME <cyberpunk|green|amber|plain|ocean|violet>")
        print("       SETTINGS STARTUP <shell|menu|desktop> | SETTINGS WALLPAPER <path|DEFAULT>")
        return
    if len(parts) != 2:
        print("Usage: SETTINGS THEME <name>, SETTINGS STARTUP <name>, or SETTINGS WALLPAPER <path|DEFAULT>")
        return
    key, value = parts[0].lower(), parts[1].strip()
    normalized = value.lower()
    if key == "theme" and normalized in ("cyberpunk", "green", "amber", "plain", "ocean", "violet"):
        SETTINGS["theme"] = normalized
    elif key == "startup" and normalized in ("shell", "menu", "desktop"):
        SETTINGS["startup"] = normalized
    elif key == "wallpaper":
        wallpaper_command(value)
        return
    else:
        print("Invalid setting. Use a listed theme, startup shell/menu/desktop, or a wallpaper path.")
        return
    try:
        save_settings()
        suffix = " (applies when the desktop starts)" if key == "theme" else " (applies at next start)" if key == "startup" else ""
        print(key.title(), "saved as", value + suffix + ".")
    except OSError as error:
        print("Could not save settings:", error)


def detected_screen_size():
    """Return the active display resolution when the host exposes it."""
    if os.name == "nt":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        except Exception:
            return None
    if os.environ.get("DISPLAY") and shutil.which("xrandr"):
        try:
            result = subprocess.run(["xrandr", "--current"], capture_output=True,
                                    text=True, check=False, timeout=5)
            if result.returncode == 0:
                current = re.search(r"Screen\s+\d+:\s+current\s+(\d+)\s+x\s+(\d+)", result.stdout)
                if current:
                    return int(current.group(1)), int(current.group(2))
                for line in result.stdout.splitlines():
                    if " connected" not in line:
                        continue
                    match = re.search(r"\b(\d+)x(\d+)\+\d+\+\d+", line)
                    if match:
                        return int(match.group(1)), int(match.group(2))
        except (OSError, subprocess.TimeoutExpired):
            pass
    if shutil.which("fbset"):
        try:
            result = subprocess.run(["fbset", "-s"], capture_output=True,
                                    text=True, check=False, timeout=5)
            match = re.search(r"geometry\s+(\d+)\s+(\d+)", result.stdout)
            if result.returncode == 0 and match:
                return int(match.group(1)), int(match.group(2))
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def screen_command(argument=""):
    action = argument.strip().upper()
    if action in ("DESKTOP", "GUI", "AUTO"):
        open_desktop()
        return
    if action in ("TERMINAL", "WINDOW"):
        terminal_window()
        return
    if action and action not in ("INFO", "SIZE"):
        print("Usage: SCREEN [INFO|DESKTOP|TERMINAL]")
        return
    size = detected_screen_size()
    terminal = shutil.get_terminal_size(fallback=(80, 24))
    if size:
        print("Detected display:", str(size[0]) + "x" + str(size[1]))
    else:
        print("Display resolution is not exposed in this text console.")
    print("Current terminal:", terminal.columns, "columns x", terminal.lines, "rows")
    print("The graphical desktop and its terminal window adapt to the detected screen.")
    print("Use SCREEN DESKTOP for the desktop or SCREEN TERMINAL to open a fitted terminal window.")


def wallpaper_command(argument=""):
    load_settings()
    value = argument.strip().strip('"').strip("'")
    if not value:
        print("Current wallpaper:", SETTINGS.get("wallpaper") or "CalculanatorOS default")
        print("Usage: WALLPAPER <image path> | WALLPAPER DEFAULT")
        print("The visual picker is in DESKTOP > Personalize.")
        return
    if value.upper() in ("DEFAULT", "RESET"):
        SETTINGS["wallpaper"] = ""
    else:
        path = os.path.abspath(os.path.expanduser(value))
        if not os.path.isfile(path):
            print("Wallpaper file does not exist:", path)
            return
        try:
            if os.path.getsize(path) > 32 * 1024 * 1024:
                print("Choose an image smaller than 32 MB.")
                return
        except OSError as error:
            print("Could not read wallpaper file:", error)
            return
        if os.path.splitext(path)[1].lower() not in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"):
            print("Use a PNG, JPG, GIF, BMP, or WEBP image.")
            return
        SETTINGS["wallpaper"] = path
    try:
        save_settings()
        print("Wallpaper preference saved. Open DESKTOP to see it.")
    except OSError as error:
        print("Could not save wallpaper preference:", error)


def open_desktop():
    """Launch the responsive Tk desktop, starting X from a text-only Linux console."""
    script = os.path.join(BASE_DIR, "CalculanatorOS_Desktop.py")
    if not os.path.isfile(script):
        print("Desktop app is missing. Add CalculanatorOS_Desktop.py beside this file.")
        return
    if os.name == "nt":
        try:
            env = os.environ.copy()
            env["CALCULANATOROS_FROM_DESKTOP"] = "1"
            pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            interpreter = pythonw if os.path.isfile(pythonw) else sys.executable
            subprocess.Popen([interpreter, script], cwd=BASE_DIR, env=env)
        except OSError as error:
            print("Could not open the desktop:", error)
        return
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        try:
            env = os.environ.copy()
            env["CALCULANATOROS_FROM_DESKTOP"] = "1"
            subprocess.Popen([sys.executable, script], cwd=BASE_DIR, start_new_session=True, env=env)
        except OSError as error:
            print("Could not open the desktop:", error)
        return
    startx = shutil.which("startx")
    launcher = shutil.which("calculanatoros-desktop")
    if not startx or not launcher:
        print("The graphical desktop is not installed in this PC image. Rebuild the ISO with the desktop packages.")
        return
    print("Starting the graphical desktop. Press Esc or F11 to leave full screen.")
    try:
        env = os.environ.copy()
        env["CALCULANATOROS_FROM_DESKTOP"] = "1"
        result = subprocess.run([startx, launcher, "--", ":0", "-nolisten", "tcp"],
                                cwd=BASE_DIR, check=False, timeout=24 * 60 * 60, env=env)
        if result.returncode:
            print("Desktop closed with exit code", result.returncode)
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Could not start the graphical desktop:", error)


def terminal_window():
    """Open a terminal window sized from the current display resolution."""
    if os.name == "nt":
        try:
            env = os.environ.copy()
            env["CALCULANATOROS_FROM_DESKTOP"] = "1"
            subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=BASE_DIR,
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), env=env)
        except OSError as error:
            print("Could not open another terminal:", error)
        return
    if not os.environ.get("DISPLAY"):
        print("You are already in the fitted text terminal. Use DESKTOP to open the graphical desktop.")
        return
    terminal = shutil.which("xterm") or shutil.which("x-terminal-emulator")
    if not terminal:
        print("No terminal window app is installed. Add xterm to the Debian image.")
        return
    size = detected_screen_size()
    width, height = size or (1280, 800)
    columns = max(40, min(170, (width - 48) // 9))
    rows = max(12, min(55, (height - 110) // 18))
    terminal_colors = {
        "cyberpunk": "#00e5ff",
        "green": "#52e0a1", "amber": "#ffc36b", "plain": "#dce7f5",
        "ocean": "#6ad5ff", "violet": "#c7a0ff",
    }
    foreground = terminal_colors.get(SETTINGS.get("theme"), terminal_colors["green"])
    try:
        env = os.environ.copy()
        env["CALCULANATOROS_FROM_DESKTOP"] = "1"
        subprocess.Popen([terminal, "-geometry", f"{columns}x{rows}+24+70",
                          "-fa", "DejaVu Sans Mono", "-fs", "11", "-bg", "#07121d",
                          "-fg", foreground, "-T", "CalculanatorOS Terminal",
                          "-e", sys.executable, os.path.abspath(__file__)],
                         cwd=BASE_DIR, start_new_session=True, env=env)
    except OSError as error:
        print("Could not open another terminal:", error)


def append_note(text):
    os.makedirs(FILES_DIR, exist_ok=True)
    with open(NOTES_FILE, "a", encoding="utf-8") as file:
        file.write(text + "\n")


def file_tree(directory=None, max_depth=8, max_entries=250):
    """Print a bounded tree of the OS sandbox without following links or reading files."""
    root = os.path.abspath(directory or FILES_DIR)
    allowed_root = os.path.abspath(FILES_DIR)
    if os.path.normcase(root) != os.path.normcase(allowed_root):
        raise ValueError("The file tree is limited to the CalculanatorOS_Files folder.")
    os.makedirs(root, exist_ok=True)
    print("CalculanatorOS_Files/")
    shown = 0

    def walk(current, prefix, depth):
        nonlocal shown
        if depth >= max_depth:
            return
        try:
            entries = sorted(os.scandir(current), key=lambda entry: entry.name.casefold())
        except OSError as error:
            print(prefix + "└── [cannot list folder: " + type(error).__name__ + "]")
            return
        for index, entry in enumerate(entries):
            if shown >= max_entries:
                print(prefix + "└── ... (tree limit reached)")
                return
            shown += 1
            last = index == len(entries) - 1
            branch = "└── " if last else "├── "
            try:
                if entry.is_symlink():
                    print(prefix + branch + entry.name + " [link not followed]")
                elif entry.is_dir(follow_symlinks=False):
                    print(prefix + branch + entry.name + "/")
                    walk(entry.path, prefix + ("    " if last else "│   "), depth + 1)
                else:
                    print(prefix + branch + entry.name)
            except OSError:
                print(prefix + branch + entry.name + " [unavailable]")

    walk(root, "", 0)


def files_app():
    file_tree()


def file_manager_app():
    print("File Manager — all paths are confined to CalculanatorOS_Files.")
    print("Type FILE HELP for actions, or /back to return.")
    while True:
        command = input("Files> ").strip()
        if command.lower() in ("/back", "back", "exit"):
            return
        if command:
            file_command(command)


def file_command(argument=""):
    """File tools are intentionally confined to CalculanatorOS_Files."""
    parts = argument.strip().split(maxsplit=1)
    action = parts[0].upper() if parts else "HELP"
    path = parts[1].strip() if len(parts) > 1 else ""
    if workspace_files is None and action not in ("HELP", "TREE"):
        print("The file manager component is missing. Use the complete CalculanatorOS package, then restart.")
        return
    if action in ("HELP", ""):
        print("FILE LIST [folder] | FILE TREE | FILE READ <path> | FILE WRITE <path>")
        print("FILE MKDIR <folder> | FILE TOUCH <path> | FILE DELETE <path>")
        print("All paths stay inside", FILES_DIR)
        return
    try:
        if action in ("LIST", "LS"):
            rows = workspace_files.list_directory(path)
            print("CalculanatorOS_Files/" + (path.strip("/\\") + "/" if path else ""))
            if not rows:
                print("  (empty)")
            for row in rows:
                label = row[0] + ("/" if row[1] == "folder" else "")
                detail = "{} bytes".format(row[2]) if len(row) > 2 else row[1]
                print("  {:<32} {}".format(label, detail))
        elif action == "TREE":
            file_tree()
        elif action == "READ":
            if not path:
                raise ValueError("Usage: FILE READ <path>")
            print(workspace_files.read_text(path), end="")
        elif action == "WRITE":
            if not path:
                raise ValueError("Usage: FILE WRITE <path>")
            destination = workspace_files.resolve(path)
            if os.path.exists(destination) and input("Replace this file? Type OVERWRITE: ").strip() != "OVERWRITE":
                print("Write cancelled.")
                return
            print("Enter text. Type .SAVE on its own line to write, or .CANCEL to discard.")
            lines = []
            while True:
                line = input("| ")
                if line == ".SAVE":
                    break
                if line == ".CANCEL":
                    print("Write cancelled.")
                    return
                lines.append(line)
                if sum(len(item) + 1 for item in lines) > workspace_files.MAX_TEXT_BYTES:
                    print("File size limit reached (2 MiB). Write cancelled.")
                    return
            saved = workspace_files.write_text(path, "\n".join(lines) + ("\n" if lines else ""))
            print("Saved:", saved)
        elif action == "MKDIR":
            if not path:
                raise ValueError("Usage: FILE MKDIR <folder>")
            print("Created folder:", workspace_files.make_directory(path))
        elif action == "TOUCH":
            if not path:
                raise ValueError("Usage: FILE TOUCH <path>")
            print("Created file:", workspace_files.create_file(path))
        elif action == "DELETE":
            if not path:
                raise ValueError("Usage: FILE DELETE <path>")
            target = workspace_files.resolve(path)
            if not os.path.isfile(target):
                raise FileNotFoundError("Only regular files can be deleted.")
            if input("Permanently delete " + path + "? Type DELETE: ").strip() != "DELETE":
                print("Delete cancelled.")
                return
            print("Deleted:", workspace_files.delete_file(path))
        else:
            print("Unknown file action. Type FILE HELP.")
    except (OSError, UnicodeError, ValueError) as error:
        print("File operation failed:", error)


def history_command(argument=""):
    if argument.strip().upper() == "CLEAR":
        if input("Clear this session's command history? Type CLEAR: ").strip() == "CLEAR":
            COMMAND_HISTORY.clear()
            print("Session history cleared.")
        else:
            print("History was kept.")
        return
    if argument.strip():
        print("Usage: HISTORY [CLEAR]")
        return
    if not COMMAND_HISTORY:
        print("This session has no commands yet.")
        return
    for number, command in enumerate(COMMAND_HISTORY[-40:], 1):
        print("{:02d} | {}".format(number, command))


def sanitize_history_entry(command):
    upper = command.upper()
    if upper.startswith("NOTE "):
        return "NOTE [text redacted]"
    if upper.startswith("FILE WRITE "):
        return "FILE WRITE [path redacted]"
    if upper.startswith(("START ", "UPDATE SOURCE ")):
        return command.split(maxsplit=1)[0] + " [address redacted]"
    return command[:180]


def alias_command(argument=""):
    aliases = SETTINGS.setdefault("aliases", {})
    value = argument.strip()
    if not value or value.upper() == "LIST":
        print("Saved command shortcuts:")
        if not aliases:
            print("  (none)")
        for name, target in sorted(aliases.items()):
            print("  {} = {}".format(name, target))
        print("Create one with ALIAS name=command; remove it with ALIAS DELETE name.")
        return
    parts = value.split(maxsplit=1)
    if parts[0].upper() == "DELETE" and len(parts) == 2:
        name = parts[1].strip().lower()
        if name not in aliases:
            print("No shortcut named", name)
            return
        del aliases[name]
    else:
        if "=" not in value:
            print("Usage: ALIAS name=command | ALIAS DELETE name | ALIAS LIST")
            return
        name, target = (part.strip() for part in value.split("=", 1))
        name = name.lower()
        target = " ".join(target.split())
        if (not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", name) or not target or len(target) > 160
                or any(ord(char) < 32 or ord(char) == 127 for char in target)):
            print("Use a short name (letters, numbers, _ or -) and a command under 160 characters.")
            return
        if name.upper() in RESERVED_ALIAS_NAMES:
            print("That shortcut name is already used by a system command or app.")
            return
        target_command = target.split(maxsplit=1)[0].lower()
        if target_command == name or target_command in aliases:
            print("Shortcuts cannot point to another shortcut.")
            return
        aliases[name] = target
    try:
        save_settings()
        print("Shortcut settings saved.")
    except OSError as error:
        print("Could not save shortcut settings:", error)


def save_source_file(filename, source):
    """Validate and atomically save one top-level Python file beside the desktop OS."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.py", filename) or filename in (".py", "..py"):
        raise ValueError("Choose a simple .py file name from the CalculanatorOS folder.")
    root = os.path.realpath(BASE_DIR)
    target = os.path.abspath(os.path.join(root, filename))
    if os.path.islink(target) or os.path.normcase(os.path.dirname(target)) != os.path.normcase(root):
        raise ValueError("The editor can only write regular .py files in the CalculanatorOS folder.")
    if not os.path.isfile(target):
        raise FileNotFoundError("The selected Python source file no longer exists.")
    compile(source, target, "exec")
    backup_dir = os.path.join(FILES_DIR, "Backups")
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_path = os.path.join(backup_dir, filename + "." + timestamp + ".bak")
    shutil.copy2(target, backup_path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=root, prefix=".calculanator-edit-",
                                         suffix=".tmp", delete=False) as file:
            temp_path = file.name
            file.write(source)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, target)
        temp_path = None
        return backup_path
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def edit_os_app():
    print("CalculanatorOS Python Editor")
    print("Edits apply after restarting CalculanatorOS. The editor makes a backup before saving.")
    try:
        files = sorted(
            name for name in os.listdir(BASE_DIR)
            if name.lower().endswith(".py")
            and os.path.isfile(os.path.join(BASE_DIR, name))
            and not os.path.islink(os.path.join(BASE_DIR, name))
        )
    except OSError as error:
        print("Could not list Python source files:", error)
        return
    if not files:
        print("No editable Python files were found beside CalculanatorOS.")
        return
    print("Python files:", " | ".join(str(index) + ": " + name for index, name in enumerate(files, 1)))
    selection = input("File number or name [CalculanatorOS.py]: ").strip() or "CalculanatorOS.py"
    if selection.isdigit() and 1 <= int(selection) <= len(files):
        filename = files[int(selection) - 1]
    elif selection in files:
        filename = selection
    else:
        print("Choose one of the listed Python files.")
        return
    path = os.path.join(BASE_DIR, filename)
    try:
        with open(path, "r", encoding="utf-8") as file:
            lines = file.read().splitlines()
    except (OSError, UnicodeError) as error:
        print("Could not open source file:", error)
        return
    dirty = False
    print("Type EDITOR HELP for editor commands.")
    while True:
        try:
            raw = input("EDITOS> ")
        except (EOFError, KeyboardInterrupt):
            print("Editor closed.")
            return
        parts = raw.strip().split(maxsplit=1)
        action = parts[0].upper() if parts else ""
        argument = parts[1] if len(parts) > 1 else ""
        if action == "EDITOR" and argument.upper() == "HELP":
            print("SHOW [line] | EDIT <line> | INSERT <line> | DELETE <line> | SAVE | QUIT")
            print("SHOW displays up to 20 lines. INSERT adds a new line before the given line number.")
        elif action in ("SHOW", "LIST"):
            try:
                start = int(argument) if argument else 1
                if start < 1:
                    raise ValueError
            except ValueError:
                print("Usage: SHOW [line_number]")
                continue
            if not lines:
                print("(empty file)")
            for index in range(start - 1, min(start + 19, len(lines))):
                print(f"{index + 1:04d} | {lines[index]}")
            if start + 19 < len(lines):
                print("More lines remain. Use SHOW", start + 20)
        elif action in ("EDIT", "INSERT", "DELETE"):
            try:
                number = int(argument)
                if action == "INSERT":
                    if number < 1 or number > len(lines) + 1:
                        raise ValueError
                elif number < 1 or number > len(lines):
                    raise ValueError
            except ValueError:
                maximum = len(lines) + 1 if action == "INSERT" else len(lines)
                print(action, "line number must be from 1 to", maximum)
                continue
            if action == "DELETE":
                removed = lines.pop(number - 1)
                print("Deleted line", str(number) + ":", removed)
            else:
                new_line = input("New line text: ")
                if action == "EDIT":
                    lines[number - 1] = new_line
                else:
                    lines.insert(number - 1, new_line)
                print(action.title(), "line", number, "in the editor buffer.")
            dirty = True
        elif action == "SAVE":
            if input("Type WRITE to validate, back up, and save " + filename + ": ").strip() != "WRITE":
                print("Save cancelled.")
                continue
            source = "\n".join(lines) + ("\n" if lines else "")
            try:
                backup = save_source_file(filename, source)
                dirty = False
                print("Saved successfully. Backup:", backup)
                print("Restart CalculanatorOS to run the updated code.")
            except (OSError, ValueError, SyntaxError) as error:
                print("Save failed. The original source was kept.")
                if isinstance(error, SyntaxError):
                    print("Python syntax error on line", error.lineno, ":", error.msg)
                else:
                    print(type(error).__name__ + ":", error)
        elif action == "QUIT":
            if dirty and input("Unsaved edits will be lost. Type DISCARD to quit: ").strip() != "DISCARD":
                print("Still in the editor.")
                continue
            return
        elif not action:
            continue
        else:
            print("Unknown editor command. Type EDITOR HELP.")


def notes_app():
    print("Notes app — type /back to return to the shell.")
    while True:
        text = input("Note> ").strip()
        if text.lower() == "/back":
            return
        if text:
            append_note(text)
            print("Saved to", NOTES_FILE)


def settings_app():
    print("Settings app")
    print("Theme:", SETTINGS["theme"], "| Startup:", SETTINGS["startup"])
    print("Wallpaper:", SETTINGS.get("wallpaper") or "CalculanatorOS default")
    print("Use SETTINGS THEME <name>, SETTINGS STARTUP <shell|menu|desktop>, or WALLPAPER <path|DEFAULT>.")
    print("For visual controls, use DESKTOP and open Settings.")


UNIT_GROUPS = {
    "length": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0,
               "in": 0.0254, "ft": 0.3048, "mi": 1609.344},
    "mass": {"mg": 0.000001, "g": 0.001, "kg": 1.0,
             "oz": 0.028349523125, "lb": 0.45359237},
    "storage": {"b": 1, "kib": 1024, "mib": 1024**2, "gib": 1024**3},
}
TEMPERATURE_UNITS = {"c", "f", "k"}
PASSWORD_CHARSETS = (
    "abcdefghijklmnopqrstuvwxyz",
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "0123456789",
    "!@#$%^&*()-_=+[]{}?",
)


def convert_units(value, source_unit, target_unit):
    """Convert supported length, mass, storage, and temperature units."""
    amount = float(value)
    source = source_unit.strip().lower()
    target = target_unit.strip().lower()
    if source in TEMPERATURE_UNITS and target in TEMPERATURE_UNITS:
        celsius = amount if source == "c" else (amount - 32) * 5 / 9 if source == "f" else amount - 273.15
        if celsius < -273.15:
            raise ValueError("Temperature is below absolute zero.")
        if target == "c":
            return celsius
        if target == "f":
            return celsius * 9 / 5 + 32
        return celsius + 273.15
    for units in UNIT_GROUPS.values():
        if source in units and target in units:
            return amount * units[source] / units[target]
    raise ValueError("Choose units from the same supported category.")


def unit_converter_app():
    print("Unit Converter — length, mass, storage, or temperature.")
    print("Units: mm cm m km in ft mi | mg g kg oz lb | B KiB MiB GiB | C F K")
    while True:
        try:
            amount = float(input("Value> ").strip())
            source = input("From unit> ").strip()
            target = input("To unit> ").strip()
            result = convert_units(amount, source, target)
            print("=", format(result, ".10g"), target)
        except ValueError as error:
            print("Conversion error:", error)
        if input("Convert another value? [y/N] ").strip().lower() != "y":
            return


def generate_password(length=20):
    """Generate a password with a cryptographically secure random source."""
    if not isinstance(length, int) or not 12 <= length <= 64:
        raise ValueError("Password length must be between 12 and 64 characters.")
    chars = [secrets.choice(charset) for charset in PASSWORD_CHARSETS]
    alphabet = "".join(PASSWORD_CHARSETS)
    chars.extend(secrets.choice(alphabet) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def password_generator_app():
    raw_length = input("Password length [20, range 12–64]: ").strip()
    try:
        length = int(raw_length) if raw_length else 20
        password = generate_password(length)
    except ValueError as error:
        print("Password generator error:", error)
        return
    print("Generated password (not saved):")
    print(password)
    print("Copy it to a password manager, then clear the terminal if needed.")


def host_system_snapshot():
    if host_services is not None:
        return host_services.system_snapshot(BASE_DIR)
    try:
        disk = shutil.disk_usage(BASE_DIR)
        disk_text = "{:.1f} GiB free of {:.1f} GiB".format(disk.free / (1024 ** 3), disk.total / (1024 ** 3))
    except OSError:
        disk_text = "unavailable"
    return {
        "host": platform.node() or "unknown", "os": platform.platform(),
        "architecture": platform.machine() or "unknown", "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 0, "memory": "full package component not installed",
        "disk": disk_text, "uptime": "full package component not installed",
        "battery": "full package component not installed",
    }


def host_process_snapshot(limit=15):
    if host_services is not None:
        return host_services.process_snapshot(limit)
    return "The process monitor component is missing. Install the complete CalculanatorOS package."


def host_network_snapshot():
    if host_services is not None:
        return host_services.network_snapshot()
    command = ["ipconfig"] if os.name == "nt" else ([shutil.which("ip"), "-brief", "address"] if shutil.which("ip") else None)
    if not command:
        return "Network tools need the full CalculanatorOS package."
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=8)
        return (result.stdout or result.stderr or "No interface information returned.").strip()
    except (OSError, subprocess.TimeoutExpired) as error:
        return "Network details unavailable: " + type(error).__name__


def host_wifi_snapshot():
    if host_services is not None:
        return host_services.wifi_snapshot()
    return "Wi-Fi center needs the full CalculanatorOS package. Existing WIFI commands remain available."


def host_wifi_scan():
    if host_services is not None:
        return host_services.wifi_scan()
    return "Wi-Fi scan center needs the full CalculanatorOS package. Use WIFI SCAN in this shell."


def host_bluetooth_snapshot():
    if host_services is not None:
        return host_services.bluetooth_snapshot()
    return "Bluetooth center needs the full CalculanatorOS package. Use BT STATUS in this shell."


def host_bluetooth_scan():
    if host_services is not None:
        return host_services.bluetooth_scan()
    return "Bluetooth scan center needs the full CalculanatorOS package. Use BT SCAN in this shell."


def system_dashboard_app():
    print("=== SYSTEM DASHBOARD (READ ONLY) ===")
    snapshot = host_system_snapshot()
    print("Host:", snapshot["host"])
    print("Operating system:", snapshot["os"])
    print("Python:", snapshot["python"])
    print("Architecture:", snapshot["architecture"])
    print("Logical CPU cores:", snapshot["cpu_count"])
    print("CalculanatorOS session:", round(time.monotonic() - BOOT_TIME, 1), "seconds")
    print("Signed-in user:", SETTINGS.get("username") or "unknown")
    print("Theme / startup:", SETTINGS["theme"], "/", SETTINGS["startup"])
    print("Memory:", snapshot["memory"])
    print("Disk:", snapshot["disk"])
    print("Host uptime:", snapshot["uptime"])
    print("Battery:", snapshot["battery"])
    print("Hardware mode: PC simulation")


def process_monitor_app():
    print("=== PROCESS MONITOR (READ ONLY) ===")
    print("Top host processes; no process is stopped or changed.")
    print(host_process_snapshot(20))


def network_tools_app():
    while True:
        print("\n=== NETWORK CONTROL CENTER ===")
        print("1 Host network interfaces | 2 Wi-Fi adapter status | 3 Scan nearby Wi-Fi")
        print("4 Bluetooth status | 5 Bluetooth LE scan | 0 Back")
        choice = input("Network> ").strip()
        if choice in ("0", "BACK", "EXIT"):
            return
        if choice == "1":
            print(host_network_snapshot())
        elif choice == "2":
            print(host_wifi_snapshot())
        elif choice == "3":
            print(host_wifi_scan())
        elif choice == "4":
            print(host_bluetooth_snapshot())
        elif choice == "5":
            print(host_bluetooth_scan())
        else:
            print("Choose 0 through 5.")


def calendar_app(argument=""):
    current = datetime.date.today()
    year, month = current.year, current.month
    if argument.strip():
        try:
            year_text, month_text = argument.strip().split("-", 1)
            year, month = int(year_text), int(month_text)
            if not 1 <= month <= 12 or not 1 <= year <= 9999:
                raise ValueError
        except ValueError:
            print("Usage: CALENDAR [YYYY-MM]")
            return
    print("Use N for next month, P for previous, or Q to return.")
    while True:
        print("\n" + calendar_module.month(year, month))
        choice = input("Calendar> ").strip().lower()
        if choice in ("q", "quit", "back", ""):
            return
        if choice == "n":
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        elif choice == "p":
            year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        else:
            print("Use N, P, or Q.")


def matrix_mode_app():
    print("Matrix mode — press Ctrl+C to stop.")
    try:
        for _ in range(24):
            print("".join(random.choice("01ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(72)))
            time.sleep(0.06)
    except KeyboardInterrupt:
        print("\nMatrix mode stopped.")


BOOT_TIME = time.monotonic()


APP_REGISTRY = {}


def register_app(name, description, callback):
    """Register a shell app; add a new entry here to extend the app menu."""
    key = name.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", key) or not callable(callback):
        raise ValueError("App names must be simple identifiers and callbacks must be callable.")
    APP_REGISTRY[key] = (description, callback)


def apps_menu():
    while True:
        print("\n=== CALCULANATOROS APPS ===")
        for number, (name, (description, _)) in enumerate(APP_REGISTRY.items(), 1):
            print(str(number) + ".", name.title(), "—", description)
        print("0. Back")
        choice = input("Apps> ").strip()
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(APP_REGISTRY):
            name = list(APP_REGISTRY)[int(choice) - 1]
            APP_REGISTRY[name][1]()
        elif choice.lower() in APP_REGISTRY:
            APP_REGISTRY[choice.lower()][1]()
        else:
            print("Choose an app number, app name, or 0.")


def launch_app(name):
    app = APP_REGISTRY.get(name.strip().lower())
    if app is None:
        print("Unknown app. Type APPS to see installed apps.")
        return
    app[1]()


def download_file():
    url = input("HTTPS URL: ").strip()
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        print("Invalid URL.")
        return
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        print("Downloads require a valid HTTPS URL without embedded credentials.")
        return
    suggested = os.path.basename(urllib.parse.unquote(parsed.path)) or "downloaded_file"
    filename = input("Save as [" + suggested + "]: ").strip() or suggested
    filename = os.path.basename(filename.replace("\\", "/").strip())
    if filename in ("", ".", "..") or any(ord(char) < 32 for char in filename):
        print("Invalid file name.")
        return
    destination = os.path.join(DOWNLOAD_DIR, filename)
    print("Download destination:", destination)
    if os.path.exists(destination) and input("File exists. Type OVERWRITE to replace it: ").strip() != "OVERWRITE":
        print("Download cancelled.")
        return
    if input("Type DOWNLOAD to confirm: ").strip() != "DOWNLOAD":
        print("Download cancelled.")
        return
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    temp_path = None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "CalculanatorOS/" + VERSION})
        with urllib.request.urlopen(request, timeout=15) as response:
            final_url = urllib.parse.urlparse(response.geturl())
            if final_url.scheme.lower() != "https":
                raise ValueError("redirected download did not use HTTPS")
            length = response.headers.get("Content-Length")
            if length and int(length) > 10 * 1024 * 1024:
                print("Download rejected: the file is larger than 10 MB.")
                return
            with tempfile.NamedTemporaryFile("wb", dir=DOWNLOAD_DIR,
                                             prefix=".download-", suffix=".part", delete=False) as out:
                temp_path = out.name
                total = 0
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 10 * 1024 * 1024:
                        raise ValueError("file is larger than 10 MB")
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
        os.replace(temp_path, destination)
        temp_path = None
        print("Download complete:", destination)
        print("The file was saved but was not opened or executed.")
        try:
            append_note("Downloaded URL: " + url)
            print("The URL was added to", NOTES_FILE)
        except OSError:
            print("The file downloaded, but the URL could not be added to notes.")
    except (OSError, ValueError, urllib.error.URLError) as error:
        reason = getattr(error, "code", None) or type(error).__name__
        print("Download failed:", reason)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def download_manager_app():
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    while True:
        print("\n=== DOWNLOAD MANAGER ===")
        try:
            entries = sorted(os.scandir(DOWNLOAD_DIR), key=lambda item: item.name.casefold())
        except OSError as error:
            print("Could not list downloads:", error)
            return
        if not entries:
            print("No downloads yet.")
        for entry in entries:
            try:
                if entry.is_symlink():
                    description = "link (not opened)"
                elif entry.is_file(follow_symlinks=False):
                    description = "{} bytes".format(entry.stat(follow_symlinks=False).st_size)
                else:
                    description = "folder"
            except OSError:
                description = "unavailable"
            print("- {} — {}".format(entry.name, description))
        print("1 Download HTTPS file | 2 Open Downloads folder | 3 Delete a file | 0 Back")
        choice = input("Downloads> ").strip()
        if choice in ("0", "BACK", "EXIT"):
            return
        if choice == "1":
            download_file()
        elif choice == "2":
            try:
                if os.name == "nt":
                    os.startfile(DOWNLOAD_DIR)
                else:
                    manager = shutil.which("xdg-open") or shutil.which("pcmanfm")
                    if not manager:
                        print("No graphical file manager is installed. Folder:", DOWNLOAD_DIR)
                    else:
                        subprocess.Popen([manager, DOWNLOAD_DIR], start_new_session=True)
            except OSError as error:
                print("Could not open Downloads:", error)
        elif choice == "3":
            name = input("Exact filename to delete: ").strip()
            safe_name = os.path.basename(name.replace("\\", "/"))
            path = os.path.join(DOWNLOAD_DIR, safe_name)
            if (not safe_name or safe_name != name.replace("\\", "/")
                    or os.path.islink(path) or not os.path.isfile(path)):
                print("Choose an existing regular file from the Downloads list.")
            elif input("Permanently delete " + safe_name + "? Type DELETE: ").strip() == "DELETE":
                try:
                    os.remove(path)
                    print("Deleted:", safe_name)
                except OSError as error:
                    print("Could not delete that download:", error)
            else:
                print("Delete cancelled.")
        else:
            print("Choose 0, 1, 2, or 3.")


MAX_UPDATE_MANIFEST_BYTES = 64 * 1024
MAX_UPDATE_SCRIPT_BYTES = 2 * 1024 * 1024
MAX_UPDATE_COMPONENT_BYTES = 2 * 1024 * 1024
UPDATE_COMPONENT_NAMES = frozenset((
    "CalculanatorOS.py", "CalculanatorOS_Desktop.py", "host_services.py", "workspace_files.py",
))
UPDATE_MANIFEST_NAME = "calculanatoros-update.json"


def normalize_update_source(value):
    """Validate an HTTPS release manifest URL or convert a GitHub repo URL to one."""
    value = value.strip() if isinstance(value, str) else ""
    if not value:
        return ""
    try:
        parsed = urllib.parse.urlsplit(value)
    except ValueError as error:
        raise ValueError("Enter a valid HTTPS URL.") from error
    if (parsed.scheme.lower() != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("Update sources must be HTTPS URLs without credentials, query, or fragment.")
    path = parsed.path.rstrip("/")
    if parsed.hostname.lower() == "github.com":
        pieces = [part for part in path.split("/") if part]
        if len(pieces) == 2:
            owner, repository = pieces
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", repository):
                raise ValueError("GitHub owner and repository names contain unsupported characters.")
            if repository.endswith(".git"):
                repository = repository[:-4]
            return "https://github.com/{}/{}/releases/latest/download/{}".format(
                owner, repository, UPDATE_MANIFEST_NAME
            )
        if len(pieces) == 4 and pieces[2:4] == ["releases", "latest"]:
            return "https://github.com/{}/{}/releases/latest/download/{}".format(
                pieces[0], pieces[1], UPDATE_MANIFEST_NAME
            )
    return value


def _read_https_url(url, limit, description):
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError as error:
        raise ValueError(description + " URL is invalid.") from error
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError(description + " must use HTTPS and must not contain embedded credentials.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "CalculanatorOS-Updater/" + VERSION, "Accept": "application/json, text/plain, */*"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        final_url = urllib.parse.urlsplit(response.geturl())
        if final_url.scheme.lower() != "https" or not final_url.hostname:
            raise ValueError(description + " redirected to a non-HTTPS address.")
        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > limit:
                    raise ValueError(description + " is larger than the allowed size limit.")
            except ValueError as error:
                if "larger than" in str(error):
                    raise
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError(description + " is larger than the allowed size limit.")
    return payload


def fetch_update_manifest(source=None):
    source = source or SETTINGS.get("update_source", "")
    if not source:
        raise ValueError("Updates are not configured. Use UPDATE SOURCE <GitHub repository URL> first.")
    payload = _read_https_url(source, MAX_UPDATE_MANIFEST_BYTES, "Update manifest")
    try:
        release = json.loads(payload.decode("utf-8"))
    except (UnicodeError, ValueError) as error:
        raise ValueError("The update manifest is not valid UTF-8 JSON.") from error
    if not isinstance(release, dict):
        raise ValueError("The update manifest must contain a JSON object.")
    if release.get("platform", "desktop") != "desktop":
        raise ValueError("This release is not for the desktop edition.")
    version = release.get("version")
    build = release.get("build")
    url = release.get("url")
    checksum = release.get("sha256")
    if not isinstance(version, str) or not isinstance(build, str):
        raise ValueError("The update manifest must include text fields 'version' and 'build'.")
    _version_key(version)
    if not build or len(build) > 40 or not re.fullmatch(r"[A-Za-z0-9._-]+", build):
        raise ValueError("The update manifest has an invalid build identifier.")
    if not isinstance(url, str):
        raise ValueError("The update manifest must include the script URL in 'url'.")
    try:
        parsed_url = urllib.parse.urlsplit(url)
    except ValueError as error:
        raise ValueError("The update script URL is invalid.") from error
    if parsed_url.scheme.lower() != "https" or not parsed_url.hostname or parsed_url.username or parsed_url.password:
        raise ValueError("The update script URL must use HTTPS and contain no embedded credentials.")
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
        raise ValueError("The update manifest must include a 64-digit SHA-256 checksum.")
    size = release.get("size")
    if size is not None and (not isinstance(size, int) or isinstance(size, bool)
                             or size < 1 or size > MAX_UPDATE_SCRIPT_BYTES):
        raise ValueError("The update manifest has an invalid script size.")
    result = {
        "version": version,
        "build": build,
        "url": url,
        "sha256": checksum.lower(),
        "size": size,
    }
    raw_files = release.get("files")
    if raw_files is not None:
        if not isinstance(raw_files, list) or len(raw_files) != len(UPDATE_COMPONENT_NAMES):
            raise ValueError("The update manifest must list every desktop package component exactly once.")
        files = []
        seen = set()
        total_size = 0
        for item in raw_files:
            if not isinstance(item, dict):
                raise ValueError("Every update component must be a JSON object.")
            name = item.get("name")
            file_url = item.get("url")
            file_hash = item.get("sha256")
            file_size = item.get("size")
            if not isinstance(name, str) or name not in UPDATE_COMPONENT_NAMES or name in seen:
                raise ValueError("The update manifest contains an unknown or duplicate component name.")
            try:
                component_url = urllib.parse.urlsplit(file_url) if isinstance(file_url, str) else None
            except ValueError as error:
                raise ValueError("An update component URL is invalid.") from error
            if (component_url is None or component_url.scheme.lower() != "https"
                    or not component_url.hostname or component_url.username or component_url.password):
                raise ValueError("Every update component URL must use HTTPS without embedded credentials.")
            if not isinstance(file_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", file_hash):
                raise ValueError("Every update component must include a 64-digit SHA-256 checksum.")
            if (not isinstance(file_size, int) or isinstance(file_size, bool)
                    or file_size < 1 or file_size > MAX_UPDATE_COMPONENT_BYTES):
                raise ValueError("An update component has an invalid size.")
            files.append({"name": name, "url": file_url, "sha256": file_hash.lower(), "size": file_size})
            seen.add(name)
            total_size += file_size
        if seen != UPDATE_COMPONENT_NAMES or total_size > MAX_UPDATE_COMPONENT_BYTES * len(UPDATE_COMPONENT_NAMES):
            raise ValueError("The update manifest is missing a required desktop component.")
        main_file = next(item for item in files if item["name"] == "CalculanatorOS.py")
        if (main_file["sha256"] != result["sha256"]
                or (result["size"] is not None and main_file["size"] != result["size"])):
            raise ValueError("The primary script metadata does not match the package file list.")
        result["files"] = files
    return result


def _version_key(value):
    match = re.fullmatch(r"(\d+(?:\.\d+){1,3})(?:[- ]?([A-Za-z][A-Za-z0-9.-]*))?", value.strip())
    if not match:
        raise ValueError("Version must look like 1.2.3 or 1.2.3 BETA.")
    numbers = tuple(int(part) for part in match.group(1).split("."))
    numbers += (0,) * (4 - len(numbers))
    suffix = match.group(2)
    return numbers, (1, "") if not suffix else (0, suffix.casefold())


def _build_key(value):
    parts = re.findall(r"\d+", value)
    return tuple(int(part) for part in parts)


def update_is_newer(release):
    candidate = _version_key(release["version"])
    current = _version_key(VERSION)
    if candidate != current:
        return candidate > current
    candidate_build = _build_key(release["build"])
    current_build = _build_key(BUILD)
    return bool(candidate_build and current_build and candidate_build > current_build)


def source_version_and_build(source):
    """Read only literal VERSION and BUILD values from a candidate Python file."""
    tree = ast.parse(source, filename="CalculanatorOS.py", mode="exec")
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        for name in names:
            if name in ("VERSION", "BUILD"):
                try:
                    values[name] = ast.literal_eval(node.value)
                except (ValueError, TypeError):
                    raise ValueError("The candidate script must define literal VERSION and BUILD values.")
    if not isinstance(values.get("VERSION"), str) or not isinstance(values.get("BUILD"), str):
        raise ValueError("The candidate script is missing its VERSION or BUILD value.")
    return values["VERSION"], values["BUILD"]


def download_verified_update(release):
    payload = _read_https_url(release["url"], MAX_UPDATE_SCRIPT_BYTES, "Update script")
    if release["size"] is not None and len(payload) != release["size"]:
        raise ValueError("The downloaded script size does not match the release manifest.")
    if not hmac.compare_digest(hashlib.sha256(payload).hexdigest(), release["sha256"]):
        raise ValueError("The downloaded script failed its SHA-256 check; it was not installed.")
    try:
        source = payload.decode("utf-8-sig")
        compile(source, "CalculanatorOS.py", "exec")
    except (UnicodeError, SyntaxError) as error:
        raise ValueError("The downloaded file is not valid Python source.") from error
    candidate_version, candidate_build = source_version_and_build(source)
    if candidate_version != release["version"] or candidate_build != release["build"]:
        raise ValueError("The script's VERSION or BUILD does not match the release manifest.")
    return payload


def download_verified_update_files(release):
    """Download and verify every named PC component before writing any file."""
    files = release.get("files")
    if not files:
        return {"CalculanatorOS.py": download_verified_update(release)}
    payloads = {}
    for spec in files:
        name = spec["name"]
        payload = _read_https_url(spec["url"], MAX_UPDATE_COMPONENT_BYTES, name)
        if len(payload) != spec["size"]:
            raise ValueError(name + " size does not match the release manifest.")
        digest = hashlib.sha256(payload).hexdigest()
        if not hmac.compare_digest(digest, spec["sha256"]):
            raise ValueError(name + " failed its SHA-256 check; no update files were installed.")
        try:
            source = payload.decode("utf-8-sig")
            compile(source, name, "exec")
        except (UnicodeError, SyntaxError) as error:
            raise ValueError(name + " is not valid Python source.") from error
        if name == "CalculanatorOS.py":
            version, build = source_version_and_build(source)
            if version != release["version"] or build != release["build"]:
                raise ValueError("The script VERSION or BUILD does not match the release manifest.")
        payloads[name] = payload
    if set(payloads) != UPDATE_COMPONENT_NAMES:
        raise ValueError("The verified update is missing a required PC component.")
    return payloads


def install_verified_update(release, payload, target_path=None):
    target = os.path.abspath(target_path or __file__)
    root = os.path.realpath(os.path.dirname(target))
    if (os.path.islink(target) or not os.path.isfile(target)
            or os.path.normcase(os.path.realpath(os.path.dirname(target))) != os.path.normcase(root)):
        raise ValueError("The current OS script must be a regular file before it can be updated.")
    backup_dir = os.path.join(FILES_DIR, "Backups")
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_path = os.path.join(backup_dir, os.path.basename(target) + "." + timestamp + ".bak")
    shutil.copy2(target, backup_path)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=root, prefix=".calculanator-update-",
                                         suffix=".tmp", delete=False) as file:
            temp_path = file.name
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, target)
        temp_path = None
        return backup_path
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def update_components_need_repair(release):
    """Return package files that are absent or different from the verified release."""
    missing = []
    for spec in release.get("files", ()):
        target = os.path.join(BASE_DIR, spec["name"])
        if os.path.islink(target) or not os.path.isfile(target):
            missing.append(spec["name"])
            continue
        digest = hashlib.sha256()
        try:
            with open(target, "rb") as file:
                for chunk in iter(lambda: file.read(65536), b""):
                    digest.update(chunk)
        except OSError:
            missing.append(spec["name"])
            continue
        if not hmac.compare_digest(digest.hexdigest(), spec["sha256"]):
            missing.append(spec["name"])
    return missing


def install_verified_update_files(payloads):
    """Stage all known components, back them up, then replace them as a set."""
    if set(payloads) - UPDATE_COMPONENT_NAMES or "CalculanatorOS.py" not in payloads:
        raise ValueError("The update contains unsupported file names.")
    root = os.path.realpath(BASE_DIR)
    backup_dir = os.path.join(FILES_DIR, "Backups")
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    staged = {}
    backups = {}
    replaced = []
    try:
        for name, payload in payloads.items():
            target = os.path.abspath(os.path.join(root, name))
            if (os.path.dirname(target) != root or os.path.islink(target)
                    or (os.path.exists(target) and not os.path.isfile(target))):
                raise ValueError("Unsafe update target: " + name)
            if os.path.isfile(target):
                backup = os.path.join(backup_dir, name + "." + timestamp + ".bak")
                shutil.copy2(target, backup)
                backups[name] = backup
            temp_path = None
            with tempfile.NamedTemporaryFile("wb", dir=root, prefix=".calculanator-update-",
                                             suffix=".tmp", delete=False) as file:
                temp_path = file.name
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            staged[name] = temp_path
        for name, temp_path in staged.items():
            target = os.path.join(root, name)
            os.replace(temp_path, target)
            staged[name] = None
            replaced.append(name)
    except Exception:
        for name in reversed(replaced):
            target = os.path.join(root, name)
            backup = backups.get(name)
            try:
                if backup:
                    shutil.copy2(backup, target)
                elif os.path.exists(target):
                    os.remove(target)
            except OSError:
                pass
        raise
    finally:
        for temp_path in staged.values():
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)
    return backups


def update_command(argument=""):
    parts = argument.strip().split(maxsplit=1)
    action = parts[0].upper() if parts else "INSTALL"
    if action == "SOURCE":
        if len(parts) != 2:
            print("Usage: UPDATE SOURCE <GitHub repository URL or HTTPS manifest URL>")
            print("Current source:", SETTINGS.get("update_source") or "(not configured)")
            return
        try:
            source = normalize_update_source(parts[1])
            previous = SETTINGS.get("update_source", "")
            SETTINGS["update_source"] = source
            save_settings()
            print("Update source saved:", source)
            print("This preference can sync through a shared settings folder such as OneDrive.")
        except (OSError, ValueError) as error:
            SETTINGS["update_source"] = locals().get("previous", SETTINGS.get("update_source", ""))
            print("Could not save update source:", error)
        return
    if action not in ("INSTALL", "CHECK"):
        print("Usage: UPDATE [CHECK|INSTALL] or UPDATE SOURCE <URL>")
        return
    try:
        release = fetch_update_manifest()
        repair_files = update_components_need_repair(release)
        newer = update_is_newer(release)
        if not newer and not repair_files:
            print("CalculanatorOS is up to date ({} / {}).".format(VERSION, BUILD))
            return
        if newer:
            print("Update available: {} / {} (current: {} / {}).".format(
                release["version"], release["build"], VERSION, BUILD
            ))
        else:
            print("This installation is missing or has modified package components:", ", ".join(repair_files))
        if action == "CHECK":
            print("Run UPDATE or UPDATE INSTALL to download and verify the complete PC package.")
            return
        if input("Type INSTALL to download, verify, and install this update: ").strip() != "INSTALL":
            print("Update cancelled.")
            return
        payloads = download_verified_update_files(release)
        backups = install_verified_update_files(payloads)
        if backups:
            print("Updated file backups:")
            for name, backup in backups.items():
                print("-", name, "->", backup)
        else:
            print("No prior package files needed backup.")
        print("Restart CalculanatorOS to run version", release["version"] + ".")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            print("Update source returned 404. Make sure the GitHub repository is public and its latest release includes the update manifest.")
        else:
            print("Update failed: HTTP", error.code)
    except (OSError, ValueError, SyntaxError, urllib.error.URLError, json.JSONDecodeError) as error:
        reason = getattr(error, "code", None) or str(error) or type(error).__name__
        print("Update failed:", reason)


def start_url(value):
    value = value.strip()
    if not value:
        value = input("Website or URL: ").strip()
    if not value:
        print("No website was entered.")
        return
    if "://" not in value:
        value = "https://" + value
    try:
        parsed = urllib.parse.urlparse(value)
    except ValueError:
        print("Invalid website URL.")
        return
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        print("Only valid HTTP or HTTPS website URLs can be opened.")
        return
    if parsed.username is not None or parsed.password is not None:
        print("For safety, URLs containing a username or password cannot be opened.")
        return
    if os.name != "nt":
        gui_browser = next((shutil.which(name) for name in
                            ("firefox-esr", "firefox", "chromium", "chromium-browser", "brave-browser")
                            if shutil.which(name)), None)
        if os.environ.get("DISPLAY") and gui_browser:
            try:
                subprocess.Popen([gui_browser, value], start_new_session=True)
                print("Opened in the graphical browser:", value)
            except OSError as error:
                print("Could not open the graphical browser:", error)
            return
        text_browser = shutil.which("lynx")
        if text_browser:
            print("Opening in the text browser. Press q to return.")
            try:
                result = subprocess.run([text_browser, value], check=False)
                if result.returncode:
                    print("Text browser exited with code", result.returncode)
            except (OSError, subprocess.TimeoutExpired) as error:
                print("Text browser could not open the website:", error)
            return
    try:
        if webbrowser.open(value):
            print("Opened in the default browser:", value)
        else:
            print("Could not open a browser. URL:", value)
    except Exception as error:
        print("Could not open the website:", type(error).__name__)


def run_power_action(action):
    """Request a real host shutdown or restart; never execute a free-form command."""
    action = action.strip().upper()
    if action not in ("SHUTDOWN", "REBOOT"):
        print("Use SHUTDOWN or REBOOT.")
        return False
    if os.name == "nt":
        command = [shutil.which("shutdown.exe") or "shutdown.exe",
                   "/s" if action == "SHUTDOWN" else "/r", "/t", "0"]
    else:
        systemctl = shutil.which("systemctl")
        command = [systemctl, "poweroff" if action == "SHUTDOWN" else "reboot"] if systemctl else [
            shutil.which("shutdown") or "shutdown", "-h" if action == "SHUTDOWN" else "-r", "now"
        ]
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            sudo = shutil.which("sudo")
            if not sudo:
                print("This action needs system permission. Use the CALC SUDO command on Debian.")
                return False
            command.insert(0, sudo)
    try:
        result = subprocess.run(command, check=False, timeout=30, capture_output=True, text=True)
        if result.returncode:
            message = (result.stderr or result.stdout or "").strip()
            print(action.title(), "did not start (exit code", str(result.returncode) + ").",
                  message or "Check system permissions.")
            if os.name != "nt":
                print("A Debian sudo password is separate from your CalculanatorOS password.")
            return False
        print(action.title(), "request sent to the operating system.")
        return True
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Could not request", action.lower() + ":", error)
        return False


def shutdown_command(action):
    action = action.strip().upper()
    if action not in ("SHUTDOWN", "REBOOT"):
        print("Use SHUTDOWN or REBOOT.")
        return
    message = "This will power off the computer." if action == "SHUTDOWN" else "This will restart the computer."
    print(message)
    if input("Type " + action + " to confirm: ").strip().upper() != action:
        print("Power action cancelled.")
        return
    run_power_action(action)


def verify_calculanator_password(password, account_file=ACCOUNT_FILE):
    """Re-check the local app password before the restricted CALC SUDO actions."""
    try:
        with open(account_file, "r", encoding="utf-8") as file:
            account = json.load(file)
        if not isinstance(account, dict):
            return False
        username = account.get("username")
        salt = bytes.fromhex(account["salt"])
        stored_hash = account["password_hash"]
        iterations = account.get("iterations", LEGACY_PBKDF2_ITERATIONS)
        if (not isinstance(username, str) or not CURRENT_USER
                or not hmac.compare_digest(username.casefold(), CURRENT_USER.casefold())
                or len(salt) != 16 or not isinstance(stored_hash, str) or len(stored_hash) != 64
                or iterations not in (LEGACY_PBKDF2_ITERATIONS, PBKDF2_ITERATIONS)):
            return False
        candidate = password_hash(password, salt, iterations)
        return hmac.compare_digest(candidate, stored_hash)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def _run_apt_action(action, package=""):
    if os.name == "nt" or not shutil.which("apt-get"):
        print("APT is available only in the Debian PC edition.")
        return
    sudo = shutil.which("sudo")
    command = ["apt-get"]
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        if not sudo:
            print("The Debian system does not have sudo installed.")
            return
        command.insert(0, sudo)
    if action == "UPDATE":
        command += ["update"]
    else:
        command += ["install", "--yes", package]
    print("This changes the current Debian system. A live session loses the package at shutdown.")
    if os.name != "nt" and sudo:
        print("If sudo asks for a password, enter the Debian account password, not the app password.")
    try:
        result = subprocess.run(command, check=False)
        if result.returncode:
            print("APT failed with exit code", result.returncode, "or was cancelled.")
        else:
            print("APT", action.lower(), "completed.")
    except subprocess.TimeoutExpired:
        print("APT stopped after 15 minutes. Check the network and package manager state.")
    except OSError as error:
        print("Could not run APT:", error)


def calc_sudo_command(argument=""):
    """Password-confirm a small allow-list instead of exposing an arbitrary root shell."""
    request = argument.strip()
    if not request or request.upper() == "HELP":
        print("CALC SUDO SHUTDOWN | CALC SUDO REBOOT | CALC SUDO APT UPDATE")
        print("CALC SUDO APT INSTALL <package> — each action requires the app password and an exact confirmation.")
        return
    upper = request.upper()
    if upper in ("SHUTDOWN", "REBOOT"):
        action = upper
        operation = ("POWER", action)
    elif upper == "APT UPDATE":
        action = "APT UPDATE"
        operation = ("APT", "UPDATE")
    else:
        match = re.fullmatch(r"APT\s+INSTALL\s+([A-Za-z0-9][A-Za-z0-9.+_-]{0,79})", request, re.IGNORECASE)
        if not match:
            print("Allowed actions: SHUTDOWN, REBOOT, APT UPDATE, or APT INSTALL <package>.")
            print("No arbitrary shell or root commands are accepted.")
            return
        package = match.group(1)
        action = "APT INSTALL " + package
        operation = ("APT", "INSTALL", package)
    supplied = getpass.getpass("CalculanatorOS password for CALC SUDO: ")
    if not verify_calculanator_password(supplied):
        print("Incorrect app password. No system action was run.")
        return
    confirmation = "CONFIRM " + action.upper()
    if input("Type " + confirmation + " to continue: ").strip().upper() != confirmation:
        print("System action cancelled.")
        return
    if operation[0] == "POWER":
        run_power_action(operation[1])
    else:
        _run_apt_action(operation[1], operation[2] if len(operation) > 2 else "")


def debian_command(name, argument=""):
    """Run a short allow-list of read-only Debian utilities without a shell."""
    command = name.strip().upper()
    target = argument.strip().strip('"').strip("'")
    if os.name == "nt":
        if command == "WHOAMI":
            print(getpass.getuser())
        elif command == "PWD":
            print(os.getcwd())
        elif command == "LS":
            path = target or "."
            try:
                for entry in sorted(os.listdir(path), key=str.casefold):
                    print(entry)
            except OSError as error:
                print("Could not list folder:", error)
        elif command == "UNAME":
            print(platform.platform())
        elif command == "DF":
            try:
                usage = shutil.disk_usage(target or BASE_DIR)
                print("Disk free:", round(usage.free / (1024 ** 3), 2), "GiB of",
                      round(usage.total / (1024 ** 3), 2), "GiB")
            except OSError as error:
                print("Disk information unavailable:", error)
        elif command == "FREE":
            try:
                import ctypes

                class MemoryStatus(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                memory = MemoryStatus()
                memory.dwLength = ctypes.sizeof(memory)
                if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
                    raise OSError("Windows could not report memory status.")
                total = memory.ullTotalPhys / (1024 ** 3)
                available = memory.ullAvailPhys / (1024 ** 3)
                print("Memory:", round(total - available, 2), "GiB used of", round(total, 2),
                      "GiB;", round(available, 2), "GiB available")
            except (AttributeError, OSError, TypeError, ValueError) as error:
                print("Memory information unavailable:", error)
        elif command == "UPTIME":
            try:
                import ctypes
                get_tick_count = ctypes.windll.kernel32.GetTickCount64
                get_tick_count.restype = ctypes.c_ulonglong
                seconds = int(get_tick_count() // 1000)
                days, seconds = divmod(seconds, 86400)
                hours, seconds = divmod(seconds, 3600)
                minutes = seconds // 60
                print("Windows system uptime:", days, "days,", hours, "hours,", minutes, "minutes")
            except (AttributeError, OSError, TypeError, ValueError) as error:
                print("System uptime unavailable:", error)
        elif command in ("IP", "NETINFO"):
            result = subprocess.run(["ipconfig"], check=False, timeout=15)
            if result.returncode:
                print("Network information failed with exit code", result.returncode)
        elif command == "PS":
            result = subprocess.run(["tasklist"], check=False, timeout=20)
            if result.returncode:
                print("Process list failed with exit code", result.returncode)
        else:
            print(command, "is a Debian command. Use it in the Debian PC edition.")
        return

    if command == "LS":
        args = ["ls", "-lah", "--", target or "."]
    elif command == "IP" or command == "NETINFO":
        args = ["ip", "-brief", "address"]
    elif command == "PS":
        args = ["ps", "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu"]
    else:
        mapping = {
            "WHOAMI": ["whoami"], "PWD": ["pwd"], "UNAME": ["uname", "-a"],
            "DF": ["df", "-h"], "FREE": ["free", "-h"], "UPTIME": ["uptime", "-p"],
        }
        args = mapping.get(command)
    if not args:
        print("Unknown Debian command. Use LINUX HELP.")
        return
    if not shutil.which(args[0]):
        print("This Debian utility is not installed:", args[0])
        return
    try:
        result = subprocess.run(args, capture_output=True, text=True, check=False, timeout=20)
        output = result.stdout or result.stderr
        if command in ("IP", "NETINFO") and result.returncode == 0:
            route = subprocess.run(["ip", "route"], capture_output=True, text=True,
                                   check=False, timeout=10)
            output += route.stdout or route.stderr
        if command == "PS" and result.returncode == 0:
            output = "\n".join(output.splitlines()[:21]) + "\n... (showing 20 processes)\n"
        print(output.strip() or ("Command completed." if result.returncode == 0 else "No output."))
        if result.returncode:
            print("Command exited with code", result.returncode)
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Could not run", command + ":", error)


def calculator_mode(expression=""):
    single_use = bool(expression)
    while True:
        if not expression:
            expression = input("Expression (for example 2*(3+4), q = quit): ").strip()
        if expression.lower() in ("q", "quit", "exit"):
            return
        try:
            print("=", calculate(expression))
        except Exception as error:
            print("Expression error:", error)
        if single_use:
            return
        expression = ""


def simulated_thermometer():
    value = round(18 + random.random() * 10, 1)
    print("SIMULATED temperature:", value, "°C (random demo value on PC)")


def simulated_wifi_signal():
    value = random.randint(25, 100)
    print("SIMULATED Wi-Fi signal:", value, "% (random demo value on PC)")


def stopwatch():
    input("Press Enter to start the stopwatch.")
    start = time.monotonic()
    try:
        input("Timing... press Enter to stop.")
    except KeyboardInterrupt:
        print("Stopwatch interrupted.")
        return
    print("Elapsed:", round(time.monotonic() - start, 2), "seconds")


def instruments():
    while True:
        print("\n=== INSTRUMENT PANEL — PC SIMULATION ===")
        print("1 Temperature (simulated) | 2 Wi-Fi signal (simulated) | 3 Stopwatch | 4 LED | 5 Bluetooth | 0 Back")
        choice = input("Instrument> ").strip()
        if choice == "1":
            simulated_thermometer()
        elif choice == "2":
            simulated_wifi_signal()
        elif choice == "3":
            stopwatch()
        elif choice == "4":
            instrument_command("LED ON" if not LED_STATE else "LED OFF")
        elif choice == "5":
            bluetooth_command("BT STATUS")
        elif choice == "0":
            return
        else:
            print("Choose 0, 1, 2, 3, 4, or 5.")


def _nmcli_output(arguments, timeout=15):
    try:
        return subprocess.run(arguments, check=False, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        print("NetworkManager could not be reached:", error)
        return None


def _nmcli_wifi_devices():
    result = _nmcli_output(["nmcli", "--terse", "--fields", "DEVICE,TYPE,STATE,CONNECTION",
                            "device", "status"])
    if result is None or result.returncode:
        if result is not None:
            print((result.stderr or result.stdout or "NetworkManager returned an error.").strip())
        return None
    devices = []
    for line in (result.stdout or "").splitlines():
        fields = line.split(":", 3)
        if len(fields) >= 3 and fields[1] in ("wifi", "802-11-wireless"):
            devices.append(fields)
    return devices


def _wifi_device_ready(devices):
    return any(len(fields) >= 3 and fields[2].lower() not in ("unavailable", "unmanaged")
               for fields in devices)


def wifi_check():
    """Explain whether the current PC can see a Wi-Fi adapter and its service."""
    print("=== WI-FI DIAGNOSTICS ===")
    if os.name == "nt":
        if not shutil.which("netsh"):
            print("Windows netsh is unavailable.")
            return
        for label, arguments in (
            ("Wi-Fi interfaces", ["netsh", "wlan", "show", "interfaces"]),
            ("Wi-Fi drivers", ["netsh", "wlan", "show", "drivers"]),
        ):
            print("--", label, "--")
            try:
                result = subprocess.run(arguments, check=False, capture_output=True,
                                        text=True, encoding="utf-8", errors="replace", timeout=20)
                print((result.stdout or result.stderr or "No details returned.").strip())
                if result.returncode:
                    print("Exit code:", result.returncode)
            except (OSError, subprocess.TimeoutExpired) as error:
                print("Could not inspect Wi-Fi:", error)
        print("If this is a VirtualBox guest, its default network card appears as Ethernet, not Wi-Fi.")
        return
    if not sys.platform.startswith("linux"):
        print("Use the operating system's Wi-Fi settings on this platform.")
        return
    if not shutil.which("nmcli"):
        print("NetworkManager's nmcli is missing. Install it with CALC SUDO APT INSTALL network-manager.")
        return
    general = _nmcli_output(["nmcli", "general", "status"])
    if general is None or general.returncode:
        print("NetworkManager is not responding. Check that its service is running.")
        if general is not None:
            print((general.stderr or general.stdout or "").strip())
        return
    print("NetworkManager:", (general.stdout or "").strip() or "running")
    radio = _nmcli_output(["nmcli", "radio", "wifi"])
    if radio is not None:
        print("Wi-Fi radio:", (radio.stdout or radio.stderr or "unknown").strip())
    devices = _nmcli_wifi_devices()
    if devices is None:
        return
    if not devices:
        print("Linux cannot see a Wi-Fi adapter. A virtual Ethernet adapter cannot scan Wi-Fi networks.")
        print("In VirtualBox, connect a USB Wi-Fi adapter to the guest. On a physical PC, check the adapter and its firmware.")
        return
    print("Wi-Fi devices:")
    for fields in devices:
        print("  {} — {} — {}".format(fields[0], fields[2], fields[3] if len(fields) > 3 else ""))
    if not _wifi_device_ready(devices):
        print("The adapter is visible but unavailable to NetworkManager. Check its firmware, hardware switch, and NetworkManager permissions.")
    if radio is not None and "disabled" in (radio.stdout or "").lower():
        print("The software radio is off. Type WIFI ON to enable it, or check the hardware switch.")


def wifi_command(command):
    """Use the native Windows or Linux Wi-Fi manager; Pico has separate firmware."""
    original = re.sub(r"\s+", " ", command.strip())
    upper = original.upper()
    connect_match = re.match(r"^WIFI\s+CONNECT(?:\s+(.*))?$", original, re.IGNORECASE)
    ssid = (connect_match.group(1) or "").strip() if connect_match else ""
    if upper in ("WIFI HELP", "WIFI ?"):
        print("WIFI [STATUS] | WIFI CHECK | WIFI PROFILES | WIFI SCAN | WIFI CONNECT [SSID] | WIFI DISCONNECT")
        print("Linux also supports WIFI ON and WIFI OFF. In VirtualBox, Wi-Fi scanning needs a USB Wi-Fi adapter passed through to the guest.")
        return
    if upper == "WIFI CHECK":
        wifi_check()
        return
    if os.name == "nt":
        if upper in ("WIFI", "WIFI STATUS", "NETINFO WIFI"):
            args = ["netsh", "wlan", "show", "interfaces"]
        elif upper == "WIFI PROFILES":
            args = ["netsh", "wlan", "show", "profiles"]
        elif upper in ("SCAN", "WIFI SCAN"):
            args = ["netsh", "wlan", "show", "networks", "mode=bssid"]
        elif upper in ("CONNECT", "WIFI CONNECT") or connect_match:
            ssid = ssid or input("Saved Wi-Fi profile name (SSID): ").strip()
            if not ssid:
                print("No Wi-Fi profile name was entered.")
                return
            if len(ssid.encode("utf-8")) > 32 or any(ord(char) < 32 or ord(char) == 127 for char in ssid):
                print("Enter a Wi-Fi profile name up to 32 bytes long, without control characters.")
                return
            args = ["netsh", "wlan", "connect", "name=" + ssid]
        elif upper in ("DISCONNECT", "WIFI DISCONNECT"):
            args = ["netsh", "wlan", "disconnect"]
        elif upper in ("WIFI ON", "WIFI OFF"):
            print("Use Windows Quick Settings or Settings > Network & Internet to toggle Wi-Fi.")
            return
        else:
            print("Unknown Wi-Fi command. Type WIFI HELP.")
            return
        try:
            result = subprocess.run(args, check=False, timeout=90)
            if result.returncode:
                print("Wi-Fi command failed with exit code", result.returncode, "Type WIFI CHECK for diagnostics.")
        except (OSError, subprocess.TimeoutExpired) as error:
            print("Wi-Fi command could not complete:", error)
        return

    if not sys.platform.startswith("linux"):
        print("Direct Wi-Fi commands support Windows and Linux. Use this system's Wi-Fi settings instead.")
        return
    if not shutil.which("nmcli"):
        print("NetworkManager's nmcli is missing. Install it with CALC SUDO APT INSTALL network-manager.")
        return
    if upper in ("WIFI", "WIFI STATUS", "NETINFO WIFI"):
        wifi_check()
        return
    if upper == "WIFI PROFILES":
        profiles = _nmcli_output(["nmcli", "--terse", "--fields", "NAME,TYPE", "connection", "show"])
        if profiles is None or profiles.returncode:
            if profiles is not None:
                print((profiles.stderr or profiles.stdout or "Could not read saved Wi-Fi profiles.").strip())
            return
        wireless = []
        for line in (profiles.stdout or "").splitlines():
            fields = line.rsplit(":", 1)
            if len(fields) == 2 and fields[1] in ("wifi", "802-11-wireless"):
                wireless.append(fields[0])
        print("\n".join(wireless) if wireless else "No saved Wi-Fi profiles were found.")
        return
    elif upper in ("SCAN", "WIFI SCAN"):
        devices = _nmcli_wifi_devices()
        if devices is None:
            return
        if not devices:
            wifi_check()
            return
        if not _wifi_device_ready(devices):
            print("No Wi-Fi device is ready. Type WIFI CHECK for adapter diagnostics.")
            return
        radio = _nmcli_output(["nmcli", "radio", "wifi"])
        if radio is not None and "disabled" in (radio.stdout or "").lower():
            print("Wi-Fi is disabled. Type WIFI ON, then try WIFI SCAN again.")
            return
        rescan = subprocess.run(["nmcli", "device", "wifi", "rescan"], check=False, timeout=20)
        if rescan.returncode:
            print("Wi-Fi rescan failed with exit code", rescan.returncode, ". Showing cached scan results.")
        args = ["nmcli", "--fields", "IN-USE,SSID,SECURITY,SIGNAL", "device", "wifi", "list"]
    elif upper in ("CONNECT", "WIFI CONNECT") or connect_match:
        devices = _nmcli_wifi_devices()
        if devices is None:
            return
        if not devices:
            wifi_check()
            return
        if not _wifi_device_ready(devices):
            print("No Wi-Fi device is ready. Type WIFI CHECK for adapter diagnostics.")
            return
        ssid = ssid or input("Wi-Fi network name (SSID): ").strip()
        if not ssid or len(ssid.encode("utf-8")) > 32 or any(ord(char) < 32 or ord(char) == 127 for char in ssid):
            print("Enter a Wi-Fi network name up to 32 bytes long, without control characters.")
            return
        print("NetworkManager may prompt for the network password; CalculanatorOS does not display it.")
        args = ["nmcli", "--ask", "device", "wifi", "connect", ssid]
    elif upper in ("DISCONNECT", "WIFI DISCONNECT"):
        devices = _nmcli_wifi_devices()
        if devices is None:
            return
        connected = next((fields[0] for fields in devices if fields[2].lower().startswith("connected")), "")
        if not connected:
            print("No Wi-Fi connection is active.")
            return
        args = ["nmcli", "device", "disconnect", connected]
    elif upper in ("WIFI ON", "WIFI OFF"):
        args = ["nmcli", "radio", "wifi", "on" if upper.endswith("ON") else "off"]
    else:
        print("Unknown Wi-Fi command. Type WIFI HELP.")
        return
    try:
        result = subprocess.run(args, check=False, timeout=90)
        if result.returncode:
            print("Wi-Fi command failed with exit code", result.returncode, "Type WIFI CHECK for diagnostics.")
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Wi-Fi command could not complete:", error)


def bluetooth_command(command):
    command = re.sub(r"\s+", " ", command.strip().upper())
    if command in ("BLUETOOTH", "BT", "BT STATUS"):
        if os.name == "nt":
            args = ["powershell", "-NoProfile", "-Command",
                    "Get-PnpDevice -Class Bluetooth | Select-Object Status,FriendlyName | Format-Table -AutoSize"]
        elif shutil.which("bluetoothctl"):
            args = ["bluetoothctl", "show"]
        else:
            print("Debian Bluetooth tools are missing. Add them with CALC SUDO APT INSTALL bluez.")
            return
        try:
            result = subprocess.run(args, check=False, timeout=20)
            if result.returncode:
                print("Bluetooth status command failed with exit code", result.returncode)
        except (OSError, subprocess.TimeoutExpired) as error:
            print("Could not read Bluetooth status:", error)
    elif command in ("BT DEVICES", "BLUETOOTH DEVICES") and os.name != "nt":
        if not shutil.which("bluetoothctl"):
            print("Install Debian Bluetooth tools with CALC SUDO APT INSTALL bluez.")
            return
        result = subprocess.run(["bluetoothctl", "devices"], check=False, timeout=20)
        if result.returncode:
            print("Bluetooth device list failed with exit code", result.returncode)
    elif command in ("BT SCAN", "BLUETOOTH SCAN"):
        try:
            import asyncio
            from bleak import BleakScanner
            devices = asyncio.run(BleakScanner.discover(timeout=5))
            if not devices:
                print("No BLE devices found.")
            for device in devices:
                print("-", device.name or "(unnamed)", device.address,
                      "RSSI", getattr(device, "rssi", "?"), "dBm")
        except ImportError:
            if os.name == "nt":
                print("BLE scan on Windows requires Bleak. Install it with: py -m pip install bleak")
            else:
                print("BLE scan on Debian requires Bleak. Add it with CALC SUDO APT INSTALL python3-bleak.")
        except Exception as error:
            print("Bluetooth scan failed:", error)
    else:
        print("Use BT STATUS, BT DEVICES, or BT SCAN.")


def package_command(command):
    parts = command.strip().split(" ", 2)
    action = parts[1].upper() if len(parts) > 1 else "HELP"
    package = parts[2].strip() if len(parts) > 2 else ""
    if action == "HELP":
        print("PKG LIST | PKG INSTALL <package_name>")
        print("Installation uses mpremote and a connected Pico with Wi-Fi.")
    elif action == "LIST":
        if not shutil.which("mpremote"):
            print("To list Pico files, install mpremote: py -m pip install mpremote")
        else:
            try:
                result = subprocess.run(["mpremote", "fs", "ls", ":"], check=False, timeout=30)
                if result.returncode == 0:
                    print("Pico file list completed.")
                else:
                    print("Could not list Pico files. mpremote exit code:", result.returncode)
            except (OSError, subprocess.TimeoutExpired) as error:
                print("Could not list Pico files:", type(error).__name__)
    elif action == "INSTALL":
        if not re.fullmatch(r"[A-Za-z0-9._-]+", package):
            print("Usage: PKG INSTALL package_name")
            return
        if input("Install third-party package '" + package + "'? Type INSTALL to confirm: ").strip() != "INSTALL":
            print("Installation cancelled.")
            return
        if not shutil.which("mpremote"):
            print("Install mpremote on the PC: py -m pip install mpremote")
            return
        print("Pico must be connected over USB and to Wi-Fi.")
        try:
            result = subprocess.run(["mpremote", "mip", "install", package], check=False, timeout=120)
            if result.returncode == 0:
                print("Package installation completed:", package)
            else:
                print("Package installation failed with exit code", result.returncode,
                      "Check the Pico connection, Wi-Fi, and package name.")
        except subprocess.TimeoutExpired:
            print("Package installation timed out after 120 seconds.")
        except OSError as error:
            print("Could not start mpremote:", error)
    else:
        print("Unknown action. Use PKG HELP.")


def instrument_command(command):
    global LED_STATE
    if command in ("INSTRUMENTS", "INSTRUMENT_PANEL"):
        instruments()
    elif command == "LED ON":
        LED_STATE = True
        print("SIMULATED LED is on (PC mode).")
    elif command == "LED OFF":
        LED_STATE = False
        print("SIMULATED LED is off (PC mode).")
    elif command == "LED":
        print("SIMULATED LED is", "on." if LED_STATE else "off.")
    elif command.startswith("LED"):
        print("Usage: LED [ON|OFF]")


def system_tools_app():
    commands = ("SYSINFO", "MEMORY", "PROCESSES", "BATTERY", "NETWORK", "WHOAMI", "PWD", "LS", "UNAME", "DF", "FREE", "PS", "IP", "UPTIME")
    while True:
        print("\n=== SYSTEM TOOLS ===")
        for number, name in enumerate(commands, 1):
            print(str(number) + ".", name)
        print("0. Back")
        choice = input("System> ").strip().upper()
        if choice in ("0", "BACK", "EXIT"):
            return
        if choice.isdigit() and 1 <= int(choice) <= len(commands):
            name = commands[int(choice) - 1]
        elif choice in commands:
            name = choice
        else:
            print("Choose a command name, number, or 0.")
            continue
        if name == "SYSINFO":
            system_dashboard_app()
        elif name == "MEMORY":
            print("Host memory:", host_system_snapshot()["memory"])
        elif name == "PROCESSES":
            process_monitor_app()
        elif name == "BATTERY":
            print("Host battery:", host_system_snapshot()["battery"])
        elif name == "NETWORK":
            print(host_network_snapshot())
        else:
            debian_command(name)


register_app("calculator", "Evaluate arithmetic expressions.", calculator_mode)
register_app("notes", "Create and view local notes.", notes_app)
register_app("settings", "View and change system preferences.", settings_app)
register_app("instruments", "Open the PC hardware simulation panel.", instruments)
register_app("converter", "Convert length, mass, storage, and temperature units.", unit_converter_app)
register_app("dashboard", "View read-only PC and CalculanatorOS status.", system_dashboard_app)
register_app("password-generator", "Create a random password; it is not saved.", password_generator_app)
register_app("stopwatch", "Measure elapsed time.", stopwatch)
register_app("files", "View the safe file tree for the OS sandbox.", files_app)
register_app("file-manager", "Create, read, edit, and remove files in the OS data folder.", file_manager_app)
register_app("editor", "Edit Python source with syntax checks and automatic backups.", edit_os_app)
register_app("desktop", "Open the responsive graphical desktop.", open_desktop)
register_app("system", "Open common read-only Debian and PC system commands.", system_tools_app)
register_app("processes", "Inspect host processes without changing them.", process_monitor_app)
register_app("network", "View network adapters, Wi-Fi, and Bluetooth.", network_tools_app)
register_app("calendar", "Browse a printable monthly calendar.", calendar_app)
register_app("downloads", "Review, create, and remove saved downloads.", download_manager_app)
register_app("browser", "Open an HTTP or HTTPS address in the host browser.", lambda: start_url(""))
register_app("matrix", "Run a short interruptible terminal animation.", matrix_mode_app)


HELP_COMMANDS = (
    "HELP | HELP_BOOK | APPS | APP <name> | MENU | ALIAS [LIST|name=command|DELETE name] | HISTORY [CLEAR] | EDITOS | DESKTOP | TERMINAL | SCREEN [INFO|DESKTOP|TERMINAL] | "
    "SETTINGS [THEME|STARTUP|WALLPAPER] | WALLPAPER <path|DEFAULT> | COLOR [code] | HARDWARE | "
    "INFO | MORE INFO | ABOUT | CREATOR | VER | VERSION | DATE | CALENDAR [YYYY-MM] | UPTIME | SYSINFO | MEMORY | PROCESSES | BATTERY | NETWORK [WIFI|SCAN] | CLEAR | "
    "CALC [expression] | CALC SUDO <safe action> | SUDO <safe action> | SHUTDOWN | REBOOT | "
    "INSTRUMENTS | LED [ON|OFF] | WIFI [HELP|CHECK|STATUS|PROFILES|ON|OFF|SCAN|CONNECT|DISCONNECT] | "
    "BLUETOOTH | BT STATUS | BT DEVICES | BT SCAN | PKG HELP | PKG LIST | PKG INSTALL <name> | "
    "APT UPDATE | APT INSTALL <name> | LINUX HELP | WHOAMI | PWD | LS [path] | UNAME | DF | FREE | PS | "
    "UPDATE [CHECK|INSTALL] | UPDATE SOURCE <URL> | PING | NETINFO | IP | NOTE [text] | READ.NOTES | "
    "MATRIX | FILE TREE | TREE | FILE [HELP|LIST|READ|WRITE|MKDIR|TOUCH|DELETE] | DOWNLOAD | CAL.APT INSTALL | START <website> | PASSWD | SECURITY | EXIT | QUIT"
)
RESERVED_ALIAS_NAMES = {
    entry.strip().split()[0].upper() for entry in HELP_COMMANDS.split("|") if entry.strip()
}
RESERVED_ALIAS_NAMES.update(name.upper() for name in APP_REGISTRY)
HELP_BOOK = (
    "HELP — show the short list of available commands.",
    "HELP_BOOK — show this detailed command guide.",
    "APPS or MENU — open the app launcher. Add apps with register_app(name, description, callback).",
    "APP <name> — launch an app by name, for example APP calculator.",
    "ALIAS [LIST|name=command|DELETE name] — save simple command shortcuts in settings; aliases cannot call other aliases.",
    "HISTORY [CLEAR] — review the last 40 commands in this session or clear the in-memory history; notes, URLs, and file paths are redacted.",
    "EDITOS — open the built-in Python editor for files beside the desktop OS; syntax checks and backups are automatic.",
    "SETTINGS — show saved user, theme, startup, wallpaper, and update preferences.",
    "SETTINGS THEME <name> — save cyberpunk, green, amber, plain, ocean, or violet desktop and terminal colors.",
    "SETTINGS STARTUP <shell|menu|desktop> — choose the first screen after sign-in.",
    "SETTINGS WALLPAPER <path|DEFAULT> or WALLPAPER <path|DEFAULT> — set or reset the desktop image.",
    "DESKTOP — open the responsive graphical desktop. Esc/F11 leaves full screen; VirtualBox uses Right Ctrl as its host key.",
    "TERMINAL — open another terminal sized from the detected display; on a text console the current terminal is already fitted.",
    "SCREEN [INFO|DESKTOP|TERMINAL] — show display and terminal dimensions or open a screen-fitted desktop/terminal.",
    "COLOR [code] — change terminal colors like Windows CMD, for example COLOR 0A; COLOR alone restores startup colors.",
    "HARDWARE — explain whether this PC build is simulating or accessing hardware.",
    "INFO, MORE INFO, ABOUT, CREATOR — show project and build information.",
    "VER or VERSION — show the CalculanatorOS version.",
    "DATE — show the computer's date and time.",
    "UPTIME — show Debian system uptime or the Windows CalculanatorOS session uptime.",
    "CLEAR — clear the terminal window.",
    "CALC [expression] — safely calculate +, -, *, / and parentheses (maximum 256 characters).",
    "INSTRUMENTS or INSTRUMENT_PANEL — open the PC simulation panel.",
    "LED [ON|OFF] — view or change the simulated PC LED state.",
    "WIFI or WIFI STATUS — show PC Wi-Fi state. WIFI HELP lists all Wi-Fi commands.",
    "WIFI CHECK — diagnose NetworkManager, Wi-Fi radio, and visible adapters; it explains missing VirtualBox Wi-Fi hardware.",
    "WIFI PROFILES — list saved Wi-Fi profiles without displaying passwords.",
    "WIFI SCAN — scan nearby networks. Linux uses NetworkManager and reports when no Wi-Fi adapter is visible.",
    "WIFI CONNECT [SSID] — use a saved Windows profile or connect through Linux NetworkManager; any needed password is prompted by the host OS.",
    "WIFI DISCONNECT — disconnect the active Wi-Fi adapter only.",
    "WIFI ON/OFF — enable or disable Linux NetworkManager's Wi-Fi radio; Windows uses Quick Settings.",
    "BLUETOOTH or BT STATUS — show the Windows adapter or Debian controller status.",
    "BT DEVICES — list paired/known Bluetooth devices on Debian.",
    "BT SCAN — scan for Bluetooth Low Energy devices; Debian requires BlueZ and python3-bleak.",
    "PKG HELP — show package command help.",
    "PKG LIST — list files on a connected Pico using mpremote.",
    "PKG INSTALL <name> — after confirmation, install a third-party MicroPython package on Pico.",
    "UPDATE or UPDATE INSTALL — check the configured GitHub release manifest and, after confirmation, verify and install the desktop update.",
    "UPDATE CHECK — check for a newer desktop version without installing it.",
    "UPDATE SOURCE <GitHub repository URL> — save the HTTPS release source; releases must include calculanatoros-update.json and CalculanatorOS.py assets.",
    "PING — send one ping with the correct Windows or Debian count option.",
    "NETINFO or IP — show addresses and routes on Debian, or Windows network configuration.",
    "WHOAMI, PWD, LS [path], UNAME, DF, FREE, PS, UPTIME — common read-only system commands.",
    "BOOTLOG — show the last 200 lines of the desktop startup log.",
    "SYSINFO — show host model, Python version, CPU count, memory, disk, battery, and system uptime.",
    "MEMORY — show current host memory usage from the operating system.",
    "PROCESSES — list host processes; this command is read-only and does not stop tasks.",
    "BATTERY — show battery level and charging state when the host exposes them.",
    "NETWORK [WIFI|SCAN] — show host network interfaces, Wi-Fi adapter state, or scan nearby networks.",
    "CALENDAR [YYYY-MM] — show a month and browse with N, P, or Q.",
    "LINUX HELP — show the supported cross-platform system command list.",
    "APT UPDATE or APT INSTALL <package> — perform a Debian package action after password and exact-command confirmation.",
    "CALC SUDO <safe action> — re-check the CalculanatorOS password and require an exact confirmation before SHUTDOWN, REBOOT, or APT actions; no arbitrary root shell is provided.",
    "SUDO <safe action> — alias for CALC SUDO. Linux sudo may separately ask for the Debian account password.",
    "SHUTDOWN or POWER OFF — request system power-off after typing SHUTDOWN to confirm.",
    "REBOOT or RESTART — request system restart after typing REBOOT to confirm.",
    "NOTE [text] — append a note to CalculanatorOS_Files/notes.txt.",
    "READ.NOTES — read notes from CalculanatorOS_Files/notes.txt.",
    "MATRIX — show a short text animation.",
    "FILE TREE or TREE — show folder and file names inside CalculanatorOS_Files; links are not followed.",
    "FILE LIST [folder] — list items inside CalculanatorOS_Files.",
    "FILE READ <path> — view a UTF-8 text file (maximum 2 MiB) inside CalculanatorOS_Files.",
    "FILE WRITE <path> — edit a UTF-8 text file inside CalculanatorOS_Files; .SAVE writes and .CANCEL discards.",
    "FILE MKDIR, TOUCH, DELETE — create folders/files or delete a regular file after confirmation, only inside CalculanatorOS_Files.",
    "DOWNLOAD or CAL.APT INSTALL — confirm and download one HTTPS file (maximum 10 MB) into the Downloads folder.",
    "START <website> — open an HTTP or HTTPS website in the default browser.",
    "SECURITY — show a summary of local account and download safeguards.",
    "PASSWD — change the app password after verifying the current password.",
    "EXIT or QUIT — close CalculanatorOS.",
    "PC hardware note — LED, temperature, and instrument-panel Wi-Fi signal are simulated; direct WIFI/BT commands use the host adapter.",
)


def main():
    global CURRENT_USER, COLOR_ENABLED, DEFAULT_COLOR
    session_started = time.monotonic()
    load_settings()
    DEFAULT_COLOR = {"cyberpunk": "0B", "green": "0A", "amber": "0E", "plain": "07", "ocean": "0B", "violet": "0D"}.get(SETTINGS["theme"], "0B")
    COLOR_ENABLED = enable_terminal_colors()
    set_console_color(DEFAULT_COLOR)
    cyberpunk_banner()
    set_console_color(DEFAULT_COLOR)
    if not authenticate():
        print("The terminal did not start.")
        reset_console_colors()
        return
    SETTINGS["username"] = CURRENT_USER
    try:
        save_settings()
    except OSError:
        print("Could not save the username preference; sign-in still succeeded.")
    print("PC MODE: GPIO and instrument readings are simulated; WIFI/BT use the PC OS when supported. Type HARDWARE or HELP.")
    if not os.environ.get("CALCULANATOROS_FROM_DESKTOP"):
        if SETTINGS["startup"] == "menu":
            apps_menu()
        elif SETTINGS["startup"] == "desktop":
            open_desktop()

    while True:
        try:
            raw = input(shell_prompt()).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break
        try:
            if not raw:
                continue
            typed_command = raw
            COMMAND_HISTORY.append(sanitize_history_entry(typed_command))
            del COMMAND_HISTORY[:-100]
            alias_parts = typed_command.split(maxsplit=1)
            alias_name = alias_parts[0].lower()
            if alias_name in SETTINGS.get("aliases", {}) and alias_name.upper() not in RESERVED_ALIAS_NAMES:
                target = SETTINGS["aliases"][alias_name]
                target_name = target.split(maxsplit=1)[0].lower()
                if target_name in SETTINGS["aliases"]:
                    print("Shortcut chains are disabled. Edit this shortcut with ALIAS.")
                    continue
                raw = target + (" " + alias_parts[1] if len(alias_parts) > 1 else "")
            cmd = raw.upper()
            if cmd in ("EXIT", "QUIT"):
                print("Goodbye!")
                break
            elif cmd in ("SHUTDOWN", "POWER OFF"):
                shutdown_command("SHUTDOWN")
            elif cmd in ("REBOOT", "RESTART"):
                shutdown_command("REBOOT")
            elif cmd == "SUDO" or cmd.startswith("SUDO "):
                calc_sudo_command(raw[4:].strip())
            elif cmd == "CALC SUDO" or cmd.startswith("CALC SUDO "):
                calc_sudo_command(raw[9:].strip())
            elif cmd == "HELP":
                print(HELP_COMMANDS)
            elif cmd == "HELP_BOOK":
                print("=== CALCULANATOROS HELP BOOK ===")
                for number, entry in enumerate(HELP_BOOK, 1):
                    print(f"{number:02d} | {entry}")
            elif cmd in ("APPS", "MENU"):
                apps_menu()
            elif cmd == "ALIAS" or cmd.startswith("ALIAS "):
                alias_command(raw[5:] if len(raw) > 5 else "")
            elif cmd == "HISTORY" or cmd.startswith("HISTORY "):
                history_command(raw[7:] if len(raw) > 7 else "")
            elif cmd.startswith("APP "):
                launch_app(raw[4:])
            elif cmd == "APP":
                print("Usage: APP <name>")
            elif cmd == "EDITOS":
                edit_os_app()
            elif cmd == "DESKTOP":
                open_desktop()
            elif cmd == "TERMINAL":
                terminal_window()
            elif cmd == "SCREEN" or cmd.startswith("SCREEN "):
                screen_command(raw[6:] if len(raw) > 6 else "")
            elif cmd == "WALLPAPER" or cmd.startswith("WALLPAPER "):
                wallpaper_command(raw[9:] if len(raw) > 9 else "")
            elif cmd in ("LINUX", "LINUX HELP", "DEBIAN"):
                print("Read-only commands: WHOAMI, PWD, LS [path], UNAME, DF, FREE, PS, IP, UPTIME.")
                print("For system packages use APT INSTALL <package>; privileged actions use CALC SUDO.")
            elif cmd in ("WHOAMI", "PWD", "LS", "UNAME", "DF", "FREE", "PS", "IP", "NETINFO") or any(
                    cmd.startswith(name + " ") for name in ("LS",)):
                parts = raw.split(maxsplit=1)
                debian_command(parts[0], parts[1] if len(parts) > 1 else "")
            elif cmd == "APT" or cmd.startswith("APT "):
                calc_sudo_command(raw)
            elif cmd == "SETTINGS":
                settings_command()
            elif cmd.startswith("SETTINGS "):
                settings_command(raw[9:])
            elif cmd == "UPDATE" or cmd.startswith("UPDATE "):
                update_command(raw[7:] if len(raw) > 6 else "")
            elif cmd == "COLOR":
                color_command()
            elif cmd.startswith("COLOR "):
                color_command(raw[6:])
            elif cmd == "HARDWARE":
                print("Mode: PC SIMULATION. No GPIO or sensor hardware is accessed by this desktop build.")
                print("WIFI and Bluetooth commands can use PC adapters through the host operating system when supported.")
                print("On Pico 2 W, the separate MicroPython firmware uses its real onboard LED and RP2350 chip-temperature sensor.")
            elif cmd == "INFO":
                print("CalculanatorOS is an experimental desktop test shell and Pico 2 W MicroPython firmware project.")
            elif cmd == "MORE INFO":
                print("Desktop testing and Pico firmware are separate builds.")
                print("Build:", BUILD)
            elif cmd == "ABOUT":
                print("Created in Calculanator Labs")
            elif cmd == "CREATOR":
                print("Created by a young developer from Czechia.")
            elif cmd in ("VER", "VERSION"):
                print("CalculanatorOS", VERSION)
            elif cmd == "DATE":
                print(datetime.datetime.now())
            elif cmd == "UPTIME":
                if os.name == "nt":
                    print("CalculanatorOS session uptime:", round(time.monotonic() - session_started, 1), "seconds")
                else:
                    debian_command("UPTIME")
            elif cmd == "BOOTLOG":
                print(boot_log_text())
            elif cmd in ("SYSINFO", "SYSTEM INFO", "DASHBOARD"):
                system_dashboard_app()
            elif cmd == "MEMORY":
                print("Host memory:", host_system_snapshot()["memory"])
            elif cmd in ("PROCESSES", "PROCESS"):
                process_monitor_app()
            elif cmd in ("BATTERY", "POWER STATUS"):
                print("Host battery:", host_system_snapshot()["battery"])
            elif cmd == "NETWORK" or cmd.startswith("NETWORK "):
                action = raw[7:].strip().upper() if len(raw) > 7 else "HOST"
                if action in ("", "HOST", "STATUS", "INTERFACES"):
                    print(host_network_snapshot())
                elif action in ("WIFI", "WIFI STATUS"):
                    print(host_wifi_snapshot())
                elif action in ("SCAN", "WIFI SCAN"):
                    print(host_wifi_scan())
                else:
                    print("Usage: NETWORK [HOST|WIFI|SCAN]")
            elif cmd == "CALENDAR" or cmd.startswith("CALENDAR "):
                calendar_app(raw[8:].strip() if len(raw) > 8 else "")
            elif cmd == "CLEAR":
                os.system("cls" if os.name == "nt" else "clear")
            elif cmd == "CALC":
                calculator_mode()
            elif cmd.startswith("CALC "):
                calculator_mode(raw[5:].strip())
            elif cmd in ("INSTRUMENTS", "INSTRUMENT_PANEL"):
                instruments()
            elif cmd.startswith("LED"):
                instrument_command(cmd)
            elif cmd in ("WIFI", "SCAN", "CONNECT", "DISCONNECT", "NETINFO WIFI") or cmd.startswith("WIFI "):
                wifi_command(raw)
            elif cmd in ("BLUETOOTH", "BT", "BT STATUS", "BT SCAN", "BLUETOOTH SCAN"):
                bluetooth_command(cmd)
            elif cmd in ("BT DEVICES", "BLUETOOTH DEVICES"):
                bluetooth_command(cmd)
            elif cmd == "PKG" or cmd.startswith("PKG "):
                package_command(raw)
            elif cmd == "PING":
                host = input("Host or IP address: ").strip()
                if host and re.fullmatch(r"[A-Za-z0-9_.:-]{1,253}", host):
                    try:
                        ping_args = ["ping", "-n", "1", host] if os.name == "nt" else ["ping", "-c", "1", host]
                        result = subprocess.run(ping_args, check=False, timeout=10)
                        if result.returncode:
                            print("Ping failed with exit code:", result.returncode)
                    except (OSError, subprocess.TimeoutExpired) as error:
                        print("Ping failed:", type(error).__name__)
                else:
                    print("Enter a valid host name or IP address.")
            elif cmd == "NOTE" or cmd.startswith("NOTE "):
                note = raw[4:].strip() if len(raw) > 4 else input("Note: ")
                if note:
                    try:
                        append_note(note)
                        print("Saved to", NOTES_FILE)
                    except OSError as error:
                        print("Could not save note:", error)
            elif cmd == "READ.NOTES":
                try:
                    with open(NOTES_FILE, "r", encoding="utf-8") as file:
                        notes = file.read()
                    print(notes or "There are no notes yet.")
                except FileNotFoundError:
                    print("There are no notes yet.")
                except OSError as error:
                    print("Could not read notes:", error)
            elif cmd == "MATRIX":
                matrix_mode_app()
            elif cmd == "TREE":
                file_tree()
            elif cmd == "FILE" or cmd.startswith("FILE "):
                file_command(raw[5:].strip() if len(raw) > 4 else "")
            elif cmd in ("DOWNLOAD", "CAL.APT INSTALL"):
                download_file()
            elif cmd == "START" or cmd.startswith("START "):
                start_url(raw[5:] if len(raw) > 5 else "")
            elif cmd == "SECURITY":
                print("Local sign-in uses salted PBKDF2-HMAC-SHA256 password hashes.")
                print("Downloads require HTTPS, are limited to 10 MB, and are never executed automatically.")
                print("Notes and downloads are stored in the CalculanatorOS_Files folder. Do not store secrets in notes.")
                print("This app password does not protect your Windows account or files.")
            elif cmd == "PASSWD":
                change_password()
            else:
                print("Unknown command. Type HELP.")
        except KeyboardInterrupt:
            print("\nCommand interrupted.")
        except Exception as error:
            print("Command failed:", error)
    reset_console_colors()


if __name__ == "__main__":
    main()
