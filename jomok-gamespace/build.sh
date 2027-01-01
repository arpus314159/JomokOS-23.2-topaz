#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="$ROOT_DIR/jomok-gamespace"
OUT_APK="$ROOT_DIR/prebuilt/apks/JomokGameSpace.apk"

SDK_JAR="/opt/android-sdk/platforms/android-36/android.jar"
BT="/opt/android-sdk/build-tools/36.0.0"
AAPT2="$BT/aapt2"
D8="$BT/d8"
ZIPALIGN="$BT/zipalign"
APKSIGNER="$BT/apksigner"
KEY_PEM="$ROOT_DIR/configs/testkey_rsa4096.pem"

BUILD_TMP="$(mktemp -d)"
trap 'rm -rf "$BUILD_TMP"' EXIT

echo "[1/5] Building Rust JNI library (aarch64-linux-android)..."
(cd "$APP_DIR/rust" && cargo build --release --target aarch64-linux-android)
SO_PATH="$APP_DIR/rust/target/aarch64-linux-android/release/libjomok_gamespace.so"
test -f "$SO_PATH"

echo "[2/5] Compiling resources with aapt2..."
mkdir -p "$BUILD_TMP/res_zip" "$BUILD_TMP/gen" "$BUILD_TMP/stubs_cls" "$BUILD_TMP/app_cls" "$BUILD_TMP/dex" "$BUILD_TMP/apk_in"
"$AAPT2" compile --dir "$APP_DIR/res" -o "$BUILD_TMP/res_zip/res.flata"
"$AAPT2" link \
  --manifest "$APP_DIR/AndroidManifest.xml" \
  -I "$SDK_JAR" \
  "$BUILD_TMP/res_zip/res.flata" \
  --java "$BUILD_TMP/gen" \
  -o "$BUILD_TMP/base.apk"

echo "[3/5] Compiling @TestApi stubs and JomokGameSpace Java sources..."
javac -source 17 -target 17 \
  -d "$BUILD_TMP/stubs_cls" \
  "$APP_DIR/stubs/android/window/TaskFpsCallback.java"

find "$APP_DIR/src" "$BUILD_TMP/gen" -name "*.java" > "$BUILD_TMP/sources.txt"
javac -source 17 -target 17 \
  -cp "$SDK_JAR:$BUILD_TMP/stubs_cls" \
  -d "$BUILD_TMP/app_cls" \
  @"$BUILD_TMP/sources.txt"

echo "[4/5] Dexing app classes (without stubs) and embedding Rust .so..."
find "$BUILD_TMP/app_cls" -name "*.class" > "$BUILD_TMP/classes.txt"
"$D8" --min-api 31 --lib "$SDK_JAR" --output "$BUILD_TMP/dex" $(cat "$BUILD_TMP/classes.txt")

python3 - "$BUILD_TMP/base.apk" "$BUILD_TMP/dex/classes.dex" "$SO_PATH" "$BUILD_TMP/unsigned.apk" <<'PY'
import sys, zipfile
base_apk, dex_path, so_path, out_apk = sys.argv[1:5]
with zipfile.ZipFile(base_apk, "r") as zin, zipfile.ZipFile(out_apk, "w") as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename == "resources.arsc":
            zi = zipfile.ZipInfo(item.filename)
            zi.compress_type = zipfile.ZIP_STORED
            zout.writestr(zi, data)
        else:
            zout.writestr(item, data)
    zout.write(dex_path, "classes.dex", compress_type=zipfile.ZIP_DEFLATED)
    so_info = zipfile.ZipInfo("lib/arm64-v8a/libjomok_gamespace.so")
    so_info.compress_type = zipfile.ZIP_STORED
    so_info.external_attr = 0o100755 << 16
    with open(so_path, "rb") as sf:
        zout.writestr(so_info, sf.read())
PY

echo "[5/5] Aligning (16KB page align) and signing JomokGameSpace.apk..."
"$ZIPALIGN" -f -P 16 4 "$BUILD_TMP/unsigned.apk" "$BUILD_TMP/aligned.apk"

openssl req -new -x509 -key "$KEY_PEM" \
  -subj "/CN=JomokOS Platform/O=JomokOS/C=ID" \
  -days 10000 -sha256 -out "$BUILD_TMP/cert.pem" 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in "$KEY_PEM" -outform DER -out "$BUILD_TMP/key.pk8"

mkdir -p "$(dirname "$OUT_APK")"
"$APKSIGNER" sign \
  --key "$BUILD_TMP/key.pk8" \
  --cert "$BUILD_TMP/cert.pem" \
  --out "$OUT_APK" \
  "$BUILD_TMP/aligned.apk"

"$APKSIGNER" verify --verbose "$OUT_APK" >/dev/null
"$ZIPALIGN" -c -P 16 4 "$OUT_APK"
echo "[OK] Built $(ls -lh "$OUT_APK" | awk '{print $5, $9}')"
