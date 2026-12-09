#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMG_DIR="$SCRIPT_DIR/images"
WIPE_DATA=0
SLOT_ARG=""

for arg in "$@"; do
  case "$arg" in
    --wipe|-w) WIPE_DATA=1 ;;
    --all-slots) SLOT_ARG="--slot=all" ;;
    --help|-h)
      cat <<'HELP'
Usage: ./flash_fastboot.sh [--wipe] [--all-slots]
  --wipe, -w     Wipe userdata & metadata (wajib jika pindah dari MIUI/HyperOS atau ROM lain)
  --all-slots    Flash partisi boot/recovery/vbmeta ke kedua slot A/B
HELP
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 1
      ;;
  esac
done

for bin in fastboot lpmake simg2img; do
  command -v "$bin" >/dev/null 2>&1 || { echo "ERROR: $bin tidak ditemukan di PATH (pasang paket android-tools)" >&2; exit 1; }
done

echo "[1/5] Verifikasi SHA-256..."
(cd "$SCRIPT_DIR" && sha256sum -c SHA256SUMS)

echo "[2/5] Memeriksa perangkat bootloader fastboot..."
if ! fastboot devices | grep -q "fastboot"; then
  echo "ERROR: Perangkat tidak terdeteksi di mode bootloader fastboot." >&2
  exit 1
fi

IS_USER="$(fastboot getvar is-userspace 2>&1 | awk -F': ' '/^is-userspace:/{print $2}' | tr -d ' \r')"
if [[ "$IS_USER" == "yes" ]]; then
  echo "Perangkat berada di userspace fastbootd, mengalihkan ke bootloader..."
  fastboot reboot bootloader
  sleep 4
fi

PRODUCT="$(fastboot getvar product 2>&1 | awk -F': ' '/^product:/{print $2}' | tr -d ' \r')"
echo "Terdeteksi product='${PRODUCT:-unknown}'"

fastboot set_active a

echo "[3/5] Flashing kernel / dtbo / recovery / AVB di mode bootloader..."
for part in boot dtbo init_boot vendor_boot vbmeta vbmeta_system; do
  fastboot $SLOT_ARG flash "$part" "$IMG_DIR/${part}.img"
done

TMP_DIR="$(mktemp -d "$SCRIPT_DIR/.tmp_super.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

OFOX_ZIP="$SCRIPT_DIR/addons/OrangeFox-R12.0-topaz.zip"
OFOX_IMG_PATH=""
if [[ -f "$OFOX_ZIP" ]]; then
  OFOX_IMG_PATH="$(unzip -Z1 "$OFOX_ZIP" 2>/dev/null | grep -E '(^|/)recovery\.img$' | head -n1 || true)"
fi

if [[ -n "$OFOX_IMG_PATH" ]]; then
  echo "Mengekstrak $OFOX_IMG_PATH dari addons/OrangeFox-R12.0-topaz.zip..."
  unzip -p "$OFOX_ZIP" "$OFOX_IMG_PATH" > "$TMP_DIR/recovery.img"
  fastboot $SLOT_ARG flash recovery "$TMP_DIR/recovery.img"
else
  fastboot $SLOT_ARG flash recovery "$IMG_DIR/recovery.img"
fi

echo "[4/5] Membangun super.img Virtual A/B dengan lpmake..."
SUPER_HEX="$(fastboot getvar partition-size:super 2>&1 | grep -oE '0x[0-9a-fA-F]+' | head -n1 || true)"
if [[ -z "$SUPER_HEX" ]]; then
  echo "ERROR: Gagal membaca ukuran partisi super dari bootloader." >&2
  exit 1
fi
SUPER_SIZE=$((SUPER_HEX))
GROUP_SIZE=$((SUPER_SIZE - 4194304))
echo "Ukuran super: ${SUPER_SIZE} bytes (group max: ${GROUP_SIZE} bytes)"

LP_ARGS=(
  --metadata-size 65536
  --super-name super
  --metadata-slots 3
  --virtual-ab
  --device "super:${SUPER_SIZE}"
  --group "qti_dynamic_partitions_a:${GROUP_SIZE}"
  --group "qti_dynamic_partitions_b:${GROUP_SIZE}"
  --sparse
  --output "$TMP_DIR/super.img"
)

for part in odm product system system_dlkm system_ext vendor vendor_dlkm; do
  SRC="$IMG_DIR/${part}.img"
  RAW="$TMP_DIR/${part}.raw.img"
  MAGIC="$(od -An -tx1 -N4 "$SRC" | tr -d ' \n')"
  if [[ "$MAGIC" == "3aff26ed" ]]; then
    echo "Mengonversi sparse image: ${part}.img -> raw..."
    simg2img "$SRC" "$RAW"
  else
    cp "$SRC" "$RAW"
  fi
  SZ=$(stat -c%s "$RAW")
  LP_ARGS+=(
    --partition "${part}_a:readonly:${SZ}:qti_dynamic_partitions_a"
    --image "${part}_a=${RAW}"
    --partition "${part}_b:readonly:0:qti_dynamic_partitions_b"
  )
done

lpmake "${LP_ARGS[@]}"

echo "[5/5] Flashing super.img langsung lewat bootloader..."
fastboot snapshot-update cancel 2>/dev/null || true
fastboot flash super "$TMP_DIR/super.img"

if [[ "$WIPE_DATA" -eq 1 ]]; then
  echo "Wipe userdata (-w)..."
  fastboot -w
fi

echo "Selesai! Rebooting ke JomokOS 23.2..."
fastboot reboot
