#!/usr/bin/env bash
set -euo pipefail

# Create a new standalone image file. Existing paths are never overwritten.
if [[ $# -ne 1 || "$1" != *.img ]]; then
    echo "Usage: bash create-persistence.sh NEW_FILE.img" >&2
    exit 1
fi
output="$1"
if [[ -e "$output" ]]; then
    echo "Output already exists: $output" >&2
    exit 1
fi
command -v mkfs.ext4 >/dev/null || { echo "Install e2fsprogs first." >&2; exit 1; }
seed=$(mktemp -d)
trap 'rm -rf "$seed"' EXIT
printf '/ union\n' > "$seed/persistence.conf"
(
    set -o noclobber
    : > "$output"
)
truncate -s 2G "$output"
mkfs.ext4 -q -F -L persistence -d "$seed" "$output"
echo "Created $output. Convert it to a VirtualBox disk and attach it to the VM."
