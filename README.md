# JomokOS 23.2 — Redmi Note 12 4G NFC (`topaz`)

Custom ROM Android 16 super ringan, berorientasi performa tinggi, font Times New Roman (`Liberation Serif`), overclock GPU/WALT/DDR (`jomok-oc`), aplikasi bawaan berbasis Rust, **JomokGameSpace** (Game Mode + Real-time FPS Counter), serta **OrangeFox Recovery R12.0** bawaan.

Unduh paket flashable recovery (**`JomokOS-23.2-topaz-RECOVERY.zip`**) di halaman **[GitHub Releases](https://github.com/arpus314159/JomokOS-23.2-topaz/releases)**.

## Fitur Utama
- **Bebas Branding LineageOS:** Tentang Ponsel (*About phone*) dan overlay sistem bersih dengan identitas **JomokOS**.
- **Video Boot Animation & Times New Roman:** Video boot kustom JomokOS (`/product/media/bootanimation.zip`) serta font `Liberation Serif` (metrik identik Times New Roman) di seluruh UI & WebView.
- **8 Aplikasi Bawaan Berbasis Rust (+ Lens Launcher):**
  - `JomokCam` (`Aperture`) & `ApertureLensLauncher`
  - `JomokViewer` (`Camelot`)
  - `JaMMok` (`DeskClock`)
  - `CalculMok` (`ExactCalculator`)
  - `GalleryJomok` (`Glimpse`)
  - `JomokRecorder` (`Recorder`)
  - `JMKPlayer` (`Twelve`)
  - `JomokBoard` (`LatinIME` keyboard)
- **JomokGameSpace (`org.jomokos.gamespace`):**
  - Dibangun dengan **Rust JNI** (`jomok-gamespace/rust/`) + Android foreground service (`WindowManager.registerTaskFpsCallback` & `GameManager`).
  - Deteksi game otomatis (`CATEGORY_GAME`, `FLAG_IS_GAME`, deteksi library Unity/Unreal/Godot/Cocos/LibGDX/Emulator oleh Rust, serta daftar toggle manual untuk semua aplikasi).
  - Floating FPS counter real-time, pemantauan suhu/CPU/RAM, mute heads-up notification, kunci edge back gesture, dan integrasi profil `jomok-oc`.
- **Overclock, Memori & Termal (`jomok-oc` / `jomok-ctl`):**
  - Unlock GPU Adreno 610 hingga **1260 MHz** di DTB `vendor_boot` + `bus_dcvs` DDR/LLCC.
  - WALT tuning (`up_rate_limit_us=500`, `hispeed_load=75%`), ZRAM `zstd`, AAudio MMAP, Hi-Res 24-bit Wired PCM, Wi-Fi Low-Latency, dan OpenSSH (`sshd`).
- **Recovery Mode:** Terintegrasi **OrangeFox Recovery R12.0** (`topaz`).

## Cara Flash via Custom Recovery (OrangeFox R12.0)
1. Pastikan **Bootloader sudah Unlocked** dan HP terpasang **OrangeFox Recovery R12.0 (`topaz`)** + firmware HyperOS OS2.
2. Unduh `JomokOS-23.2-topaz-RECOVERY.zip` dari [Releases](https://github.com/arpus314159/JomokOS-23.2-topaz/releases) dan cek integritas dengan `sha256sum -c out/JomokOS-23.2-topaz/SHA256SUMS`.
3. Salin `.zip` ke penyimpanan perangkat / MicroSD / USB OTG, pilih file di OrangeFox lalu **Swipe to Install**.
4. Jika pindah dari MIUI/HyperOS atau ROM lain, lakukan **Wipe -> Format Data** (ketik `yes`), lalu **Reboot System**.
5. Setelah masuk sistem (opsional via Termux/ADB root):
   ```sh
   su -c "jomok-ctl apply-defaults"
   ```

## Cara Rebuild dari Source
Letakkan `lineage-23.2-*.zip` dan `OrangeFox-R12.0-topaz.zip` ke folder `upstream/`, lalu buat kunci penandatangan lokal (tidak disertakan di repositori demi keamanan):
```sh
openssl genrsa -out configs/testkey_rsa4096.pem 4096
./jomok-gamespace/build.sh
python3 scripts/build_topaz_perf.py --clean-work --zip-only
```
