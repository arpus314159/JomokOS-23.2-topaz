# JomokOS 23.2 — Redmi Note 12 4G NFC (`topaz`)

Custom ROM super ringan, performa tinggi, font bergaya Times New Roman (Liberation Serif), fitur overclock GPU/WALT/DDR (`jomok-oc`), serta **OrangeFox Recovery R12.0 Stable** bawaan.

## Fitur Utama
- **Identitas ROM:** JomokOS 23.2 (Android 16 / LineageOS 23.2 base) lengkap dengan bootanimation JomokOS.
- **Font Sistem Times New Roman:** Menggunakan Liberation Serif (metrik identik Times New Roman) untuk seluruh UI sistem, judul Material 3, dan webview.
- **Fitur Overclock (`jomok-oc`):**
  - Unlock GPU Adreno 610 hingga **1260 MHz** pada `vendor_boot` DTB (termasuk bin 1/2) & `bus_dcvs` DDR 2092 MHz.
  - WALT scheduler & `core_ctl` agresif + `zRAM lz4`.
  - Kontrol profil via root shell (`su -c jomok-oc [status|stock|oc|extreme]`).
  - Catatan hardware: CPU Snapdragon 685 (`qcom,cpufreq-hw`) terkunci di batas OSM bootloader **2.80 GHz** (Gold) / **1.90 GHz** (Silver); mode `extreme` menaikkan clock minimum, mengaktifkan seluruh 4 core Gold, mengunci DDR/GPU lebih agresif.
- **Recovery Mode:** Terintegrasi **OrangeFox Recovery R12.0** (`images/recovery.img` ditandatangani AVB + installer permanen di `addons/OrangeFox-R12.0-topaz.zip`).

## Syarat Sebelum Flash
1. Bootloader **WAJIB sudah Unlocked**.
2. Gunakan firmware HyperOS OS2 terbaru untuk `topaz`.
3. Backup seluruh data penting sebelum melakukan clean flash.

## Cara Flash
1. Masuk ke bootloader fastboot (`Volume Bawah + Power`).
2. Jalankan:
   - Linux/macOS: `chmod +x flash_fastboot.sh && ./flash_fastboot.sh --wipe`
   - Windows: `flash_fastboot.bat --wipe`
3. *(Disarankan sesuai catatan resmi OrangeFox)* Setelah HP bisa booting ke OrangeFox Recovery (`Volume Atas + Power`), flash file `addons/OrangeFox-R12.0-topaz.zip` sekali dari menu OrangeFox agar FoxFiles & persistensi A/B slot aktif penuh.
