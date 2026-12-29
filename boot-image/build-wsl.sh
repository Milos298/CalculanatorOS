#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
    echo "Run this script as root inside Debian WSL." >&2
    exit 1
fi
for tool in lb grep-dctrl rsvg-convert mksquashfs xorriso grub-mkimage; do
    command -v "$tool" >/dev/null || {
        echo "Missing WSL build tool: $tool. See boot-image/README.md." >&2
        exit 1
    }
done
source_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
stage=$(mktemp -d /var/tmp/calculanator-wsl-XXXXXX)
echo "Build directory: $stage"
cp "$source_dir"/{CalculanatorOS.py,CalculanatorOS_Desktop.py,host_services.py,workspace_files.py} "$stage/"
cp -r "$source_dir/boot-image" "$stage/"
cd "$stage"
sed -i 's/\r$//' boot-image/*.sh
CALCULANATOR_WSL=1 bash boot-image/build-iso.sh
mkdir -p "$source_dir/dist"
iso_name="CalculanatorOS-WSL-$(date -u +%Y%m%d-%H%M%S).iso"
cp dist/CalculanatorOS-live-amd64.iso "$source_dir/dist/$iso_name"
cd "$source_dir/dist"
sha256sum "$iso_name" > "$iso_name.sha256"
echo "ISO copied to $source_dir/dist/$iso_name"
