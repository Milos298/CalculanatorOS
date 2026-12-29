"""Cyberpunk-style graphical desktop and built-in apps for CalculanatorOS PC."""
import datetime
import calendar as calendar_module
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import secrets
import threading
import tkinter as tk
import urllib.parse
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk
import host_services
import workspace_files


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CLI_PATH = os.path.join(BASE_DIR, "CalculanatorOS.py")
SETTINGS_PATH = os.path.join(BASE_DIR, "CalculanatorOS_settings.json")
NOTES_PATH = os.path.join(BASE_DIR, "CalculanatorOS_Files", "notes.txt")
PALETTES = {
    "cyberpunk": {"top": "#070712", "bottom": "#20103a", "accent": "#00e5ff", "panel": "#111326"},
    "green": {"top": "#071713", "bottom": "#102b25", "accent": "#52e0a1", "panel": "#10241f"},
    "amber": {"top": "#191208", "bottom": "#392714", "accent": "#ffc36b", "panel": "#2b2115"},
    "plain": {"top": "#101622", "bottom": "#243044", "accent": "#dce7f5", "panel": "#1a2535"},
    "ocean": {"top": "#061525", "bottom": "#123d59", "accent": "#6ad5ff", "panel": "#10263a"},
    "violet": {"top": "#120c25", "bottom": "#342052", "accent": "#c7a0ff", "panel": "#211933"},
}


def load_settings():
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_settings(settings, changed_keys):
    latest = load_settings()
    for key in changed_keys:
        latest[key] = settings[key]
    os.makedirs(BASE_DIR, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=BASE_DIR,
                                         prefix=".calculanator-desktop-", suffix=".tmp",
                                         delete=False) as file:
            temporary = file.name
            json.dump(latest, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, SETTINGS_PATH)
        temporary = None
    finally:
        if temporary and os.path.exists(temporary):
            os.remove(temporary)


import math


class Electronics:
    @staticmethod
    def resistor_bands(first, second, multiplier, tolerance):
        colors = ("black", "brown", "red", "orange", "yellow",
                  "green", "blue", "violet", "gray", "white")
        multipliers = {name: 10 ** index for index, name in enumerate(colors)}
        multipliers.update(gold=0.1, silver=0.01)
        if first.lower() not in colors[1:] or second.lower() not in colors:
            raise ValueError("Choose valid digit colors.")
        if multiplier.lower() not in multipliers:
            raise ValueError("Choose a valid multiplier color.")
        if tolerance.lower() not in ("brown", "red", "green", "blue", "violet", "gray", "gold", "silver"):
            raise ValueError("Choose a valid tolerance color.")
        return (10 * colors.index(first.lower()) + colors.index(second.lower())) * multipliers[multiplier.lower()]

    @staticmethod
    def positive(value, name):
        value = float(str(value).replace(",", "."))
        if not math.isfinite(value) or value <= 0:
            raise ValueError(name + " must be a positive finite number.")
        return value


    @staticmethod
    def ohms_law(volts, amps):
        return Electronics.positive(volts, "Voltage") / Electronics.positive(amps, "Current")


    @staticmethod
    def voltage_divider(volts, r1, r2):
        volts = Electronics.positive(volts, "Voltage")
        r1, r2 = Electronics.positive(r1, "R1"), Electronics.positive(r2, "R2")
        return volts * r2 / (r1 + r2)


    @staticmethod
    def led_resistor(supply, forward, amps):
        supply, forward = Electronics.positive(supply, "Supply"), Electronics.positive(forward, "Forward voltage")
        if supply <= forward:
            raise ValueError("Supply must exceed the LED forward voltage.")
        return (supply - forward) / Electronics.positive(amps, "Current")


    @staticmethod
    def rc_time(resistance, capacitance):
        return Electronics.positive(resistance, "Resistance") * Electronics.positive(capacitance, "Capacitance")


class Desktop:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.theme = self.settings.get("theme", "cyberpunk")
        if self.theme not in PALETTES:
            self.theme = "cyberpunk"
        if self.settings.get("startup") not in ("shell", "menu", "desktop"):
            self.settings["startup"] = "desktop"
        self.palette = PALETTES[self.theme]
        self.fullscreen = True
        self.background_photo = None
        self.resize_job = None
        self.clock_job = None
        self.font_family = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
        self.ttk_style = ttk.Style(root)
        try:
            self.ttk_style.theme_use("clam")
            self.ttk_style.configure("Treeview", background="#0a111b", foreground="#e8eef6",
                                     fieldbackground="#0a111b", rowheight=25, borderwidth=0,
                                     font=(self.font_family, 9))
            self.ttk_style.configure("Treeview.Heading", background="#172438", foreground="#dce7f5",
                                     font=(self.font_family, 9, "bold"), relief="flat")
            self.ttk_style.map("Treeview", background=[("selected", "#17657b")],
                               foreground=[("selected", "#ffffff")])
        except tk.TclError:
            pass

        root.title("CalculanatorOS Desktop")
        root.configure(bg=self.palette["top"])
        root.attributes("-fullscreen", True)
        root.bind("<Escape>", self.toggle_fullscreen)
        root.bind("<F11>", self.toggle_fullscreen)
        root.bind("<Control-space>", lambda _event: self.open_launcher())
        root.bind("<Configure>", self.schedule_draw)
        root.protocol("WM_DELETE_WINDOW", self.close_desktop)
        # Add a desktop app here with its launcher name, title, description, and callback.
        self.app_registry = [
            ("terminal", "Terminal", "Open the CalculanatorOS command shell.", self.open_terminal),
            ("calculator", "Calculator", "Solve expressions with the safe OS parser.", self.open_calculator),
            ("electronics", "Electronics", "Calculate resistance, voltage dividers and RC timing.", self.open_electronics),
            ("bootlog", "Boot Log", "Read the desktop startup log.", self.open_boot_log),
            ("notes", "Notes", "Read and save local notes.", self.open_notes),
            ("network", "Network Control Center", "Inspect Wi-Fi, Bluetooth, and interfaces.", self.open_network),
            ("monitor", "System Monitor", "View host memory, storage, battery, and processes.", self.open_system_monitor),
            ("calendar", "Calendar", "Browse months and check the current date.", self.open_calendar),
            ("files", "File Manager", "Manage files in CalculanatorOS_Files.", self.open_files),
            ("instruments", "Instrument Panel", "View host readings and simulated Pico devices.", self.open_instruments),
            ("editor", "OS Python Editor", "Edit source with syntax checks and backups.", self.open_os_editor),
            ("security", "Security Center", "Review local account security and change its password.", self.open_security_center),
            ("settings", "Personalize", "Set the theme, wallpaper, and startup view.", self.open_settings),
            ("web", "Web Browser", "Open an HTTP or HTTPS address in the host browser.", self.open_web),
        ]
        self.canvas = tk.Canvas(root, highlightthickness=0, bd=0, bg=self.palette["top"])
        self.canvas.pack(fill="both", expand=True)
        self.draw()

    def schedule_draw(self, _event=None):
        if self.resize_job is not None:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(80, self.draw)

    def _fit_font(self, width, height):
        return max(0.72, min(1.28, min(width / 1440, height / 900)))

    @staticmethod
    def _mix_color(start, end, amount):
        a = tuple(int(start[i:i + 2], 16) for i in (1, 3, 5))
        b = tuple(int(end[i:i + 2], 16) for i in (1, 3, 5))
        values = tuple(round(a[i] + (b[i] - a[i]) * amount) for i in range(3))
        return "#%02x%02x%02x" % values

    def _draw_default_background(self, width, height):
        steps = min(96, max(36, height // 9))
        top, bottom = self.palette["top"], self.palette["bottom"]
        for step in range(steps):
            color = self._mix_color(top, bottom, step / max(steps - 1, 1))
            y0 = int(height * step / steps)
            y1 = int(height * (step + 1) / steps) + 1
            self.canvas.create_rectangle(0, y0, width, y1, fill=color, outline="")
        glow = self.palette["accent"]
        self.canvas.create_oval(width * 0.60, -height * 0.70, width * 1.16, height * 0.28,
                                fill=self.palette["bottom"], outline="")
        self.canvas.create_oval(-width * 0.35, height * 0.62, width * 0.42, height * 1.45,
                                fill=self.palette["top"], outline="")
        self.canvas.create_oval(width * 0.75, height * 0.66, width * 0.77, height * 0.68,
                                fill=glow, outline="")

    def _draw_wallpaper(self, width, height):
        path = self.settings.get("wallpaper", "")
        if not path or not os.path.isfile(path):
            return False
        try:
            from PIL import Image, ImageOps, ImageTk
            with Image.open(path) as original:
                if original.width * original.height > 40_000_000:
                    return False
                image = ImageOps.fit(original.convert("RGB"), (width, height),
                                     method=Image.Resampling.LANCZOS)
            self.background_photo = ImageTk.PhotoImage(image)
            self.canvas.create_image(0, 0, image=self.background_photo, anchor="nw")
            self.canvas.create_rectangle(0, 0, width, height, fill="#07111d", stipple="gray50", outline="")
            return True
        except ImportError:
            try:
                self.background_photo = tk.PhotoImage(file=path)
                self.canvas.create_image(width // 2, height // 2, image=self.background_photo)
                self.canvas.create_rectangle(0, 0, width, height, fill="#07111d", stipple="gray50", outline="")
                return True
            except Exception:
                return False
        except Exception:
            return False

    def draw(self):
        self.resize_job = None
        self.palette = PALETTES.get(self.theme, PALETTES["green"])
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        if width < 100:
            width = self.root.winfo_width()
        if height < 100:
            height = self.root.winfo_height()
        if width < 100 or height < 100:
            width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        scale = self._fit_font(width, height)
        self.canvas.delete("all")
        if not self._draw_wallpaper(width, height):
            self._draw_default_background(width, height)

        self.canvas.create_rectangle(0, 0, width, 74 * scale, fill="#07111d", stipple="gray25", outline="")
        self.canvas.create_text(36 * scale, 36 * scale, anchor="w", text="CALCULANATOROS",
                                fill="#f4f7fb", font=(self.font_family, int(16 * scale), "bold"))
        self.canvas.create_text(285 * scale, 38 * scale, anchor="w", text="DESKTOP  /  PC EDITION",
                                fill="#a7b5c7", font=(self.font_family, int(9 * scale), "bold"))
        self.canvas.create_text(465 * scale, 38 * scale, anchor="w", text="⌕  APPS",
                                fill=self.palette["accent"], font=(self.font_family, int(9 * scale), "bold"),
                                tags=("app-launcher",))
        self.canvas.tag_bind("app-launcher", "<Button-1>", lambda _event: self.open_launcher())
        self.canvas.tag_bind("app-launcher", "<Enter>", lambda _event: self.canvas.itemconfigure("app-launcher", fill="#ffffff"))
        self.canvas.tag_bind("app-launcher", "<Leave>", lambda _event: self.canvas.itemconfigure("app-launcher", fill=self.palette["accent"]))
        display_size = f"{self.root.winfo_screenwidth()} × {self.root.winfo_screenheight()}"
        self.canvas.create_text(width - 78 * scale, 38 * scale, anchor="e",
                                text=display_size + "   •   " + datetime.datetime.now().strftime("%H:%M"),
                                fill="#d9e3ef", font=(self.font_family, int(10 * scale)), tags=("desktop-clock",))
        self.canvas.create_text(width - 28 * scale, 38 * scale, text="⏻", fill=self.palette["accent"],
                                font=(self.font_family, int(17 * scale), "bold"), tags=("power-menu",))
        self.canvas.tag_bind("power-menu", "<Button-1>", lambda _event: self.open_power_menu())
        self.canvas.tag_bind("power-menu", "<Enter>", lambda _event: self.canvas.itemconfigure("power-menu", fill="#ffffff"))
        self.canvas.tag_bind("power-menu", "<Leave>", lambda _event: self.canvas.itemconfigure("power-menu", fill=self.palette["accent"]))

        username = self.settings.get("username") or "Explorer"
        self.canvas.create_text(width / 2, height * 0.225, text="Good to see you, " + username,
                                fill="#f7f9fc", font=(self.font_family, int(30 * scale), "bold"))
        self.canvas.create_text(width / 2, height * 0.285,
                                text="A calm place to calculate, create, and explore.",
                                fill="#c4cfdd", font=(self.font_family, int(12 * scale)))

        columns = 4 if width >= 1500 else 3 if width >= 600 else 2
        gap = 18 * scale
        card_width = min(250 * scale, (width - 64 * scale - gap * (columns - 1)) / columns)
        entries = [
            ("terminal", "01", "Terminal", "Open the CalculanatorOS command shell."),
            ("calculator", "02", "Calculator", "Solve expressions with a clean keypad."),
            ("notes", "03", "Notes", "Keep notes in your local OS folder."),
            ("network", "04", "Network", "Inspect Wi-Fi, Bluetooth, and interfaces."),
            ("monitor", "05", "System Monitor", "View memory, storage, battery, and processes."),
            ("calendar", "06", "Calendar", "Browse months and check the current date."),
            ("files", "07", "File Manager", "Create and edit files in your OS folder."),
            ("instruments", "08", "Instruments", "See host readings and simulated Pico devices."),
            ("settings", "09", "Personalize", "Choose a theme, wallpaper, and screen mode."),
        ]
        rows = (len(entries) + columns - 1) // columns
        card_height = min(154 * scale,
                          max(80 * scale, (height * 0.56 - gap * (rows - 1)) / rows))
        total_width = columns * card_width + (columns - 1) * gap
        x_start = (width - total_width) / 2
        grid_height = rows * card_height + (rows - 1) * gap
        content_top = max(100 * scale, height * 0.33)
        content_bottom = height - 80 * scale
        free_height = max(0, content_bottom - content_top)
        y_start = content_top + max(0, (free_height - grid_height) / 2)
        compact_cards = card_height < 110 * scale
        for index, (key, number, title, description) in enumerate(entries):
            row, column = divmod(index, columns)
            x = x_start + column * (card_width + gap)
            y = y_start + row * (card_height + gap)
            tag = "app-" + key
            panel = self.palette["panel"]
            self.canvas.create_rectangle(x, y, x + card_width, y + card_height,
                                         fill=panel, outline="#35506a", width=max(1, int(scale)),
                                         tags=(tag, tag + "-background"))
            self.canvas.create_text(x + 25 * scale, y + 25 * scale, anchor="nw", text=number,
                                    fill=self.palette["accent"], font=(self.font_family, int(10 * scale), "bold"), tags=(tag,))
            self.canvas.create_text(x + 25 * scale, y + (38 if compact_cards else 69) * scale, anchor="w", text=title,
                                    fill="#f7f9fc", font=(self.font_family, int(17 * scale), "bold"), tags=(tag,))
            if not compact_cards:
                self.canvas.create_text(x + 25 * scale, y + 106 * scale, anchor="nw", width=card_width - 48 * scale,
                                        text=description, fill="#b6c3d2", font=(self.font_family, int(9 * scale)), tags=(tag,))
            self.canvas.create_text(x + card_width - 25 * scale, y + card_height - (11 if compact_cards else 24) * scale, anchor="e",
                                    text="OPEN  →", fill=self.palette["accent"],
                                    font=(self.font_family, int(8 * scale), "bold"), tags=(tag,))
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event, name=key: self.open_app(name))
            self.canvas.tag_bind(tag, "<Enter>", lambda _event, name=key: self.hover(name, True))
            self.canvas.tag_bind(tag, "<Leave>", lambda _event, name=key: self.hover(name, False))

        footer_y = height - 60 * scale
        self.canvas.create_text(34 * scale, footer_y, anchor="w", text="ESC / F11  ·  toggle full screen",
                                fill="#d2dbe6", font=(self.font_family, int(9 * scale)))
        self.canvas.create_text(width / 2, footer_y, text="VIRTUALBOX  ·  Right Ctrl releases the host key",
                                fill="#b2c0d0", font=(self.font_family, int(9 * scale)))
        self.canvas.create_text(width - 34 * scale, footer_y, anchor="e",
                                text="DISPLAY  " + display_size,
                                fill=self.palette["accent"], font=(self.font_family, int(9 * scale), "bold"))

        self.canvas.create_text(36 * scale, height - 25 * scale, anchor="w",
                                text="PC MODE  ·  GPIO simulated  ·  Network uses the host adapters",
                                fill="#92a1b3", font=(self.font_family, int(8 * scale)))
        self.canvas.create_text(width - 36 * scale, height - 25 * scale, anchor="e",
                                text="ALT+F4  ·  return to command shell",
                                fill="#92a1b3", font=(self.font_family, int(8 * scale)))
        if self.clock_job is not None:
            try:
                self.root.after_cancel(self.clock_job)
            except tk.TclError:
                pass
        self.clock_job = self.root.after(1000, self.update_clock)

    def update_clock(self):
        self.clock_job = None
        if not self.root.winfo_exists():
            return
        try:
            display_size = f"{self.root.winfo_screenwidth()} × {self.root.winfo_screenheight()}"
            scale = self._fit_font(self.canvas.winfo_width(), self.canvas.winfo_height())
            self.canvas.itemconfigure("desktop-clock", text=display_size + "   •   " + datetime.datetime.now().strftime("%H:%M"))
            self.clock_job = self.root.after(15000, self.update_clock)
        except tk.TclError:
            return

    def hover(self, name, active):
        color = "#213b50" if active else self.palette["panel"]
        self.canvas.itemconfigure("app-" + name + "-background", fill=color)

    def open_app(self, name):
        action = next((callback for key, _title, _description, callback in self.app_registry
                       if key == name), None)
        if action is None:
            messagebox.showinfo("App Launcher", "No app is registered as '" + name + "'.", parent=self.root)
            return
        action()

    def open_launcher(self):
        window = self.make_window("App Launcher", 520, 500)
        tk.Label(window, text="CALCULANATOROS APPS", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 12, "bold")).pack(anchor="w", padx=20, pady=(20, 10))
        search = tk.StringVar()
        entry = tk.Entry(window, textvariable=search, bg="#0a111b", fg="#f6f8fb",
                         insertbackground="#f6f8fb", relief="flat", font=(self.font_family, 11))
        entry.pack(fill="x", padx=20, ipady=8, pady=(0, 10))
        listing = tk.Listbox(window, bg="#0a111b", fg="#e8eef6", selectbackground="#17657b",
                             relief="flat", font=(self.font_family, 10), activestyle="none")
        listing.pack(fill="both", expand=True, padx=20, pady=4)
        apps = [(title, key, description) for key, title, description, _callback in self.app_registry]
        visible = []

        def refill(*_args):
            query = search.get().casefold()
            visible[:] = [item for item in apps if query in item[0].casefold()
                          or query in item[2].casefold()]
            listing.delete(0, "end")
            for title, _key, _description in visible:
                listing.insert("end", title)
            if visible:
                listing.selection_set(0)

        def launch(_event=None):
            selection = listing.curselection()
            if selection:
                key = visible[selection[0]][1]
                window.destroy()
                self.open_app(key)
            return "break"

        search.trace_add("write", refill)
        listing.bind("<Double-1>", launch)
        listing.bind("<Return>", launch)
        entry.bind("<Return>", lambda _event: (listing.focus_set(), launch()))
        self.button(window, "OPEN SELECTED APP", launch, accent=True).pack(anchor="e", padx=20, pady=14)
        refill()
        entry.focus_set()

    def open_web(self):
        raw = simpledialog.askstring("Web Browser", "Enter an HTTP or HTTPS address:", parent=self.root)
        if not raw:
            return
        value = raw.strip()
        if "://" not in value:
            value = "https://" + value
        try:
            parsed = urllib.parse.urlparse(value)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Enter a valid HTTP or HTTPS address without embedded credentials.")
            if not webbrowser.open(value):
                raise RuntimeError("The host did not open a browser.")
        except (ValueError, RuntimeError) as error:
            messagebox.showerror("Web Browser", str(error), parent=self.root)

    def open_files(self):
        window = self.make_window("File Manager", 900, 590)
        toolbar = tk.Frame(window, bg="#101a28")
        toolbar.pack(fill="x", padx=14, pady=(14, 8))
        location = tk.Label(toolbar, text="CalculanatorOS_Files/", bg="#101a28",
                            fg=self.palette["accent"], anchor="w", font=(self.font_family, 10, "bold"))
        location.pack(fill="x", padx=4)

        body = tk.Frame(window, bg="#101a28")
        body.pack(fill="both", expand=True, padx=14, pady=6)
        file_list = tk.Frame(body, bg="#101a28")
        file_list.pack(side="left", fill="y")
        tree = ttk.Treeview(file_list, columns=("kind", "size"), show="tree headings", selectmode="browse")
        tree.heading("#0", text="Name")
        tree.heading("kind", text="Type")
        tree.heading("size", text="Size")
        tree.column("#0", width=230, minwidth=130)
        tree.column("kind", width=86, minwidth=60, anchor="center")
        tree.column("size", width=90, minwidth=60, anchor="e")
        file_scroll = ttk.Scrollbar(file_list, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=file_scroll.set)
        tree.pack(side="left", fill="y", expand=True)
        file_scroll.pack(side="right", fill="y")
        editor_frame = tk.Frame(body, bg="#101a28")
        editor_frame.pack(side="left", fill="both", expand=True, padx=(10, 0))
        editor = tk.Text(editor_frame, bg="#0a111b", fg="#edf2f8", insertbackground="#edf2f8",
                         relief="flat", wrap="word", font=(self.font_family, 10), padx=12, pady=12,
                         undo=True)
        editor.pack(fill="both", expand=True)
        status = tk.Label(window, text="Files stay inside CalculanatorOS_Files. Text files are limited to 2 MiB.",
                          bg="#101a28", fg="#9eacbd", anchor="w", font=(self.font_family, 8))
        status.pack(fill="x", padx=18, pady=(0, 8))
        current = {"folder": "", "file": ""}

        def refresh(select_path=None):
            try:
                rows = workspace_files.list_directory(current["folder"])
            except (OSError, ValueError) as error:
                messagebox.showerror("File Manager", str(error), parent=window)
                return
            for item in tree.get_children():
                tree.delete(item)
            for row in rows:
                relative = os.path.join(current["folder"], row[0]) if current["folder"] else row[0]
                size = "{} B".format(row[2]) if len(row) > 2 else "—"
                tree.insert("", "end", iid=relative, text=row[0], values=(row[1], size))
            display = current["folder"].replace("\\", "/")
            location.configure(text="CalculanatorOS_Files/" + (display + "/" if display else ""))
            if select_path and tree.exists(select_path):
                tree.selection_set(select_path)
                tree.see(select_path)

        def selected_path():
            selected = tree.selection()
            return selected[0] if selected else ""

        def save_file(confirm=True):
            path = current["file"]
            if not path:
                return False
            if confirm and not messagebox.askyesno("Save file", "Save changes to " + path + "?", parent=window):
                return False
            try:
                workspace_files.write_text(path, editor.get("1.0", "end-1c"))
                editor.edit_modified(False)
                status.configure(text="Saved " + path)
                refresh(path)
                return True
            except (OSError, ValueError) as error:
                messagebox.showerror("Save file", str(error), parent=window)
                return False

        def can_leave_file():
            if not editor.edit_modified():
                return True
            answer = messagebox.askyesnocancel("Unsaved changes", "Save changes to " + current["file"] + "?", parent=window)
            if answer is None:
                return False
            if answer:
                return save_file(confirm=False)
            editor.edit_modified(False)
            return True

        def open_selected(_event=None):
            path = selected_path()
            if not path:
                return
            if path != current["file"] and not can_leave_file():
                return
            try:
                resolved = workspace_files.resolve(path)
                if os.path.isdir(resolved):
                    current["folder"] = path
                    current["file"] = ""
                    editor.delete("1.0", "end")
                    editor.edit_modified(False)
                    refresh()
                    return
                content = workspace_files.read_text(path)
                editor.delete("1.0", "end")
                editor.insert("1.0", content)
                editor.edit_modified(False)
                current["file"] = path
                status.configure(text="Editing " + path + "  ·  UTF-8 text file")
            except (OSError, UnicodeError, ValueError) as error:
                messagebox.showerror("Open file", str(error), parent=window)

        def go_up():
            if not can_leave_file():
                return
            current["folder"] = os.path.dirname(current["folder"])
            current["file"] = ""
            editor.delete("1.0", "end")
            editor.edit_modified(False)
            refresh()

        def new_file():
            if not can_leave_file():
                return
            name = simpledialog.askstring("New file", "File name:", parent=window)
            if not name:
                return
            path = os.path.join(current["folder"], name)
            try:
                workspace_files.create_file(path)
                current["file"] = path
                refresh(path)
                editor.delete("1.0", "end")
                editor.edit_modified(False)
                status.configure(text="New file: " + path)
            except (OSError, ValueError) as error:
                messagebox.showerror("New file", str(error), parent=window)

        def new_folder():
            name = simpledialog.askstring("New folder", "Folder name:", parent=window)
            if not name:
                return
            path = os.path.join(current["folder"], name)
            try:
                workspace_files.make_directory(path)
                refresh(path)
            except (OSError, ValueError) as error:
                messagebox.showerror("New folder", str(error), parent=window)

        def delete_file():
            path = selected_path()
            if not path:
                messagebox.showinfo("Delete file", "Select a regular file first.", parent=window)
                return
            try:
                resolved = workspace_files.resolve(path)
                if not os.path.isfile(resolved):
                    messagebox.showinfo("Delete file", "Only regular files can be deleted here.", parent=window)
                    return
                if path == current["file"] and not can_leave_file():
                    return
                if not messagebox.askyesno("Delete file", "Permanently delete " + path + "?", parent=window):
                    return
                workspace_files.delete_file(path)
                current["file"] = ""
                editor.delete("1.0", "end")
                refresh()
                status.configure(text="Deleted " + path)
            except (OSError, ValueError) as error:
                messagebox.showerror("Delete file", str(error), parent=window)

        actions = tk.Frame(window, bg="#101a28")
        actions.pack(fill="x", padx=14, pady=(0, 8))
        for index, (label, action) in enumerate((
                ("UP", go_up), ("NEW FILE", new_file), ("NEW FOLDER", new_folder),
                ("SAVE", save_file), ("DELETE", delete_file), ("REFRESH", refresh))):
            button = self.button(actions, label, action, accent=(label == "SAVE"))
            button.grid(row=index // 3, column=index % 3, sticky="ew", padx=3, pady=2)
        for column in range(3):
            actions.grid_columnconfigure(column, weight=1)
        tree.bind("<Double-1>", open_selected)
        tree.bind("<<TreeviewSelect>>", lambda _event: status.configure(text="Selected: " + selected_path())
                  if selected_path() else None)
        refresh()
        window.protocol("WM_DELETE_WINDOW", lambda: window.destroy() if can_leave_file() else None)

    def open_os_editor(self):
        window = self.make_window("CalculanatorOS Python Editor", 1040, 680)
        tk.Label(window, text="OS PYTHON EDITOR", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 12, "bold")).pack(anchor="w", padx=18, pady=(18, 8))
        tk.Label(window, text="Edits apply after restarting CalculanatorOS. Saving checks syntax and keeps a backup.",
                 bg="#101a28", fg="#9eacbd", font=(self.font_family, 9)).pack(anchor="w", padx=18, pady=(0, 10))
        body = tk.Frame(window, bg="#101a28")
        body.pack(fill="both", expand=True, padx=18, pady=6)
        files = sorted(name for name in os.listdir(BASE_DIR)
                       if name.lower().endswith(".py") and os.path.isfile(os.path.join(BASE_DIR, name))
                       and not os.path.islink(os.path.join(BASE_DIR, name)))
        listing = tk.Listbox(body, bg="#0a111b", fg="#e8eef6", selectbackground="#17657b",
                             relief="flat", width=30, font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 9))
        listing.pack(side="left", fill="y")
        for name in files:
            listing.insert("end", name)
        editor = tk.Text(body, bg="#080d16", fg="#dce7f5", insertbackground="#dce7f5",
                         selectbackground="#17657b", relief="flat", wrap="none",
                         font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 10),
                         padx=12, pady=10, undo=True)
        editor.pack(side="left", fill="both", expand=True, padx=(10, 0))
        status = tk.Label(window, text="Choose a Python file from the list.", bg="#101a28",
                          fg="#9eacbd", anchor="w", font=(self.font_family, 8))
        status.pack(fill="x", padx=18, pady=6)
        current = {"name": "", "source": ""}

        def save_changes(confirm=True):
            if not current["name"]:
                return False
            if confirm and not messagebox.askyesno("Save Python source", "Save changes to " + current["name"] + "?", parent=window):
                return False
            source = editor.get("1.0", "end-1c")
            try:
                core = self._load_cli_module()
                backup = core.save_source_file(current["name"], source + ("\n" if source and not source.endswith("\n") else ""))
            except SyntaxError as error:
                status.configure(text="Python syntax error on line {}: {}".format(error.lineno, error.msg), fg="#ff8d9b")
                messagebox.showerror("Syntax error", "Line {}: {}".format(error.lineno, error.msg), parent=window)
                return False
            except (OSError, ValueError, RuntimeError) as error:
                status.configure(text="Save failed: " + str(error), fg="#ff8d9b")
                messagebox.showerror("Save failed", str(error), parent=window)
                return False
            current["source"] = source
            editor.edit_modified(False)
            status.configure(text="Saved. Backup: " + os.path.relpath(backup, BASE_DIR), fg="#9eacbd")
            return True

        def can_leave_file():
            if not editor.edit_modified():
                return True
            answer = messagebox.askyesnocancel("Unsaved Python edits", "Save changes to " + current["name"] + " before continuing?", parent=window)
            if answer is None:
                return False
            if answer:
                return save_changes(confirm=False)
            editor.edit_modified(False)
            return True

        def load_selected(_event=None):
            selection = listing.curselection()
            if not selection:
                return
            if not can_leave_file():
                return
            name = files[selection[0]]
            path = os.path.join(BASE_DIR, name)
            try:
                with open(path, "r", encoding="utf-8") as file:
                    source = file.read()
            except (OSError, UnicodeError) as error:
                messagebox.showerror("Open Python source", str(error), parent=window)
                return
            current["name"], current["source"] = name, source
            editor.delete("1.0", "end")
            editor.insert("1.0", source)
            editor.edit_modified(False)
            status.configure(text="Loaded " + name + " · {} lines".format(source.count("\n") + 1), fg="#9eacbd")

        def close_editor():
            if can_leave_file():
                window.destroy()

        listing.bind("<<ListboxSelect>>", load_selected)
        listing.bind("<Double-1>", load_selected)
        buttons = tk.Frame(window, bg="#101a28")
        buttons.pack(fill="x", padx=18, pady=(4, 14))
        self.button(buttons, "SAVE WITH BACKUP", save_changes, accent=True).pack(side="right")
        window.protocol("WM_DELETE_WINDOW", close_editor)
        window.bind("<Control-s>", lambda _event: (save_changes(), "break")[1])
        if files:
            listing.selection_set(0)
            load_selected()

    def open_boot_log(self):
        window = self.make_window("Desktop startup log", 720, 460)
        view = tk.Text(window, bg="#0a111b", fg="#edf2f8", wrap="word",
                       font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 10))
        view.pack(fill="both", expand=True, padx=16, pady=12)

        def refresh():
            path = os.path.join(BASE_DIR, "CalculanatorOS_Files", "boot.log")
            try:
                from collections import deque
                with open(path, encoding="utf-8", errors="replace") as file:
                    contents = "".join(deque(file, maxlen=200))
            except OSError:
                contents = "No desktop startup log is available at " + path
            view.configure(state="normal")
            view.delete("1.0", "end")
            view.insert("1.0", contents)
            view.configure(state="disabled")
            view.see("end")

        self.button(window, "REFRESH", refresh).pack(anchor="e", padx=16, pady=(0, 12))
        refresh()

    def open_system_monitor(self):
        window = self.make_window("System Monitor", 760, 560)
        top = tk.Frame(window, bg="#101a28")
        top.pack(fill="x", padx=18, pady=(18, 8))
        tk.Label(top, text="LIVE HOST STATUS", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(side="left")
        output = tk.Text(window, bg="#0a111b", fg="#dce7f5", insertbackground="#dce7f5",
                         relief="flat", wrap="none", font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 10),
                         padx=14, pady=12)
        output.pack(fill="both", expand=True, padx=18, pady=8)
        refresh_job = {"id": None}

        def refresh():
            if not window.winfo_exists():
                return
            if refresh_job["id"] is not None:
                try:
                    window.after_cancel(refresh_job["id"])
                except tk.TclError:
                    pass
                refresh_job["id"] = None
            info = host_services.system_snapshot(BASE_DIR)
            text = [
                "CalculanatorOS / PC SYSTEM MONITOR",
                "=" * 54,
                "Host:          " + info["host"],
                "Operating OS:  " + info["os"],
                "Architecture:  " + info["architecture"],
                "Python:        " + info["python"],
                "CPU cores:     " + str(info["cpu_count"]),
                "Memory:        " + info["memory"],
                "Disk:          " + info["disk"],
                "Host uptime:   " + info["uptime"],
                "Battery:       " + info["battery"],
                "",
                "TOP HOST PROCESSES (read only)",
                "=" * 54,
                host_services.process_snapshot(18),
                "",
                "Refreshes every 5 seconds. No process controls are provided.",
            ]
            output.configure(state="normal")
            output.delete("1.0", "end")
            output.insert("1.0", "\n".join(text))
            output.configure(state="disabled")
            refresh_job["id"] = window.after(5000, refresh)

        self.button(top, "REFRESH NOW", refresh, accent=True).pack(side="right")
        refresh()

    def open_network(self):
        window = self.make_window("Network Control Center", 780, 520)
        header = tk.Frame(window, bg="#101a28")
        header.pack(fill="x", padx=18, pady=(18, 8))
        tk.Label(header, text="NETWORK CONTROL CENTER", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(side="left")
        output = tk.Text(window, bg="#0a111b", fg="#dce7f5", insertbackground="#dce7f5",
                         relief="flat", wrap="word", font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 9),
                         padx=12, pady=12)
        output.pack(fill="both", expand=True, padx=18, pady=8)
        status = tk.Label(window, text="Read-only status and scans use the host adapter. Pico GPIO is not available here.",
                          bg="#101a28", fg="#9eacbd", anchor="w", font=(self.font_family, 8))
        status.pack(fill="x", padx=18, pady=(0, 6))

        def show(title, provider):
            status.configure(text=title + " — collecting information…")
            def worker():
                try:
                    result = provider()
                except Exception as error:
                    result = "Could not read this information: " + type(error).__name__ + ": " + str(error)
                def display():
                    if not window.winfo_exists():
                        return
                    output.configure(state="normal")
                    output.delete("1.0", "end")
                    output.insert("1.0", title.upper() + "\n" + "=" * len(title) + "\n\n" + str(result))
                    output.configure(state="disabled")
                    status.configure(text="Updated " + datetime.datetime.now().strftime("%H:%M:%S"))
                try:
                    window.after(0, display)
                except tk.TclError:
                    pass
            threading.Thread(target=worker, daemon=True).start()

        buttons = tk.Frame(window, bg="#101a28")
        buttons.pack(fill="x", padx=14, pady=(0, 14))
        for label, title, provider in (
                ("HOST NETWORK", "Network interfaces", host_services.network_snapshot),
                ("WI-FI STATUS", "Wi-Fi adapter", host_services.wifi_snapshot),
                ("WI-FI SCAN", "Nearby Wi-Fi networks", host_services.wifi_scan),
                ("BT STATUS", "Bluetooth adapter", host_services.bluetooth_snapshot),
                ("BT SCAN", "Bluetooth LE devices", host_services.bluetooth_scan)):
            self.button(buttons, label, lambda t=title, p=provider: show(t, p), accent=(label == "WI-FI STATUS")).pack(side="left", padx=4)
        self.button(buttons, "OPEN OS SETTINGS", self.open_network_settings).pack(side="right", padx=4)
        show("Network interfaces", host_services.network_snapshot)

    def open_network_settings(self):
        try:
            if os.name == "nt":
                os.startfile("ms-settings:network-wifi")
                return
            for name, arguments in (("nm-connection-editor", []),
                                    ("gnome-control-center", ["network"])):
                executable = shutil.which(name)
                if executable:
                    subprocess.Popen([executable] + arguments, start_new_session=True)
                    return
            messagebox.showinfo("Network settings", "No graphical network settings app is installed. Use the host system's network menu or the WIFI command.", parent=self.root)
        except OSError as error:
            messagebox.showerror("Network settings", str(error), parent=self.root)

    def open_calendar(self):
        window = self.make_window("Calendar", 380, 380)
        selected = {"year": datetime.date.today().year, "month": datetime.date.today().month}
        heading = tk.Label(window, bg="#101a28", fg=self.palette["accent"],
                           font=(self.font_family, 15, "bold"))
        heading.pack(pady=(22, 10))
        view = tk.Label(window, bg="#101a28", fg="#e7edf5", justify="left",
                        font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 11),
                        padx=18, pady=12)
        view.pack(expand=True)

        def refresh():
            heading.configure(text="{}  {}".format(calendar_module.month_name[selected["month"]], selected["year"]))
            view.configure(text=calendar_module.month(selected["year"], selected["month"]))

        def move(amount):
            month = selected["month"] + amount
            if month < 1:
                selected["year"] -= 1
                month = 12
            elif month > 12:
                selected["year"] += 1
                month = 1
            selected["month"] = month
            refresh()

        row = tk.Frame(window, bg="#101a28")
        row.pack(fill="x", padx=28, pady=(0, 20))
        self.button(row, "← PREVIOUS", lambda: move(-1)).pack(side="left")
        self.button(row, "TODAY", lambda: (selected.update(year=datetime.date.today().year,
                                                            month=datetime.date.today().month), refresh())).pack(side="left", padx=8)
        self.button(row, "NEXT →", lambda: move(1)).pack(side="right")
        refresh()

    def open_instruments(self):
        window = self.make_window("Instrument Panel", 560, 390)
        tk.Label(window, text="INSTRUMENT PANEL", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 12, "bold")).pack(anchor="w", padx=22, pady=(22, 12))
        info = host_services.system_snapshot(BASE_DIR)
        rows = ("Host: " + info["host"], "CPU cores: " + str(info["cpu_count"]),
                "Memory: " + info["memory"], "System uptime: " + info["uptime"],
                "Battery: " + info["battery"], "\nGPIO LED: NOT AVAILABLE ON PC",
                "Temperature sensor: NOT AVAILABLE ON PC")
        tk.Label(window, text="\n".join(rows), bg="#101a28", fg="#dce7f5", justify="left",
                 font=("Consolas" if os.name == "nt" else "DejaVu Sans Mono", 10)).pack(anchor="w", padx=24, pady=8)
        tk.Label(window, text="PC mode reads host statistics. Real LED and RP2350 chip temperature are available only on Pico firmware.",
                 bg="#101a28", fg="#9eacbd", justify="left", wraplength=500,
                 font=(self.font_family, 9)).pack(anchor="w", padx=24, pady=14)

    def open_terminal(self):
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            try:
                env = os.environ.copy()
                env["CALCULANATOROS_FROM_DESKTOP"] = "1"
                subprocess.Popen([sys.executable, CLI_PATH], cwd=BASE_DIR, creationflags=flags, env=env)
            except OSError as error:
                messagebox.showerror("Terminal", "Could not open the OS shell:\n" + str(error), parent=self.root)
            return
        terminal = shutil.which("xterm") or shutil.which("x-terminal-emulator")
        if not terminal:
            messagebox.showinfo("Terminal", "No terminal window app is installed. Use the current text console.", parent=self.root)
            return
        width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        columns = max(40, min(170, (width - 48) // 9))
        rows = max(12, min(55, (height - 110) // 18))
        command = [terminal, "-geometry", f"{columns}x{rows}+24+70", "-fa", "DejaVu Sans Mono",
                   "-fs", "11", "-bg", "#07121d", "-fg", self.palette["accent"],
                   "-T", "CalculanatorOS Terminal", "-e", sys.executable, CLI_PATH]
        try:
            env = os.environ.copy()
            env["CALCULANATOROS_FROM_DESKTOP"] = "1"
            subprocess.Popen(command, cwd=BASE_DIR, start_new_session=True, env=env)
        except OSError as error:
            messagebox.showerror("Terminal", "Could not open a terminal window:\n" + str(error), parent=self.root)

    def _load_cli_calculator(self):
        return self._load_cli_module().calculate

    def _load_cli_module(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("calculanator_cli", CLI_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError("The CalculanatorOS command file could not be loaded.")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def open_calculator(self):
        window = self.make_window("Calculator", 560, 480)
        tk.Label(window, text="CALCULATOR", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(anchor="w", padx=22, pady=(20, 8))
        expression = tk.StringVar()
        entry = tk.Entry(window, textvariable=expression, bg="#0a111b", fg="#f6f8fb",
                         insertbackground="#f6f8fb", relief="flat", font=(self.font_family, 18))
        entry.pack(fill="x", padx=22, ipady=12)
        result = tk.Label(window, text="Enter an expression such as 2*(3+4)", bg="#101a28",
                          fg="#c0ccda", font=(self.font_family, 11))
        result.pack(anchor="w", padx=22, pady=16)

        history = []

        def calculate(_event=None):
            try:
                value = self._load_cli_calculator()(expression.get())
                history.append((expression.get(), value))
                result.configure(text="= " + str(value))
            except Exception as error:
                result.configure(text="Check the expression: " + str(error))
            return "break"

        keypad = tk.Frame(window, bg="#101a28")
        keypad.pack(fill="both", expand=True, padx=22, pady=8)
        for index, key in enumerate(("7", "8", "9", "/", "(", ")", "4", "5", "6", "*",
                                     "sqrt(", "pi", "1", "2", "3", "-", "^", "C",
                                     "0", ".", "+", "=", "sin(", "cos(")):
            def press(value=key):
                if value == "=":
                    calculate()
                elif value == "C":
                    expression.set("")
                else:
                    entry.insert(tk.INSERT, value)
                    entry.focus_set()
            self.button(keypad, key, press, accent=key == "=").grid(
                row=index // 6, column=index % 6, sticky="nsew", padx=2, pady=2)
        for column in range(6):
            keypad.columnconfigure(column, weight=1)
        self.button(window, "HISTORY", lambda: messagebox.showinfo(
            "Calculator history", "\n".join(f"{e} = {v}" for e, v in history[-20:]) or "No results yet.",
            parent=window)).pack(anchor="e", padx=22, pady=4)
        entry.bind("<Return>", calculate)
        entry.focus_set()

    def open_electronics(self):
        electronics = Electronics
        window = self.make_window("Electronics calculator", 560, 420)
        choices = {
            "Ohm's law": (electronics.ohms_law, ("Voltage (V)", "Current (A)"), "Ω"),
            "Voltage divider": (electronics.voltage_divider, ("Voltage (V)", "R1 (Ω)", "R2 (Ω)"), "V"),
            "LED resistor": (electronics.led_resistor, ("Supply (V)", "Forward voltage (V)", "Current (A)"), "Ω"),
            "RC time": (electronics.rc_time, ("Resistance (Ω)", "Capacitance (F)"), "s"),
            "Resistor colors": (electronics.resistor_bands, ("First digit", "Second digit", "Multiplier", "Tolerance"), "Ω"),
        }
        selected = tk.StringVar(value="Ohm's law")
        tk.OptionMenu(window, selected, *choices).pack(anchor="w", padx=22, pady=12)
        fields = tk.Frame(window, bg="#101a28")
        fields.pack(fill="x", padx=22)
        result = tk.Label(window, bg="#101a28", fg=self.palette["accent"], font=(self.font_family, 13))
        result.pack(anchor="w", padx=22, pady=12)
        entries = []

        def refresh(*_args):
            for child in fields.winfo_children():
                child.destroy()
            entries.clear()
            defaults = ("brown", "black", "red", "gold") if selected.get() == "Resistor colors" else ()
            for index, label in enumerate(choices[selected.get()][1]):
                tk.Label(fields, text=label, bg="#101a28", fg="#dce7f5").pack(anchor="w")
                entry = tk.Entry(fields)
                entry.insert(0, defaults[index] if defaults else "1")
                entry.pack(fill="x", pady=3)
                entries.append(entry)
            result.configure(text="")

        def compute():
            function, _labels, unit = choices[selected.get()]
            try:
                result.configure(text=f"{function(*(entry.get() for entry in entries)):.6g} {unit}")
            except (ValueError, OverflowError) as error:
                result.configure(text=str(error))

        selected.trace_add("write", refresh)
        refresh()
        self.button(window, "CALCULATE", compute, accent=True).pack(anchor="e", padx=22, pady=8)

    def open_notes(self):
        window = self.make_window("Notes", 720, 520)
        tk.Label(window, text="YOUR NOTES", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(anchor="w", padx=20, pady=(18, 8))
        text = tk.Text(window, bg="#0a111b", fg="#edf2f8", insertbackground="#edf2f8",
                       relief="flat", wrap="word", font=(self.font_family, 11), padx=12, pady=12)
        text.pack(fill="both", expand=True, padx=20, pady=8)
        original = ""
        try:
            with open(NOTES_PATH, "r", encoding="utf-8") as file:
                original = file.read()
                text.insert("1.0", original)
        except FileNotFoundError:
            pass
        except OSError as error:
            messagebox.showwarning("Notes", "Could not read notes:\n" + str(error), parent=window)

        def save_notes():
            nonlocal original
            os.makedirs(os.path.dirname(NOTES_PATH), exist_ok=True)
            try:
                try:
                    with open(NOTES_PATH, "r", encoding="utf-8") as file:
                        current = file.read()
                except FileNotFoundError:
                    current = ""
                edited = text.get("1.0", "end-1c")
                if current != original:
                    if current.startswith(original):
                        edited += current[len(original):]
                    elif not messagebox.askyesno("Notes changed", "Notes changed elsewhere. Replace them with this version?", parent=window):
                        return
                with open(NOTES_PATH, "w", encoding="utf-8") as file:
                    file.write(edited)
                original = edited
                text.delete("1.0", "end")
                text.insert("1.0", edited)
                messagebox.showinfo("Notes", "Notes saved in CalculanatorOS_Files.", parent=window)
            except OSError as error:
                messagebox.showerror("Notes", "Could not save notes:\n" + str(error), parent=window)

        self.button(window, "SAVE NOTES", save_notes, accent=True).pack(anchor="e", padx=20, pady=(4, 16))

        def close_notes():
            if text.get("1.0", "end-1c") != original:
                answer = messagebox.askyesnocancel("Notes", "Save changes before closing?", parent=window)
                if answer is None:
                    return
                if answer:
                    save_notes()
                    if text.get("1.0", "end-1c") != original:
                        return
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", close_notes)

    def open_settings(self):
        window = self.make_window("Desktop settings", 560, 440)
        tk.Label(window, text="MAKE IT YOURS", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(anchor="w", padx=22, pady=(20, 12))
        tk.Label(window, text=f"Detected screen: {self.root.winfo_screenwidth()} × {self.root.winfo_screenheight()}",
                 bg="#101a28", fg="#dce5ef", font=(self.font_family, 10)).pack(anchor="w", padx=22, pady=4)
        tk.Label(window, text="The desktop and terminal window size adapt to this display.",
                 bg="#101a28", fg="#9eacbd", font=(self.font_family, 9)).pack(anchor="w", padx=22, pady=(0, 18))

        tk.Label(window, text="STARTUP AFTER SIGN-IN  ·  applies the next time the shell starts",
                 bg="#101a28", fg="#dce5ef", font=(self.font_family, 9, "bold")).pack(anchor="w", padx=22, pady=(0, 6))
        startup_row = tk.Frame(window, bg="#101a28")
        startup_row.pack(fill="x", padx=22, pady=(0, 14))
        startup_buttons = {}

        def choose_startup(selected):
            self.set_startup(selected)
            for option, button in startup_buttons.items():
                active = self.settings["startup"] == option
                button.configure(bg=self.palette["accent"] if active else "#1b293a",
                                 fg="#07111d" if active else "#e8eef6")

        for value, label in (("desktop", "Desktop"), ("menu", "App menu"), ("shell", "Terminal")):
            button = self.button(startup_row, label, lambda selected=value: choose_startup(selected),
                                 accent=(self.settings["startup"] == value))
            startup_buttons[value] = button
            button.pack(side="left", padx=(0, 8))

        theme_var = tk.StringVar(value=self.theme)
        tk.Label(window, text="COLOR THEME", bg="#101a28", fg="#dce5ef",
                 font=(self.font_family, 9, "bold")).pack(anchor="w", padx=22, pady=(2, 6))
        theme_row = tk.Frame(window, bg="#101a28")
        theme_row.pack(fill="x", padx=22)
        for theme in PALETTES:
            self.button(theme_row, theme.title(), lambda chosen=theme: self.set_theme(chosen, theme_var),
                        accent=(theme == self.theme)).pack(side="left", padx=(0, 8))

        tk.Label(window, text="WALLPAPER IMAGE", bg="#101a28", fg="#dce5ef",
                 font=(self.font_family, 9, "bold")).pack(anchor="w", padx=22, pady=(22, 6))
        wallpaper_label = tk.Label(window, text=self._wallpaper_label(), bg="#101a28", fg="#9eacbd",
                                   font=(self.font_family, 9), anchor="w")
        wallpaper_label.pack(fill="x", padx=22, pady=(0, 10))

        def choose_wallpaper():
            path = filedialog.askopenfilename(parent=window, title="Choose a desktop wallpaper",
                                              filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
                                                         ("All files", "*.*")])
            if not path:
                return
            try:
                if os.path.getsize(path) > 32 * 1024 * 1024:
                    raise ValueError("Choose an image smaller than 32 MB.")
                try:
                    from PIL import Image
                    with Image.open(path) as image:
                        if image.width * image.height > 40_000_000:
                            raise ValueError("The image dimensions are too large for a wallpaper.")
                        image.verify()
                except ImportError:
                    if os.path.splitext(path)[1].lower() not in (".png", ".gif"):
                        raise ValueError("This Python install needs Pillow for JPG, BMP, or WEBP wallpapers. Use PNG or GIF here.")
                    preview = tk.PhotoImage(file=path)
                    del preview
                previous = self.settings.get("wallpaper", "")
                self.settings["wallpaper"] = os.path.abspath(path)
                try:
                    save_settings(self.settings, ("wallpaper",))
                except OSError:
                    self.settings["wallpaper"] = previous
                    raise
                wallpaper_label.configure(text=self._wallpaper_label())
                self.draw()
            except Exception as error:
                messagebox.showerror("Wallpaper", str(error), parent=window)

        def reset_wallpaper():
            previous = self.settings.get("wallpaper", "")
            self.settings["wallpaper"] = ""
            try:
                save_settings(self.settings, ("wallpaper",))
                wallpaper_label.configure(text="CalculanatorOS default wallpaper")
                self.draw()
            except OSError as error:
                self.settings["wallpaper"] = previous
                messagebox.showerror("Wallpaper", "Could not save settings:\n" + str(error), parent=window)

        row = tk.Frame(window, bg="#101a28")
        row.pack(fill="x", padx=22)
        self.button(row, "CHOOSE IMAGE", choose_wallpaper, accent=True).pack(side="left", padx=(0, 8))
        self.button(row, "RESET", reset_wallpaper).pack(side="left")
        tk.Label(window, text="Supported: PNG, JPG, GIF, BMP, WEBP. Press Esc or F11 to leave full screen.",
                 bg="#101a28", fg="#9eacbd", font=(self.font_family, 8)).pack(anchor="w", padx=22, pady=(20, 12))

    def open_power_menu(self):
        window = self.make_window("Power", 360, 255)
        tk.Label(window, text="POWER OPTIONS", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 11, "bold")).pack(anchor="w", padx=22, pady=(20, 14))
        self.button(window, "SHUT DOWN", lambda: self.power_action("SHUTDOWN"), accent=True).pack(
            fill="x", padx=22, pady=5)
        self.button(window, "RESTART", lambda: self.power_action("REBOOT")).pack(fill="x", padx=22, pady=5)
        self.button(window, "RETURN TO SHELL", self.close_desktop).pack(fill="x", padx=22, pady=5)

    def power_action(self, action):
        label = "shut down" if action == "SHUTDOWN" else "restart"
        if not messagebox.askyesno("Confirm power action", f"Do you want to {label} this computer?", parent=self.root):
            return
        if os.name == "nt":
            command = [shutil.which("shutdown.exe") or "shutdown.exe",
                       "/s" if action == "SHUTDOWN" else "/r", "/t", "0"]
        else:
            sudo = shutil.which("sudo")
            if not sudo:
                messagebox.showerror("Power action", "sudo is not installed. Use the command shell.", parent=self.root)
                return
            command = [sudo, "-n", "systemctl", "poweroff" if action == "SHUTDOWN" else "reboot"]
        try:
            result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=20)
            if result.returncode:
                messagebox.showinfo("Power action", "The system needs administrator confirmation. Open Terminal and use CALC SUDO " + action + ".", parent=self.root)
        except (OSError, subprocess.TimeoutExpired) as error:
            messagebox.showerror("Power action", "Could not start the power action:\n" + str(error), parent=self.root)

    def _wallpaper_label(self):
        path = self.settings.get("wallpaper") or ""
        return os.path.basename(path) if path else "CalculanatorOS default wallpaper"

    def set_theme(self, theme, variable=None):
        previous = self.theme
        self.theme = theme
        self.settings["theme"] = theme
        self.palette = PALETTES[theme]
        try:
            save_settings(self.settings, ("theme",))
        except OSError as error:
            self.theme = previous
            self.settings["theme"] = previous
            self.palette = PALETTES[previous]
            self.draw()
            messagebox.showerror("Settings", "Could not save the theme:\n" + str(error), parent=self.root)
            return
        if variable is not None:
            variable.set(theme)
        self.root.configure(bg=self.palette["top"])
        self.draw()

    def set_startup(self, mode):
        if mode not in ("shell", "menu", "desktop"):
            return
        previous = self.settings.get("startup", "desktop")
        self.settings["startup"] = mode
        try:
            save_settings(self.settings, ("startup",))
            messagebox.showinfo("Startup", "Startup view set to " + mode.title() + ". It applies after the next sign-in.", parent=self.root)
        except OSError as error:
            self.settings["startup"] = previous
            messagebox.showerror("Startup", "Could not save this setting:\n" + str(error), parent=self.root)

    def open_security_center(self):
        window = self.make_window("Security Center", 540, 370)
        tk.Label(window, text="SECURITY CENTER", bg="#101a28", fg=self.palette["accent"],
                 font=(self.font_family, 12, "bold")).pack(anchor="w", padx=22, pady=(22, 14))
        username = self.settings.get("username") or "(local account not loaded)"
        details = (
            "Signed-in CalculanatorOS account: " + username + "\n\n"
            "The app password is stored as a salted PBKDF2-HMAC-SHA256 hash.\n"
            "Changing it does not change your Windows or Debian user password.\n"
            "Downloads are saved as files and are never started automatically."
        )
        tk.Label(window, text=details, bg="#101a28", fg="#dce7f5", justify="left",
                 wraplength=490, font=(self.font_family, 10)).pack(anchor="w", padx=24, pady=8)
        status = tk.Label(window, text="Passwords are requested only in masked dialogs and are not written to settings.",
                          bg="#101a28", fg="#9eacbd", justify="left", wraplength=490,
                          font=(self.font_family, 8))
        status.pack(anchor="w", padx=24, pady=(8, 16))

        def change_app_password():
            try:
                core = self._load_cli_module()
                with open(core.ACCOUNT_FILE, "r", encoding="utf-8") as file:
                    account = json.load(file)
                if not isinstance(account, dict):
                    raise ValueError("The saved account record is invalid.")
                saved_user = account.get("username")
                salt = bytes.fromhex(account["salt"])
                stored_hash = account["password_hash"]
                iterations = account.get("iterations", core.LEGACY_PBKDF2_ITERATIONS)
                if (not isinstance(saved_user, str) or len(salt) != 16
                        or not isinstance(stored_hash, str) or len(stored_hash) != 64
                        or not core.re.fullmatch(r"[0-9a-fA-F]{64}", stored_hash)
                        or iterations not in (core.LEGACY_PBKDF2_ITERATIONS, core.PBKDF2_ITERATIONS)):
                    raise ValueError("The saved account record is invalid.")
                if username != "(local account not loaded)" and not hmac.compare_digest(
                        saved_user.casefold(), username.casefold()):
                    raise ValueError("The signed-in name does not match the saved account.")
            except (OSError, ValueError, TypeError, KeyError) as error:
                messagebox.showerror("Change app password", str(error), parent=window)
                return
            current_password = simpledialog.askstring("Change app password", "Current app password:",
                                                      show="*", parent=window)
            if current_password is None:
                return
            candidate = core.password_hash(current_password, salt, iterations)
            if not hmac.compare_digest(candidate, stored_hash):
                messagebox.showerror("Change app password", "The current password is incorrect.", parent=window)
                return
            new_password = simpledialog.askstring("Change app password", "New password (8–1024 characters):",
                                                  show="*", parent=window)
            if new_password is None:
                return
            confirmation = simpledialog.askstring("Change app password", "Confirm new password:",
                                                  show="*", parent=window)
            if confirmation is None:
                return
            if not 8 <= len(new_password) <= 1024:
                messagebox.showerror("Change app password", "Use 8–1024 characters.", parent=window)
                return
            if new_password != confirmation:
                messagebox.showerror("Change app password", "The passwords do not match.", parent=window)
                return
            new_salt = secrets.token_bytes(16)
            account.update({
                "salt": new_salt.hex(),
                "password_hash": core.password_hash(new_password, new_salt, core.PBKDF2_ITERATIONS),
                "iterations": core.PBKDF2_ITERATIONS,
            })
            try:
                core.save_account(account, core.ACCOUNT_FILE)
            except OSError as error:
                messagebox.showerror("Change app password", "Could not save the new password:\n" + str(error), parent=window)
                return
            status.configure(text="CalculanatorOS app password changed successfully.", fg="#52e0a1")
            messagebox.showinfo("Change app password", "Password changed. It does not affect the host OS account.", parent=window)

        self.button(window, "CHANGE APP PASSWORD", change_app_password, accent=True).pack(anchor="e", padx=22, pady=14)

    def make_window(self, title, width, height):
        window = tk.Toplevel(self.root)
        window.title("CalculanatorOS — " + title)
        window.configure(bg="#101a28")
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        width = max(320, min(width, int(screen_width * 0.90)))
        height = max(240, min(height, int(screen_height * 0.88)))
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height) // 2)
        window.geometry(f"{width}x{height}+{x}+{y}")
        window.transient(self.root)
        window.lift()
        return window

    def button(self, parent, text, command, accent=False):
        background = self.palette["accent"] if accent else "#1b293a"
        foreground = "#07111d" if accent else "#e8eef6"
        return tk.Button(parent, text=text, command=command, bg=background, fg=foreground,
                         activebackground="#31516a", activeforeground="#ffffff", relief="flat",
                         bd=0, padx=14, pady=9, cursor="hand2", font=(self.font_family, 9, "bold"))

    def toggle_fullscreen(self, _event=None):
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)
        if not self.fullscreen:
            width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            self.root.geometry(f"{int(width * 0.88)}x{int(height * 0.84)}+40+40")
        self.schedule_draw()
        return "break"

    def close_desktop(self):
        if messagebox.askyesno("Close desktop", "Close the desktop and return to the command shell?", parent=self.root):
            self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
