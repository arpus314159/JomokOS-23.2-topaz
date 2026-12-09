@echo off
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
set "IMG_DIR=%SCRIPT_DIR%images"
set "WIPE=0"
if /I "%~1"=="--wipe" set "WIPE=1"
if /I "%~1"=="-w" set "WIPE=1"

where fastboot >nul 2>nul
if errorlevel 1 (
    echo ERROR: fastboot.exe tidak ditemukan di PATH. Install Android Platform-Tools dahulu.
    exit /b 1
)

echo [1/4] Memeriksa perangkat fastboot...
fastboot devices
fastboot getvar product
fastboot getvar current-slot

echo [2/4] Flashing boot, dtbo, OrangeFox recovery, vendor_boot, vbmeta...
for %%P in (boot dtbo init_boot recovery vendor_boot vbmeta vbmeta_system) do (
    fastboot flash %%P "%IMG_DIR%\%%P.img" || exit /b 1
)

echo [3/4] Reboot ke fastbootd...
fastboot reboot fastboot || exit /b 1

:wait_fastbootd
timeout /t 2 /nobreak >nul
fastboot getvar is-userspace 2>&1 | findstr /I "yes" >nul
if errorlevel 1 goto wait_fastbootd

fastboot snapshot-update cancel >nul 2>&1

echo [4/4] Flashing partisi logikal JomokOS...
for %%P in (odm product system system_dlkm system_ext vendor vendor_dlkm) do (
    fastboot flash %%P "%IMG_DIR%\%%P.img" || exit /b 1
)

if "%WIPE%"=="1" (
    echo Wiping userdata...
    fastboot -w || exit /b 1
)

echo Selesai! Rebooting...
fastboot reboot
