"""Bounded file operations for the user's CalculanatorOS data folder."""
import os
import tempfile


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USER_ROOT = os.path.join(BASE_DIR, "CalculanatorOS_Files")
MAX_TEXT_BYTES = 2 * 1024 * 1024


def resolve(relative_path=""):
    """Resolve a relative path without following symlinks outside the data root."""
    if not isinstance(relative_path, str):
        raise ValueError("File path must be text.")
    raw = relative_path.strip().strip('"').strip("'").replace("\\", os.sep).replace("/", os.sep)
    if os.path.isabs(raw) or (len(raw) > 1 and raw[1] == ":"):
        raise ValueError("Use a relative path inside CalculanatorOS_Files.")
    root = os.path.realpath(USER_ROOT)
    current = root
    parts = [part for part in raw.split(os.sep) if part not in ("", ".")]
    for part in parts:
        if part == "..":
            raise ValueError("Parent-folder paths are not allowed.")
        current = os.path.join(current, part)
        if os.path.islink(current):
            raise ValueError("Symbolic links are not opened by the file manager.")
    candidate = os.path.abspath(current)
    try:
        inside = os.path.commonpath((root, candidate)) == root
    except ValueError:
        inside = False
    if not inside:
        raise ValueError("Path must stay inside CalculanatorOS_Files.")
    return candidate


def list_directory(relative_path=""):
    folder = resolve(relative_path)
    os.makedirs(folder, exist_ok=True)
    rows = []
    for name in sorted(os.listdir(folder), key=str.casefold):
        target = os.path.join(folder, name)
        if os.path.islink(target):
            rows.append((name, "link (not opened)"))
        elif os.path.isdir(target):
            rows.append((name, "folder"))
        elif os.path.isfile(target):
            rows.append((name, "file", os.path.getsize(target)))
        else:
            rows.append((name, "other"))
    return rows


def read_text(relative_path):
    path = resolve(relative_path)
    if not os.path.isfile(path):
        raise FileNotFoundError("Choose an existing text file.")
    if os.path.getsize(path) > MAX_TEXT_BYTES:
        raise ValueError("Text files are limited to 2 MiB in the built-in viewer.")
    with open(path, "r", encoding="utf-8") as file:
        return file.read()


def write_text(relative_path, text):
    path = resolve(relative_path)
    if not os.path.basename(path):
        raise ValueError("Choose a file name.")
    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        raise FileNotFoundError("Create the parent folder first.")
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise ValueError("Text files are limited to 2 MiB.")
    if os.path.isdir(path):
        raise IsADirectoryError("Choose a file, not a folder.")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n",
                                         dir=parent, prefix=".calculanator-write-",
                                         suffix=".tmp", delete=False) as file:
            temp_path = file.name
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
    return path


def make_directory(relative_path):
    path = resolve(relative_path)
    os.makedirs(path, exist_ok=False)
    return path


def create_file(relative_path):
    path = resolve(relative_path)
    if os.path.isdir(path):
        raise IsADirectoryError("A folder already exists with that name.")
    with open(path, "x", encoding="utf-8"):
        pass
    return path


def delete_file(relative_path):
    path = resolve(relative_path)
    if not os.path.isfile(path):
        raise FileNotFoundError("Only existing regular files can be deleted here.")
    os.remove(path)
    return path
