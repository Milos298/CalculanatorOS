#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run this builder with sudo: sudo bash ./boot-image/build-iso.sh" >&2
    exit 1
fi

PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${PACKAGE_DIR}/.build-live-image"
CONFIG_DIR="${BUILD_DIR}/config"

command -v lb >/dev/null || {
    echo "Missing live-build. On Debian/Ubuntu install: live-build debootstrap debian-archive-keyring xorriso squashfs-tools" >&2
    exit 1
}

APP_SOURCE="${PACKAGE_DIR}/desktop/CalculanatorOS.py"
if [[ ! -f "${APP_SOURCE}" ]]; then
    APP_SOURCE="${PACKAGE_DIR}/CalculanatorOS.py"
fi
if [[ ! -f "${APP_SOURCE}" ]]; then
    echo "Could not find desktop/CalculanatorOS.py or CalculanatorOS.py in the repository root." >&2
    exit 1
fi

if [[ -n "${CALCULANATOR_CACHE_DIR:-}" ]]; then
    cache_path=$(realpath -m "$CALCULANATOR_CACHE_DIR")
    build_path=$(realpath -m "$BUILD_DIR")
    if [[ "$cache_path" == "$build_path" || "$cache_path" == "$build_path/"* ]]; then
        echo "The reusable cache must be outside the build directory." >&2
        exit 1
    fi
fi
rm -rf "${BUILD_DIR}"
if [[ -n "${CALCULANATOR_CACHE_DIR:-}" ]]; then
    if [[ ! -d "$CALCULANATOR_CACHE_DIR" ]]; then
        echo "Build cache directory does not exist: $CALCULANATOR_CACHE_DIR" >&2
        exit 1
    fi
    mkdir -p "$BUILD_DIR"
    cp -a "$CALCULANATOR_CACHE_DIR" "$BUILD_DIR/cache"
fi
mkdir -p \
    "${CONFIG_DIR}/archives" \
    "${CONFIG_DIR}/package-lists" \
    "${CONFIG_DIR}/includes.chroot/etc/skel" \
    "${CONFIG_DIR}/includes.chroot/etc/systemd/system/getty@tty1.service.d"

# Ubuntu's packaged live-build still generates Debian's pre-Trixie security
# suite name. Disable that generated entry and add Debian's current suite name.
printf '%s\n' \
    "deb http://security.debian.org/debian-security trixie-security main contrib non-free-firmware" \
    > "${CONFIG_DIR}/archives/calculanatoros-security.list.chroot"
cp "${CONFIG_DIR}/archives/calculanatoros-security.list.chroot" \
    "${CONFIG_DIR}/archives/calculanatoros-security.list.binary"

cp "${APP_SOURCE}" \
    "${CONFIG_DIR}/includes.chroot/etc/skel/CalculanatorOS.py"
DESKTOP_SOURCE="${PACKAGE_DIR}/CalculanatorOS_Desktop.py"
if [[ ! -f "${DESKTOP_SOURCE}" ]]; then
    echo "Could not find CalculanatorOS_Desktop.py in the repository root." >&2
    exit 1
fi
cp "${DESKTOP_SOURCE}" \
    "${CONFIG_DIR}/includes.chroot/etc/skel/CalculanatorOS_Desktop.py"
for MODULE_SOURCE in host_services.py workspace_files.py; do
    if [[ ! -f "${PACKAGE_DIR}/${MODULE_SOURCE}" ]]; then
        echo "Could not find required PC module: ${MODULE_SOURCE}" >&2
        exit 1
    fi
    cp "${PACKAGE_DIR}/${MODULE_SOURCE}" \
        "${CONFIG_DIR}/includes.chroot/etc/skel/${MODULE_SOURCE}"
done
mkdir -p "${CONFIG_DIR}/includes.chroot/usr/local/bin"
cp "${PACKAGE_DIR}/boot-image/start-desktop.sh" \
    "${CONFIG_DIR}/includes.chroot/usr/local/bin/calculanatoros-desktop"
chmod 0755 "${CONFIG_DIR}/includes.chroot/usr/local/bin/calculanatoros-desktop"
cp "${PACKAGE_DIR}/boot-image/.bash_profile" \
    "${CONFIG_DIR}/includes.chroot/etc/skel/.bash_profile"
cp "${PACKAGE_DIR}/boot-image/autologin.conf" \
    "${CONFIG_DIR}/includes.chroot/etc/systemd/system/getty@tty1.service.d/autologin.conf"
cp "${PACKAGE_DIR}/boot-image/calculanatoros.list.chroot" \
    "${CONFIG_DIR}/package-lists/calculanatoros.list.chroot"

# Windows checkouts may use CRLF, which live-build treats as part of package names.
sed -i 's/\r$//' \
    "${CONFIG_DIR}/package-lists/calculanatoros.list.chroot" \
    "${CONFIG_DIR}/includes.chroot/usr/local/bin/calculanatoros-desktop" \
    "${CONFIG_DIR}/includes.chroot/etc/skel/.bash_profile" \
    "${CONFIG_DIR}/includes.chroot/etc/systemd/system/getty@tty1.service.d/autologin.conf"

cd "${BUILD_DIR}"
build_options=()
if [[ "${CALCULANATOR_WSL:-0}" == 1 ]]; then
    build_options+=(--build-with-chroot false)
fi
lb config \
    --mode debian \
    --distribution trixie \
    --architectures amd64 \
    --binary-images iso-hybrid \
    --archive-areas "main contrib non-free-firmware" \
    --security false \
    --mirror-bootstrap "https://deb.debian.org/debian/" \
    --mirror-chroot "https://deb.debian.org/debian/" \
    --mirror-binary "https://deb.debian.org/debian/" \
    --iso-application "CalculanatorOS Live" \
    --iso-volume "CALCULANATOROS" \
    "${build_options[@]}" \
    --bootappend-live "boot=live components persistence username=calculanator hostname=calculanatoros locales=en_US.UTF-8 keyboard-layouts=cz"

mkdir -p config/bootloaders
cp "${PACKAGE_DIR}/boot-image/splash.svg" config/bootloaders/splash.svg

lb build

OUTPUT_DIR="${PACKAGE_DIR}/dist"
mkdir -p "${OUTPUT_DIR}"
cp live-image-amd64.hybrid.iso "${OUTPUT_DIR}/CalculanatorOS-live-amd64.iso"
sha256sum "${OUTPUT_DIR}/CalculanatorOS-live-amd64.iso" \
    > "${OUTPUT_DIR}/CalculanatorOS-live-amd64.iso.sha256"

echo "Created ${OUTPUT_DIR}/CalculanatorOS-live-amd64.iso"
