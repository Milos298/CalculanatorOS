"""Create a clean source ZIP and checksum manifest for a CalculanatorOS PC release."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/Milos298/CalculanatorOS/releases/latest/download"
PC_COMPONENTS = (
    "CalculanatorOS.py", "CalculanatorOS_Desktop.py", "host_services.py", "workspace_files.py",
)
EXCLUDED_PARTS = {
    ".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".build-live-image",
    "dist", "CalculanatorOS_Files", ".venv", "venv", "node_modules",
}


def project_version():
    values = {}
    tree = ast.parse((ROOT / "CalculanatorOS.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in ("VERSION", "BUILD"):
                values[target.id] = ast.literal_eval(node.value)
    version, build = values.get("VERSION"), values.get("BUILD")
    if not isinstance(version, str) or not isinstance(build, str):
        raise ValueError("CalculanatorOS.py must define literal VERSION and BUILD values.")
    return version, build


def sha256_and_size(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(65536), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def sync_release_assets():
    assets = ROOT / "release-assets"
    assets.mkdir(exist_ok=True)
    files = []
    for name in PC_COMPONENTS:
        source = ROOT / name
        if not source.is_file():
            raise FileNotFoundError("Missing PC component: " + name)
        destination = assets / name
        destination.write_bytes(source.read_bytes())
        digest, size = sha256_and_size(destination)
        files.append({
            "name": name,
            "url": REPOSITORY + "/" + name,
            "sha256": digest,
            "size": size,
        })
    primary = next(item for item in files if item["name"] == "CalculanatorOS.py")
    version, build = project_version()
    manifest = {
        "platform": "desktop", "version": version, "build": build,
        "url": primary["url"], "sha256": primary["sha256"], "size": primary["size"],
        "files": files,
    }
    manifest_path = assets / "calculanatoros-update.json"
    temporary = manifest_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, manifest_path)
    return version


def package_source(version):
    output = ROOT / "CalculanatorOS-{}-SOURCE.zip".format(version.replace(" ", "-"))
    try:
        result = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"],
                                cwd=ROOT, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("Run this packager inside the Git repository.") from error
    paths = [entry.decode("utf-8") for entry in result.stdout.split(b"\0") if entry]
    excluded_names = {output.name, "CalculanatorOS_users.json", "CalculanatorOS_settings.json"}
    temporary = output.with_suffix(".zip.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
            for relative in sorted(paths):
                candidate = ROOT / relative
                if (not candidate.is_file() or candidate.is_symlink() or candidate.name in excluded_names
                        or any(part in EXCLUDED_PARTS for part in candidate.parts)
                        or candidate.suffix.lower() in (".pyc", ".pyo", ".iso", ".bak", ".tmp", ".zip")):
                    continue
                archive.write(candidate, arcname="CalculanatorOS/" + relative.replace("\\", "/"))
        os.replace(temporary, output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return output


def main():
    version = sync_release_assets()
    package = package_source(version)
    print("Prepared release assets in:", ROOT / "release-assets")
    print("Prepared source package:", package)
    print("Upload the four PC component files and calculanatoros-update.json as individual GitHub Release assets.")
    print("Upload the source ZIP separately. Attach the Debian Live ISO and its .sha256 file when available.")


if __name__ == "__main__":
    main()
