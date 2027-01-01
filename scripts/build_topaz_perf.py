#!/usr/bin/env python3
"""
Build JomokOS 23.2 (ultra-lightweight, Times-styled, GPU/WALT overclocked,
Rust-apps powered Android 16 ROM for Redmi Note 12 4G NFC / topaz) without
requiring root privileges or 300+ GB AOSP source compilation.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

LINE_RE = re.compile(
    r"^\s*(\d+)\s+([0-7]+)\s+\(\d+\)\s+(\d+)\s+(\d+)\s+(\d+)\s+.*?\s+(\S+)$"
)

SALT_EXT4 = "56d2f471dcf2c3606f4879359f8e72a6762b84007b75725175e3e94468ab6990"
SALT_BOOT = "b2672d3460e1b20bb93696f812b3d8b278e42116ae537c7bab55861eaf08b605"
ROLLBACK_INDEX = "1782864000"
BUILD_FINGERPRINT = "Redmi/jomokos_topaz/topaz:16/BP4A.251205.006/eng.jomok:userdebug/release-keys"
SDK_JAR = Path("/opt/android-sdk/platforms/android-36/android.jar")
BUILD_TOOLS_DIR = Path("/opt/android-sdk/build-tools/36.0.0")
RUST_APPS_DIR = Path("/home/jomok/rust app")

ALL_PARTITIONS = [
    "boot",
    "dtbo",
    "init_boot",
    "odm",
    "product",
    "recovery",
    "system",
    "system_dlkm",
    "system_ext",
    "vbmeta",
    "vbmeta_system",
    "vendor",
    "vendor_boot",
    "vendor_dlkm",
]
DYNAMIC_PARTITIONS = [
    "odm",
    "product",
    "system",
    "system_dlkm",
    "system_ext",
    "vendor",
    "vendor_dlkm",
]
FIXED_SLOT_PARTITIONS = [
    "boot",
    "dtbo",
    "init_boot",
    "recovery",
    "vendor_boot",
    "vbmeta",
    "vbmeta_system",
]

PART_AVB_PROPS = {
    "system": {
        "os_version": "16",
        "fingerprint": BUILD_FINGERPRINT,
        "security_patch": "2026-07-01",
    },
    "product": {
        "os_version": "16",
        "fingerprint": BUILD_FINGERPRINT,
        "security_patch": "2026-07-01",
    },
    "system_ext": {
        "os_version": "16",
        "fingerprint": BUILD_FINGERPRINT,
        "security_patch": "2026-07-01",
    },
    "vendor": {
        "os_version": "16",
        "fingerprint": BUILD_FINGERPRINT,
        "security_patch": "2026-02-01",
    },
}

KEEP_MEDIA_AUDIO = {
    "Hassium.ogg",
    "Alarm_Classic.ogg",
    "Argon.ogg",
    "OnTheHunt.ogg",
    "Orion.ogg",
    "Ring_Synth_04.ogg",
    "Titania.ogg",
    "Aquila.ogg",
}

ORANGEFOX_ZIP_MD5 = "e189d6506191ecab65ca2350f0afbe7a"
ORANGEFOX_IMG_MD5 = "d49c858c0701a04642ab70e7c38ceb7a"
RECOVERY_PART_SIZE = 104857600
VENDOR_BOOT_PART_SIZE = 100663296
DEFAULT_BOOT_VIDEO = Path(
    "/home/jomok/.gemini/antigravity/brain/5422884d-063e-4b86-90ba-04c122638a02/.user_uploaded/media_1796824979161_0c1c48ba.mp4"
)


def run(cmd: list[str], stdin_text: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, input=stdin_text, text=True, capture_output=True)
    if check and res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def debugfs_ls(img: Path, remote_dir: str) -> list[tuple[str, str]]:
    res = run(["debugfs", "-R", f"ls -l {remote_dir}", str(img)], check=False)
    items: list[tuple[str, str]] = []
    for line in res.stdout.splitlines():
        m = LINE_RE.match(line)
        if not m:
            continue
        mode, name = m.group(2), m.group(6)
        if name not in (".", ".."):
            items.append((mode, name))
    return items


def collect_rm_commands(img: Path, remote_path: str, cmds: list[str]) -> bool:
    """Recursively collect debugfs rm/rmdir commands for file or directory."""
    st = run(["debugfs", "-R", f"stat {remote_path}", str(img)], check=False)
    if "Type:" not in st.stdout:
        return False
    is_dir = "Type: directory" in st.stdout
    if is_dir:
        for mode, name in debugfs_ls(img, remote_path):
            child = f"{remote_path.rstrip('/')}/{name}"
            if mode.startswith("4"):
                collect_rm_commands(img, child, cmds)
            else:
                cmds.append(f"rm {child}")
        cmds.append(f"rmdir {remote_path}")
    else:
        cmds.append(f"rm {remote_path}")
    return True


def get_inode_meta(img: Path, remote_path: str) -> tuple[int, int, str, bytes]:
    st = run(["debugfs", "-R", f"stat {remote_path}", str(img)]).stdout
    mode_m = re.search(r"Mode:\s+([0-7]+)", st)
    uid_m = re.search(r"User:\s+(\d+)", st)
    gid_m = re.search(r"Group:\s+(\d+)", st)
    if not (mode_m and uid_m and gid_m):
        raise RuntimeError(f"Failed parsing inode stat for {remote_path}:\n{st}")
    mode_oct = mode_m.group(1)
    prefix = "04" if "Type: directory" in st else "010"
    full_mode = f"{prefix}{mode_oct.zfill(4)[-4:]}"
    ea = run(["debugfs", "-R", f"ea_get {remote_path} security.selinux", str(img)], check=False)
    selinux_val = b""
    for line in ea.stdout.splitlines():
        if "security.selinux" in line and "=" in line:
            raw = line.split("=", 1)[1].strip()
            if raw.startswith('"') and raw.endswith('"'):
                raw = raw[1:-1]
            if raw.endswith("\\000"):
                selinux_val = raw[:-4].encode("ascii") + b"\x00"
            else:
                selinux_val = raw.encode("ascii") + b"\x00"
            break
    if not selinux_val:
        raise RuntimeError(f"Missing security.selinux xattr on {remote_path}")
    return int(uid_m.group(1)), int(gid_m.group(1)), full_mode, selinux_val


def ensure_dir_in_img(
    img: Path,
    remote_dir: str,
    tmp_dir: Path,
    uid: int = 0,
    gid: int = 0,
    full_mode: str = "040755",
    selinux_bytes: bytes = b"u:object_r:system_file:s0\x00",
) -> None:
    clean = remote_dir.rstrip("/")
    if not clean or clean == "/":
        return
    parts = [p for p in clean.split("/") if p]
    cur = ""
    xattr_file = tmp_dir / "xattr_dir.bin"
    xattr_file.write_bytes(selinux_bytes)
    for part in parts:
        cur = f"{cur}/{part}"
        st = run(["debugfs", "-R", f"stat {cur}", str(img)], check=False)
        if "Type:" in st.stdout:
            continue
        cmds = [
            f"mkdir {cur}",
            f"sif {cur} uid {uid}",
            f"sif {cur} gid {gid}",
            f"sif {cur} mode {full_mode}",
            f"ea_set -f {xattr_file} {cur} security.selinux",
        ]
        run(["debugfs", "-w", str(img)], stdin_text="\n".join(cmds) + "\n")


def write_bytes_in_img(
    img: Path,
    remote_path: str,
    data: bytes,
    tmp_dir: Path,
    uid: int | None = None,
    gid: int | None = None,
    full_mode: str | None = None,
    selinux_bytes: bytes | None = None,
) -> None:
    """Write or replace file inside ext4 image while preserving/applying metadata & SELinux xattr."""
    parent_dir = str(Path(remote_path).parent)
    if parent_dir and parent_dir != "/":
        ensure_dir_in_img(img, parent_dir, tmp_dir)
    st = run(["debugfs", "-R", f"stat {remote_path}", str(img)], check=False)
    exists = "Type:" in st.stdout
    if exists and (uid is None or gid is None or full_mode is None or selinux_bytes is None):
        uid, gid, full_mode, selinux_bytes = get_inode_meta(img, remote_path)
    assert uid is not None and gid is not None and full_mode is not None and selinux_bytes is not None

    tag = abs(hash((str(img), remote_path)))
    local_file = tmp_dir / f"file_{tag}.bin"
    xattr_file = tmp_dir / f"xattr_{tag}.bin"
    local_file.write_bytes(data)
    xattr_file.write_bytes(selinux_bytes)

    cmds_list = []
    if exists:
        cmds_list.append(f"rm {remote_path}")
    cmds_list.extend(
        [
            f"write {local_file} {remote_path}",
            f"sif {remote_path} uid {uid}",
            f"sif {remote_path} gid {gid}",
            f"sif {remote_path} mode {full_mode}",
            f"ea_set -f {xattr_file} {remote_path} security.selinux",
        ]
    )
    run(["debugfs", "-w", str(img)], stdin_text="\n".join(cmds_list) + "\n")

    n_uid, n_gid, n_mode, n_sel = get_inode_meta(img, remote_path)
    if (n_uid, n_gid, n_mode, n_sel) != (uid, gid, full_mode, selinux_bytes):
        raise RuntimeError(
            f"Metadata mismatch after write on {remote_path}: "
            f"{(n_uid, n_gid, n_mode, n_sel)} != {(uid, gid, full_mode, selinux_bytes)}"
        )


def replace_file_in_img(img: Path, remote_path: str, new_content: str, tmp_dir: Path) -> None:
    write_bytes_in_img(img, remote_path, new_content.encode("utf-8"), tmp_dir)


def read_file_from_img(img: Path, remote_path: str) -> str:
    return run(["debugfs", "-R", f"cat {remote_path}", str(img)]).stdout


def update_prop_text(original: str, updates: dict[str, str]) -> str:
    lines = original.splitlines()
    seen: set[str] = set()
    out_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            k, _ = line.split("=", 1)
            if k in updates:
                out_lines.append(f"{k}={updates[k]}")
                seen.add(k)
                continue
        out_lines.append(line)

    missing = [k for k in updates if k not in seen]
    if missing:
        out_lines.append("# JomokOS Performance, Branding & Overclock Tuning")
        for k in missing:
            out_lines.append(f"{k}={updates[k]}")
    return "\n".join(out_lines) + "\n"


def resolve_times_fonts(configs: Path) -> tuple[str, dict[str, Path]]:
    """Resolve user-provided Microsoft Times New Roman TTFs or open-source metric-identical Liberation Serif."""
    custom_dir = configs / "fonts"
    ms_candidates = {
        "regular": custom_dir / "times.ttf",
        "bold": custom_dir / "timesbd.ttf",
        "italic": custom_dir / "timesi.ttf",
        "bold_italic": custom_dir / "timesbi.ttf",
    }
    if all(p.exists() for p in ms_candidates.values()):
        return "Microsoft Times New Roman", ms_candidates

    lib_dir = Path("/usr/share/fonts/liberation")
    lib_candidates = {
        "regular": lib_dir / "LiberationSerif-Regular.ttf",
        "bold": lib_dir / "LiberationSerif-Bold.ttf",
        "italic": lib_dir / "LiberationSerif-Italic.ttf",
        "bold_italic": lib_dir / "LiberationSerif-BoldItalic.ttf",
    }
    missing = [str(p) for p in lib_candidates.values() if not p.exists()]
    if missing:
        raise RuntimeError(f"Missing Times-compatible serif fonts: {missing}")
    return "Liberation Serif (Times New Roman metrics)", lib_candidates


def _make_font_el(weight: str, style: str, filename: str) -> ET.Element:
    el = ET.Element("font", {"weight": weight, "style": style})
    el.text = filename
    return el


def patch_font_fallback_xml(original: str, font_names: dict[str, str]) -> str:
    root = ET.fromstring(original)
    target_families = {"sans-serif", "sans-serif-condensed", "roboto", "roboto-flex", "serif"}
    entries = [
        ("400", "normal", font_names["regular"]),
        ("700", "normal", font_names["bold"]),
        ("400", "italic", font_names["italic"]),
        ("700", "italic", font_names["bold_italic"]),
    ]
    patched = 0
    for fam in root.findall("family"):
        if fam.get("name") in target_families:
            for child in list(fam):
                fam.remove(child)
            for w, s, fn in entries:
                fam.append(_make_font_el(w, s, fn))
            patched += 1
    if patched < 4:
        raise RuntimeError(f"Expected >=4 target families in font_fallback.xml, patched {patched}")
    ET.indent(root, space="  ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def patch_fonts_xml(original: str, font_names: dict[str, str]) -> str:
    root = ET.fromstring(original)
    all_weights = [
        (w, "normal", font_names["regular"] if int(w) < 600 else font_names["bold"])
        for w in ("100", "200", "300", "400", "500", "600", "700", "800", "900")
    ] + [
        (w, "italic", font_names["italic"] if int(w) < 600 else font_names["bold_italic"])
        for w in ("100", "200", "300", "400", "500", "600", "700", "800", "900")
    ]
    serif_weights = [
        ("400", "normal", font_names["regular"]),
        ("700", "normal", font_names["bold"]),
        ("400", "italic", font_names["italic"]),
        ("700", "italic", font_names["bold_italic"]),
    ]
    for fam in root.findall("family"):
        name = fam.get("name")
        if name in {"sans-serif", "sans-serif-condensed", "roboto-flex"}:
            for child in list(fam):
                fam.remove(child)
            for w, s, fn in all_weights:
                fam.append(_make_font_el(w, s, fn))
        elif name == "serif":
            for child in list(fam):
                fam.remove(child)
            for w, s, fn in serif_weights:
                fam.append(_make_font_el(w, s, fn))
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def patch_fonts_customization_xml(original: str, font_names: dict[str, str]) -> str:
    root = ET.fromstring(original)
    for fam in root.findall("family"):
        new_children: list[ET.Element] = []
        for f in fam.findall("font"):
            w_str = f.get("weight", "400")
            style = f.get("style", "normal")
            try:
                w_num = int(w_str)
            except ValueError:
                w_num = 400
            if style == "italic":
                fn = font_names["bold_italic"] if w_num >= 600 else font_names["italic"]
            else:
                fn = font_names["bold"] if w_num >= 600 else font_names["regular"]
            new_children.append(_make_font_el(w_str, style, fn))
        if new_children:
            for child in list(fam):
                fam.remove(child)
            for nc in new_children:
                fam.append(nc)
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def build_bootanimation_zip(bold_ttf: Path, italic_ttf: Path) -> bytes:
    """Generate a compact AMOLED-black 1080x360@60fps JomokOS bootanimation rendered in Times serif."""
    import math

    w, h = 1080, 360
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        base_png = tdp / "master.png"
        run(
            [
                "magick",
                "-size",
                f"{w}x{h}",
                "xc:black",
                "-gravity",
                "center",
                "-font",
                str(bold_ttf),
                "-pointsize",
                "106",
                "-fill",
                "rgb(245,245,245)",
                "-annotate",
                "+0-32",
                "JomokOS",
                "-fill",
                "rgb(235,186,78)",
                "-draw",
                "rectangle 330,196 750,199",
                "-font",
                str(italic_ttf),
                "-pointsize",
                "28",
                "-fill",
                "rgb(190,190,190)",
                "-annotate",
                "+0+44",
                "Redmi Note 12  •  Overclock Edition",
                "-strip",
                f"PNG24:{base_png}",
            ]
        )

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("desc.txt", f"{w} {h} 60\nc 1 0 part0\nc 0 0 part1\nc 1 0 part2\n")

            def render_scaled(ratio: float, out_name: str) -> bytes:
                out_p = tdp / out_name
                run(
                    [
                        "magick",
                        str(base_png),
                        "-evaluate",
                        "multiply",
                        f"{ratio:.4f}",
                        "-strip",
                        f"PNG24:{out_p}",
                    ]
                )
                return out_p.read_bytes()

            for i in range(14):
                t = (i + 1) / 14.0
                zf.writestr(f"part0/{i:03d}.png", render_scaled(t, f"p0_{i}.png"))
            for i in range(20):
                pulse = 0.78 + 0.22 * (0.5 + 0.5 * math.sin(2.0 * math.pi * i / 20.0))
                zf.writestr(f"part1/{i:03d}.png", render_scaled(pulse, f"p1_{i}.png"))
            for i in range(10):
                t = max(0.0, 1.0 - (i + 1) / 10.0)
                zf.writestr(f"part2/{i:03d}.png", render_scaled(t, f"p2_{i}.png"))

    return buf.getvalue()


def build_video_bootanimation_zip(video_path: Path) -> bytes:
    """Convert MP4 video (+ intro WAV audio) into an uncompressed ZIP_STORED Android bootanimation.zip."""
    w, h, fps = 1080, 608, 24
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        frames_dir = tdp / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(video_path),
                "-vf",
                f"fps={fps},scale={w}:{h}:flags=lanczos",
                "-q:v",
                "5",
                "-start_number",
                "0",
                str(frames_dir / "f_%04d.jpg"),
            ]
        )
        all_frames = sorted(frames_dir.glob("f_*.jpg"))
        if len(all_frames) < 12:
            raise RuntimeError(f"Video {video_path} produced too few frames ({len(all_frames)})")

        # Keep intro+burst in part0 (plays once); ping-pong final ember frames in part1 (loops seamlessly)
        split_idx = min(208, max(1, len(all_frames) - 24))
        part0_frames = all_frames[:split_idx]
        tail_frames = all_frames[split_idx:]
        part1_frames = tail_frames + list(reversed(tail_frames[1:-1])) if len(tail_frames) > 2 else tail_frames

        wav_path = tdp / "audio.wav"
        has_audio = False
        probe = run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "csv=p=0",
                str(video_path),
            ],
            check=False,
        )
        if "audio" in probe.stdout:
            part0_sec = split_idx / float(fps)
            fade_start = max(0.2, part0_sec - 0.85)
            run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-i",
                    str(video_path),
                    "-t",
                    f"{part0_sec:.3f}",
                    "-vn",
                    "-af",
                    f"afade=t=out:st={fade_start:.3f}:d=0.85",
                    "-acodec",
                    "pcm_s16le",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    str(wav_path),
                ]
            )
            has_audio = wav_path.exists() and wav_path.stat().st_size > 1024

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("desc.txt", f"{w} {h} {fps}\np 1 0 part0\np 0 0 part1\n")
            for idx, fp in enumerate(part0_frames):
                zf.writestr(f"part0/{idx:04d}.jpg", fp.read_bytes())
            if has_audio:
                zf.writestr("part0/audio.wav", wav_path.read_bytes())
            for idx, fp in enumerate(part1_frames):
                zf.writestr(f"part1/{idx:04d}.jpg", fp.read_bytes())

    return buf.getvalue()


def trim_product_audio(img: Path) -> int:
    """Remove bulky extra ringtones/alarms/notifications while keeping defaults + all UI sounds."""
    cmds: list[str] = []
    removed = 0
    for sub in ("alarms", "notifications", "ringtones"):
        rdir = f"/media/audio/{sub}"
        for mode, name in debugfs_ls(img, rdir):
            if name not in KEEP_MEDIA_AUDIO and not mode.startswith("4"):
                cmds.append(f"rm {rdir}/{name}")
                removed += 1
    if cmds:
        run(["debugfs", "-w", str(img)], stdin_text="\n".join(cmds) + "\n")
    return removed


def patch_post_boot_bengal(original: str, perf_snippet: str) -> str:
    zstd_block = (
        '    if grep -q zstd /sys/block/zram0/comp_algorithm 2>/dev/null; then\n'
        '        echo zstd > /sys/block/zram0/comp_algorithm\n'
        '    elif grep -q lz4 /sys/block/zram0/comp_algorithm 2>/dev/null; then\n'
        '        echo lz4 > /sys/block/zram0/comp_algorithm\n'
        '    fi'
    )
    patched = original.replace(
        '    if [ "$low_ram" == "true" ]; then\n'
        '        echo lz4 > /sys/block/zram0/comp_algorithm\n'
        '    fi',
        zstd_block,
    ).replace(
        '    if grep -q lz4 /sys/block/zram0/comp_algorithm 2>/dev/null; then\n'
        '        echo lz4 > /sys/block/zram0/comp_algorithm\n'
        '    fi',
        zstd_block,
    )
    anchor = "# Post-setup services\nsetprop vendor.post_boot.parsed 1"
    if anchor not in patched:
        raise RuntimeError("Expected anchor not found in init.kernel.post_boot-bengal.sh")
    return patched.replace(anchor, perf_snippet.strip() + "\n\n" + anchor)


def patch_wcnss_wifi_cfg(original: str) -> str:
    """Tune QCA CLD3 WLAN driver defaults for low-latency packet delivery."""
    updates = {
        "gEnableImps": "0",
        "gEnableBmps": "0",
        "gEnablePowerSaveOffload": "0",
        "gEnableModulatedDTIM": "1",
        "gMaxLIModulatedDTIM": "1",
        "gEnableFastPath": "1",
        "gEnableFlowSteering": "1",
    }
    seen: set[str] = set()
    out_lines: list[str] = []
    inserted = False
    for line in original.splitlines():
        s = line.strip()
        if s == "END" and not inserted:
            missing = [k for k in updates if k not in seen]
            if missing:
                out_lines.append("# JomokOS Low-Latency Wi-Fi Tuning")
                for k in missing:
                    out_lines.append(f"{k}={updates[k]}")
            inserted = True
        if s and not s.startswith("#") and "=" in s:
            key = s.split("=", 1)[0].strip()
            if key in updates:
                out_lines.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out_lines.append(line)
    if not inserted:
        for k, v in updates.items():
            if k not in seen:
                out_lines.append(f"{k}={v}")
    return "\n".join(out_lines) + "\n"


def patch_audio_policy_hires(original: str) -> str:
    """Expose 24-bit Hi-Res PCM profiles on 3.5mm Wired Headset / Headphones ports."""
    hires_profiles = (
        '                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"\n'
        '                             samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>\n'
        '                    <profile name="" format="AUDIO_FORMAT_PCM_8_24_BIT"\n'
        '                             samplingRates="44100 48000 88200 96000 176400 192000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>\n'
        '                    <profile name="" format="AUDIO_FORMAT_PCM_24_BIT_PACKED"\n'
        '                             samplingRates="44100 48000 88200 96000 176400 192000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>'
    )
    patched = original
    for tag in ("Wired Headset", "Wired Headphones"):
        pat = re.compile(
            rf'(<devicePort\s+tagName="{re.escape(tag)}"[^>]*>\s*)'
            r'<profile\s+name=""\s+format="AUDIO_FORMAT_PCM_16_BIT"\s+samplingRates="48000"\s+channelMasks="AUDIO_CHANNEL_OUT_STEREO"\s*/>'
            r'(\s*</devicePort>)',
            re.DOTALL,
        )
        patched, n = pat.subn(rf"\1\n{hires_profiles}\2", patched)
        if n == 0:
            raise RuntimeError(f"Expected Wired devicePort profile block not found for {tag}")
    ET.fromstring(patched)
    return patched


def patch_qti_kernel_rc(original: str) -> str:
    return (
        original.replace(
            "write /sys/block/dm-0/queue/read_ahead_kb 512",
            "write /sys/block/dm-0/queue/read_ahead_kb 128",
        )
        .replace(
            "write /sys/block/dm-1/queue/read_ahead_kb 512",
            "write /sys/block/dm-1/queue/read_ahead_kb 128",
        )
        .replace(
            "write /sys/block/dm-2/queue/read_ahead_kb 512",
            "write /sys/block/dm-2/queue/read_ahead_kb 128",
        )
    )


def disable_rc_service(original: str, service_name: str) -> str:
    pattern = re.compile(rf"(service\s+{re.escape(service_name)}\b[^\n]*(?:\n[ \t]+[^\n]*)*)")

    def _repl(m: re.Match) -> str:
        block = m.group(1)
        if re.search(r"^\s+disabled\b", block, re.MULTILINE):
            return block
        return block + "\n    disabled"

    updated, count = pattern.subn(_repl, original)
    if count == 0:
        raise RuntimeError(f"Service {service_name} not found in rc file")
    return updated


def _patch_single_fdt_gpu_oc(blob: bytearray) -> int:
    """In-place patch of Adreno 610 GPU bins 1 & 2 to unlock 1260MHz / 1114.8MHz overclock."""
    magic, totalsize, off_dt_struct, off_dt_strings, _, _, _, _, size_str, size_struct = struct.unpack(
        ">10I", blob[:40]
    )
    assert magic == 0xD00DFEED
    strings = bytes(blob[off_dt_strings : off_dt_strings + size_str])
    dt = bytes(blob[off_dt_struct : off_dt_struct + size_struct])

    def get_str(off: int) -> str:
        return strings[off : strings.find(b"\x00", off)].decode("ascii", "replace")

    pos = 0
    path: list[str] = []
    patched = 0
    while pos < len(dt):
        (tok,) = struct.unpack(">I", dt[pos : pos + 4])
        pos += 4
        if tok == 1:
            end = dt.find(b"\x00", pos)
            path.append(dt[pos:end].decode("ascii", "replace"))
            pos = (end + 4) & ~3
        elif tok == 2:
            path.pop()
        elif tok == 3:
            plen, nameoff = struct.unpack(">II", dt[pos : pos + 8])
            val_off = off_dt_struct + pos + 8
            pname = get_str(nameoff)
            node_path = "/" + "/".join(x for x in path if x)
            if plen == 4:
                cur_val = struct.unpack(">I", blob[val_off : val_off + 4])[0]
                if node_path.endswith("qcom,gpu-pwrlevels-1/qcom,gpu-pwrlevel@0") and pname == "qcom,gpu-freq":
                    assert cur_val == 1114800000, f"Unexpected bin1 pwr0 freq {cur_val}"
                    blob[val_off : val_off + 4] = struct.pack(">I", 1260000000)
                    patched += 1
                elif node_path.endswith("qcom,gpu-pwrlevels-2/qcom,gpu-pwrlevel@0"):
                    replacements = {
                        ("qcom,gpu-freq", 1025000000): 1114800000,
                        ("qcom,level", 384): 416,
                        ("qcom,bus-min", 5): 7,
                        ("qcom,bus-freq", 6): 7,
                    }
                    if (pname, cur_val) in replacements:
                        blob[val_off : val_off + 4] = struct.pack(">I", replacements[(pname, cur_val)])
                        patched += 1
            pos = (pos + 8 + plen + 3) & ~3
        elif tok == 9:
            break
    return patched


def patch_vendor_boot_oc(src_img: Path, dst_img: Path, testkey_pem: Path, tmp_dir: Path) -> None:
    vb_work = tmp_dir / "vb_unpack"
    vb_work.mkdir(parents=True, exist_ok=True)
    res = run(["unpack_bootimg", "--boot_img", str(src_img), "--out", str(vb_work), "--format", "mkbootimg"])
    mk_args = shlex.split(res.stdout.strip())

    # Update cmdline branding cleanly
    for i, tok in enumerate(mk_args):
        if tok == "--vendor_cmdline" and i + 1 < len(mk_args):
            mk_args[i + 1] = mk_args[i + 1].replace("23.2-20260712-UNOFFICIAL-topaz", "23.2-JomokOS-topaz")

    dtb_path = vb_work / "dtb"
    dtb_raw = bytearray(dtb_path.read_bytes())
    idx = 0
    total_patched = 0
    while idx < len(dtb_raw):
        magic, totalsize = struct.unpack(">II", dtb_raw[idx : idx + 8])
        if magic != 0xD00DFEED:
            raise RuntimeError(f"Invalid DTB magic in vendor_boot at {idx}: {magic:#x}")
        sub = bytearray(dtb_raw[idx : idx + totalsize])
        total_patched += _patch_single_fdt_gpu_oc(sub)
        dtb_raw[idx : idx + totalsize] = sub
        idx += totalsize
    if total_patched == 0:
        raise RuntimeError("No GPU powerlevel entries patched in vendor_boot DTB")
    dtb_path.write_bytes(bytes(dtb_raw))

    run(["mkbootimg", *mk_args, "--vendor_boot", str(dst_img)])
    run(
        [
            "avbtool",
            "add_hash_footer",
            "--image",
            str(dst_img),
            "--partition_name",
            "vendor_boot",
            "--partition_size",
            str(VENDOR_BOOT_PART_SIZE),
            "--hash_algorithm",
            "sha256",
            "--salt",
            SALT_BOOT,
            "--algorithm",
            "SHA256_RSA4096",
            "--key",
            str(testkey_pem),
            "--rollback_index",
            ROLLBACK_INDEX,
            "--prop",
            f"com.android.build.vendor_boot.fingerprint:{BUILD_FINGERPRINT}",
        ]
    )
    print(f"[OVERCLOCK] vendor_boot.img: patched {total_patched} DTB GPU pwrlevel fields (1260 MHz unlock) + AVB signed")


def prepare_orangefox_recovery(ofox_zip: Path, dst_img: Path, addon_dir: Path, testkey_pem: Path) -> None:
    if not ofox_zip.exists():
        raise RuntimeError(f"Missing OrangeFox archive: {ofox_zip}")
    h = hashlib.md5(ofox_zip.read_bytes()).hexdigest()
    if h != ORANGEFOX_ZIP_MD5:
        raise RuntimeError(f"OrangeFox zip MD5 mismatch: {h} != {ORANGEFOX_ZIP_MD5}")

    with zipfile.ZipFile(ofox_zip, "r") as zf:
        raw_rec = zf.read("recovery.img")
    rec_md5 = hashlib.md5(raw_rec).hexdigest()
    if rec_md5 != ORANGEFOX_IMG_MD5:
        raise RuntimeError(f"OrangeFox recovery.img MD5 mismatch: {rec_md5} != {ORANGEFOX_IMG_MD5}")

    dst_img.write_bytes(raw_rec)
    run(["avbtool", "erase_footer", "--image", str(dst_img)])
    run(
        [
            "avbtool",
            "add_hash_footer",
            "--image",
            str(dst_img),
            "--partition_name",
            "recovery",
            "--partition_size",
            str(RECOVERY_PART_SIZE),
            "--hash_algorithm",
            "sha256",
            "--salt",
            SALT_BOOT,
            "--algorithm",
            "SHA256_RSA4096",
            "--key",
            str(testkey_pem),
            "--rollback_index",
            ROLLBACK_INDEX,
            "--prop",
            f"com.android.build.recovery.fingerprint:{BUILD_FINGERPRINT}",
        ]
    )

    addon_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ofox_zip, addon_dir / ofox_zip.name)
    print(f"[RECOVERY] OrangeFox R12.0 integrated into recovery.img + addons/{ofox_zip.name}")


def shrink_and_add_avb(img: Path, part_name: str) -> None:
    run(["e2fsck", "-fy", str(img)], check=False)
    run(["e2fsck", "-fn", str(img)])
    run(["resize2fs", "-M", str(img)])
    cur_size = img.stat().st_size
    padded = ((cur_size + 2 * 1024 * 1024 + 4095) // 4096) * 4096
    run(["resize2fs", str(img), f"{padded // 1024}K"])
    run(["e2fsck", "-fn", str(img)])

    has_fec = shutil.which("fec") is not None
    img_bytes = img.stat().st_size
    if has_fec:
        part_size = ((int(img_bytes * 1.025) + 524288 + 4095) // 4096) * 4096
    else:
        part_size = ((int(img_bytes * 1.012) + 262144 + 4095) // 4096) * 4096
    meta = PART_AVB_PROPS[part_name]
    for _ in range(6):
        cmd = [
            "avbtool",
            "add_hashtree_footer",
            "--image",
            str(img),
            "--partition_size",
            str(part_size),
            "--partition_name",
            part_name,
            "--hash_algorithm",
            "sha256",
            "--salt",
            SALT_EXT4,
            "--algorithm",
            "NONE",
            "--prop",
            f"com.android.build.{part_name}.os_version:{meta['os_version']}",
            "--prop",
            f"com.android.build.{part_name}.fingerprint:{meta['fingerprint']}",
            "--prop",
            f"com.android.build.{part_name}.security_patch:{meta['security_patch']}",
        ]
        if not has_fec:
            cmd.append("--do_not_generate_fec")
        res = run(cmd, check=False)
        if res.returncode == 0:
            return
        if "exceeds" in res.stderr or "too small" in res.stderr or "fits" in res.stderr:
            img.truncate(img_bytes)
            part_size += 1024 * 1024
        else:
            raise RuntimeError(f"avbtool add_hashtree_footer failed: {res.stderr}")
    raise RuntimeError(f"Failed sizing AVB footer for {part_name}")


def _replace_lineage_text(s: str) -> str:
    s = re.sub(r"Lineage\s+Recovery", "OrangeFox Recovery", s, flags=re.IGNORECASE)
    s = re.sub(r"Lineage\s*OS", "JomokOS", s, flags=re.IGNORECASE)
    s = re.sub(r"\bLineage\b", "JomokOS", s, flags=re.IGNORECASE)
    s = re.sub(r"CyanogenMod", "JomokOS", s, flags=re.IGNORECASE)
    return s


def _escape_android_xml_str(s: str) -> str:
    from xml.sax.saxutils import escape

    # Normalize aapt2 dump backslash escapes before re-escaping for Android XML
    s = s.replace('\\"', '"').replace("\\'", "'").replace("\\n", "\n").replace("\\t", "\t")
    s = s.replace("\\", "\\\\")
    s = s.replace("\n", "\\n").replace("\t", "\\t")
    s = s.replace("'", "\\'").replace('"', '\\"')
    if s.startswith(("@", "?")):
        s = "\\" + s
    return escape(s)


def _extract_aapt2_strings(apk_path: Path, keys: set[str]) -> dict[str, dict[str, str]]:
    """Extract {locale_qual: {res_name: value}} from APK via aapt2 dump resources."""
    out = run([str(BUILD_TOOLS_DIR / "aapt2"), "dump", "resources", str(apk_path)]).stdout
    by_locale: dict[str, dict[str, str]] = {}
    cur_name: str | None = None
    cur_loc: str | None = None
    buf: list[str] = []

    def _flush() -> None:
        nonlocal cur_loc, buf
        if cur_name and cur_loc is not None and buf:
            val = "\n".join(line.strip() if i > 0 else line for i, line in enumerate(buf))
            if val.endswith('"'):
                val = val[:-1]
            by_locale.setdefault(cur_loc, {})[cur_name] = val
        cur_loc = None
        buf = []

    res_re = re.compile(r"^\s*resource\s+0x[0-9a-fA-F]+\s+string/(\S+)\s*$")
    loc_re = re.compile(r'^\s*\(([^)]*)\)\s*"(.*)$')
    skip_locs = ("en-rXA", "ar-rXB", "-neuter", "-feminine", "-masculine")

    for line in out.splitlines():
        if cur_loc is not None:
            buf.append(line)
            stripped = line.rstrip()
            if stripped.endswith('"') and not stripped.endswith('\\"'):
                _flush()
            continue

        m_res = res_re.match(line)
        if m_res:
            name = m_res.group(1)
            cur_name = name if name in keys else None
            continue

        if cur_name:
            m_loc = loc_re.match(line)
            if m_loc:
                loc = m_loc.group(1).strip()
                if any(bad in loc for bad in skip_locs):
                    continue
                if re.match(r"^\s*resource\s+0x", line):
                    continue
                cur_loc = loc
                tail = m_loc.group(2)
                buf = [tail]
                stripped = tail.rstrip()
                if stripped.endswith('"') and not stripped.endswith('\\"'):
                    _flush()
            elif line.strip().startswith("type ") or line.strip().startswith("resource "):
                cur_name = None
    _flush()
    return by_locale


def _sign_apk_with_testkey(aligned_apk: Path, out_apk: Path, testkey_pem: Path, tmp_dir: Path) -> None:
    cert_pem = tmp_dir / "jomok_rro_cert.pem"
    key_pk8 = tmp_dir / "jomok_rro_key.pk8"
    if not cert_pem.exists() or not key_pk8.exists():
        run(
            [
                "openssl",
                "req",
                "-new",
                "-x509",
                "-key",
                str(testkey_pem),
                "-subj",
                "/CN=JomokOS Overlay/O=JomokOS/C=ID",
                "-days",
                "10000",
                "-sha256",
                "-out",
                str(cert_pem),
            ]
        )
        run(
            [
                "openssl",
                "pkcs8",
                "-topk8",
                "-nocrypt",
                "-in",
                str(testkey_pem),
                "-outform",
                "DER",
                "-out",
                str(key_pk8),
            ]
        )
    run(
        [
            str(BUILD_TOOLS_DIR / "apksigner"),
            "sign",
            "--key",
            str(key_pk8),
            "--cert",
            str(cert_pem),
            "--out",
            str(out_apk),
            str(aligned_apk),
        ]
    )


def _compile_static_rro(
    pkg_name: str,
    target_pkg: str,
    priority: int,
    strings_by_locale: dict[str, dict[str, str]],
    testkey_pem: Path,
    out_apk: Path,
    tmp_dir: Path,
) -> None:
    work = tmp_dir / f"rro_{pkg_name}"
    if work.exists():
        shutil.rmtree(work)
    res_dir = work / "res"
    res_dir.mkdir(parents=True)

    manifest = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android"\n'
        f'    package="{pkg_name}" android:versionCode="1" android:versionName="1.0">\n'
        '    <uses-sdk android:minSdkVersion="36" android:targetSdkVersion="36" />\n'
        '    <application android:hasCode="false" />\n'
        f'    <overlay android:targetPackage="{target_pkg}" android:isStatic="true" android:priority="{priority}" />\n'
        '</manifest>\n'
    )
    manifest_p = work / "AndroidManifest.xml"
    manifest_p.write_text(manifest, encoding="utf-8")

    def _write_res_tree(locs: dict[str, dict[str, str]]) -> None:
        if res_dir.exists():
            shutil.rmtree(res_dir)
        for loc, kv in locs.items():
            if not kv:
                continue
            d = res_dir / ("values" if loc == "" else f"values-{loc}")
            d.mkdir(parents=True, exist_ok=True)
            lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
            for k, v in sorted(kv.items()):
                lines.append(f'    <string name="{k}" formatted="false">{_escape_android_xml_str(v)}</string>')
            lines.append("</resources>")
            (d / "strings.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    filtered_locs = dict(strings_by_locale)
    flata = work / "res.flata"
    _write_res_tree(filtered_locs)
    res = run([str(BUILD_TOOLS_DIR / "aapt2"), "compile", "--dir", str(res_dir), "-o", str(flata)], check=False)
    if res.returncode != 0:
        # Drop any non-standard locale qualifier rejected by aapt2 (keep default + standard locales)
        valid_locs: dict[str, dict[str, str]] = {"": filtered_locs.get("", {})}
        for loc, kv in filtered_locs.items():
            if loc == "":
                continue
            probe_dir = work / "probe_res"
            shutil.rmtree(probe_dir, ignore_errors=True)
            d = probe_dir / f"values-{loc}"
            d.mkdir(parents=True)
            (d / "strings.xml").write_text('<?xml version="1.0" encoding="utf-8"?><resources><string name="p">x</string></resources>\n')
            pr = run([str(BUILD_TOOLS_DIR / "aapt2"), "compile", "--dir", str(probe_dir), "-o", str(work / "probe.flata")], check=False)
            if pr.returncode == 0:
                valid_locs[loc] = kv
        _write_res_tree(valid_locs)
        run([str(BUILD_TOOLS_DIR / "aapt2"), "compile", "--dir", str(res_dir), "-o", str(flata)])

    unaligned = work / "unaligned.apk"
    aligned = work / "aligned.apk"
    run(
        [
            str(BUILD_TOOLS_DIR / "aapt2"),
            "link",
            "--manifest",
            str(manifest_p),
            "-I",
            str(SDK_JAR),
            str(flata),
            "-o",
            str(unaligned),
        ]
    )
    run([str(BUILD_TOOLS_DIR / "zipalign"), "-f", "-P", "16", "4", str(unaligned), str(aligned)])
    _sign_apk_with_testkey(aligned, out_apk, testkey_pem, tmp_dir)


def build_jomok_overlays(work_imgs: Path, testkey_pem: Path, tmp_dir: Path) -> dict[str, Path]:
    """Generate static RRO APKs removing LineageOS branding + wiring Rust camera/gallery."""
    ov_dir = tmp_dir / "built_overlays"
    ov_dir.mkdir(parents=True, exist_ok=True)
    ext_dir = tmp_dir / "src_apks"
    ext_dir.mkdir(parents=True, exist_ok=True)

    run(["debugfs", "-R", f"dump /system/framework/org.lineageos.platform-res.apk {ext_dir / 'lp_res.apk'}", str(work_imgs / "system.img")])
    for name, remote in (
        ("Settings.apk", "/priv-app/Settings/Settings.apk"),
        ("LineageParts.apk", "/priv-app/LineageParts/LineageParts.apk"),
        ("LineageSetupWizard.apk", "/priv-app/LineageSetupWizard/LineageSetupWizard.apk"),
        ("LineageSettingsProvider.apk", "/priv-app/LineageSettingsProvider/LineageSettingsProvider.apk"),
    ):
        run(["debugfs", "-R", f"dump {remote} {ext_dir / name}", str(work_imgs / "system_ext.img")])

    specs = [
        (
            "JomokPlatformResOverlay.apk",
            "org.jomokos.overlay.platformres",
            "lineageos.platform",
            ext_dir / "lp_res.apk",
            {
                "lineage_api_level",
                "lineage_updates",
                "lineage_version",
                "lineageos_system_label",
                "permdesc_useHardwareFramework",
                "permdesc_writeSecureSettings",
                "permdesc_writeSettings",
                "permlab_writeSecureSettings",
                "permlab_writeSettings",
            },
            {},
        ),
        (
            "JomokSettingsBrandOverlay.apk",
            "org.jomokos.overlay.settings",
            "com.android.settings",
            ext_dir / "Settings.apk",
            {"lineagelicense_title"},
            {},
        ),
        (
            "JomokPartsBrandOverlay.apk",
            "org.jomokos.overlay.lineageparts",
            "org.lineageos.lineageparts",
            ext_dir / "LineageParts.apk",
            {
                "anonymous_statistics_summary",
                "anonymous_statistics_title",
                "anonymous_statistics_warning",
                "egg_title",
                "lineageparts_title",
                "privacy_settings_category",
                "trust_feature_security_patches_explain",
            },
            {"stats_lineage_url": "http://127.0.0.1/disabled"},
        ),
        (
            "JomokSetupBrandOverlay.apk",
            "org.jomokos.overlay.setupwizard",
            "org.lineageos.setupwizard",
            ext_dir / "LineageSetupWizard.apk",
            {
                "os_name",
                "setup_services",
                "update_recovery_description",
                "update_recovery_setting",
                "update_recovery_title",
            },
            {"services_privacy_policy_uri": "https://jomokos.org/legal"},
        ),
        (
            "JomokLineageSettingsOverlay.apk",
            "org.jomokos.overlay.lineagesettings",
            "org.lineageos.lineagesettings",
            ext_dir / "LineageSettingsProvider.apk",
            {"app_name"},
            {},
        ),
    ]

    built: dict[str, Path] = {}
    for fname, pkg, target_pkg, src_apk, keys, forced in specs:
        by_loc = _extract_aapt2_strings(src_apk, keys)
        rewritten: dict[str, dict[str, str]] = {}
        for loc, kv in by_loc.items():
            rewritten[loc] = {k: _replace_lineage_text(v) for k, v in kv.items()}
        if forced:
            rewritten.setdefault("", {}).update(forced)
        out_apk = ov_dir / fname
        _compile_static_rro(pkg, target_pkg, 9999, rewritten, testkey_pem, out_apk, tmp_dir)
        built[fname] = out_apk

    _compile_static_rro(
        "org.lineageos.aperture.frameworksbaseoverlay",
        "android",
        10,
        {"": {"config_defaultQrCodeComponent": "org.lineageos.aperture.jomokcam/org.lineageos.aperture.QrScannerActivity"}},
        testkey_pem,
        ov_dir / "ApertureFrameworksBaseOverlay.apk",
        tmp_dir,
    )
    built["ApertureFrameworksBaseOverlay.apk"] = ov_dir / "ApertureFrameworksBaseOverlay.apk"

    _compile_static_rro(
        "org.lineageos.glimpse.frameworksbaseoverlay",
        "android",
        10,
        {"": {"config_systemGallery": "org.lineageos.glimpse.galleryjomok"}},
        testkey_pem,
        ov_dir / "GlimpseFrameworksBaseOverlay.apk",
        tmp_dir,
    )
    built["GlimpseFrameworksBaseOverlay.apk"] = ov_dir / "GlimpseFrameworksBaseOverlay.apk"
    return built


def install_rust_apps_and_gamespace(product_img: Path, root_dir: Path, tmp_dir: Path) -> int:
    """Replace 9 stock product/app packages with Rust APKs and install JomokGameSpace priv-app."""
    rust_apps = [
        ("Aperture", RUST_APPS_DIR / "android_packages_apps_Aperture/app/build/outputs/apk/debug/app-debug.apk"),
        ("ApertureLensLauncher", RUST_APPS_DIR / "android_packages_apps_Aperture/lens_launcher/build/outputs/apk/debug/lens_launcher-debug.apk"),
        ("Camelot", RUST_APPS_DIR / "android_packages_apps_Camelot/app/build/outputs/apk/debug/app-debug.apk"),
        ("DeskClock", root_dir / "prebuilt/apks/DeskClock-debug.apk"),
        ("ExactCalculator", RUST_APPS_DIR / "android_packages_apps_ExactCalculator/build/outputs/apk/debug/ExactCalculator-debug.apk"),
        ("Glimpse", RUST_APPS_DIR / "android_packages_apps_Glimpse/app/build/outputs/apk/debug/app-debug.apk"),
        ("Recorder", RUST_APPS_DIR / "android_packages_apps_Recorder/app/build/outputs/apk/debug/app-debug.apk"),
        ("Twelve", RUST_APPS_DIR / "android_packages_apps_Twelve/app/build/outputs/apk/debug/app-debug.apk"),
        ("LatinIME", RUST_APPS_DIR / "android_packages_inputmethods_LatinIME/build/outputs/apk/debug/LatinIME-debug.apk"),
    ]
    gamespace_apk = root_dir / "prebuilt/apks/JomokGameSpace.apk"
    if not gamespace_apk.exists():
        raise RuntimeError(f"Missing built JomokGameSpace APK: {gamespace_apk}")

    rm_cmds: list[str] = []
    for app_dir, apk_path in [*rust_apps]:
        if not apk_path.exists():
            raise RuntimeError(f"Missing Rust APK for {app_dir}: {apk_path}")
        run([str(BUILD_TOOLS_DIR / "zipalign"), "-c", "-P", "16", "4", str(apk_path)])
        collect_rm_commands(product_img, f"/app/{app_dir}", rm_cmds)
    collect_rm_commands(product_img, "/priv-app/JomokGameSpace", rm_cmds)
    if rm_cmds:
        run(["debugfs", "-w", str(product_img)], stdin_text="\n".join(rm_cmds) + "\n")

    for app_dir, apk_path in rust_apps:
        write_bytes_in_img(
            product_img,
            f"/app/{app_dir}/{app_dir}.apk",
            apk_path.read_bytes(),
            tmp_dir,
            uid=0,
            gid=0,
            full_mode="0100644",
            selinux_bytes=b"u:object_r:system_file:s0\x00",
        )

    run([str(BUILD_TOOLS_DIR / "zipalign"), "-c", "-P", "16", "4", str(gamespace_apk)])
    write_bytes_in_img(
        product_img,
        "/priv-app/JomokGameSpace/JomokGameSpace.apk",
        gamespace_apk.read_bytes(),
        tmp_dir,
        uid=0,
        gid=0,
        full_mode="0100644",
        selinux_bytes=b"u:object_r:system_file:s0\x00",
    )

    xml_entries = {
        "/etc/sysconfig/com.android.deskclock_allowlist.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <allow-in-power-save package="com.android.deskclock.jammok" />\n'
            '</config>\n'
        ),
        "/etc/default-permissions/com.android.deskclock_default-permissions.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<exceptions>\n'
            '    <exception package="com.android.deskclock.jammok">\n'
            '        <permission name="android.permission.POST_NOTIFICATIONS" fixed="false"/>\n'
            '    </exception>\n'
            '</exceptions>\n'
        ),
        "/etc/sysconfig/preinstalled-packages-org.lineageos.aperture.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <install-in-user-type package="org.lineageos.aperture.jomokcam">\n'
            '        <install-in user-type="FULL" />\n'
            '        <install-in user-type="PROFILE" />\n'
            '        <do-not-install-in user-type="android.os.usertype.profile.CLONE" />\n'
            '    </install-in-user-type>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/initial-package-stopped-states-org.lineageos.aperture.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <initial-package-state package="org.lineageos.aperture.jomokcam" stopped="false"/>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/preinstalled-packages-org.lineageos.glimpse.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <install-in-user-type package="org.lineageos.glimpse.galleryjomok">\n'
            '        <install-in user-type="FULL" />\n'
            '        <install-in user-type="PROFILE" />\n'
            '        <do-not-install-in user-type="android.os.usertype.profile.CLONE" />\n'
            '    </install-in-user-type>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/initial-package-stopped-states-org.lineageos.glimpse.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <initial-package-state package="org.lineageos.glimpse.galleryjomok" stopped="false"/>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/preinstalled-packages-org.lineageos.twelve.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <install-in-user-type package="org.lineageos.twelve.jmkplayer">\n'
            '        <install-in user-type="FULL" />\n'
            '        <install-in user-type="PROFILE" />\n'
            '        <do-not-install-in user-type="android.os.usertype.profile.CLONE" />\n'
            '    </install-in-user-type>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/initial-package-stopped-states-org.lineageos.twelve.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <initial-package-state package="org.lineageos.twelve.jmkplayer" stopped="false"/>\n'
            '</config>\n'
        ),
        "/etc/permissions/privapp-permissions-org.jomokos.gamespace.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<permissions>\n'
            '    <privapp-permissions package="org.jomokos.gamespace">\n'
            '        <permission name="android.permission.ACCESS_FPS_COUNTER" />\n'
            '        <permission name="android.permission.MANAGE_GAME_MODE" />\n'
            '        <permission name="android.permission.MANAGE_GAME_ACTIVITY" />\n'
            '        <permission name="android.permission.REAL_GET_TASKS" />\n'
            '        <permission name="android.permission.PACKAGE_USAGE_STATS" />\n'
            '        <permission name="android.permission.SYSTEM_ALERT_WINDOW" />\n'
            '        <permission name="android.permission.WRITE_SECURE_SETTINGS" />\n'
            '    </privapp-permissions>\n'
            '</permissions>\n'
        ),
        "/etc/default-permissions/org.jomokos.gamespace_default-permissions.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<exceptions>\n'
            '    <exception package="org.jomokos.gamespace">\n'
            '        <permission name="android.permission.POST_NOTIFICATIONS" fixed="false"/>\n'
            '    </exception>\n'
            '</exceptions>\n'
        ),
        "/etc/sysconfig/preinstalled-packages-org.jomokos.gamespace.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <install-in-user-type package="org.jomokos.gamespace">\n'
            '        <install-in user-type="FULL" />\n'
            '        <install-in user-type="PROFILE" />\n'
            '        <do-not-install-in user-type="android.os.usertype.profile.CLONE" />\n'
            '    </install-in-user-type>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/initial-package-stopped-states-org.jomokos.gamespace.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <initial-package-state package="org.jomokos.gamespace" stopped="false"/>\n'
            '</config>\n'
        ),
        "/etc/sysconfig/org.jomokos.gamespace_allowlist.xml": (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <allow-in-power-save package="org.jomokos.gamespace" />\n'
            '</config>\n'
        ),
    }
    for rpath, body in xml_entries.items():
        write_bytes_in_img(
            product_img,
            rpath,
            body.encode("utf-8"),
            tmp_dir,
            uid=0,
            gid=0,
            full_mode="0100644",
            selinux_bytes=b"u:object_r:system_file:s0\x00",
        )
    return len(rust_apps) + 1


def build_recovery_flashable_zip(out_pkg: Path, out_imgs: Path) -> Path:
    """Create OrangeFox R12.0 flashable ZIP (JomokOS-23.2-topaz-RECOVERY.zip)."""
    zip_path = out_pkg / "JomokOS-23.2-topaz-RECOVERY.zip"
    zstd_bin = shutil.which("zstd")
    if not zstd_bin:
        raise RuntimeError("Host zstd binary not found")

    sizes_lines = [f"{p} {(out_imgs / f'{p}.img').stat().st_size}" for p in DYNAMIC_PARTITIONS]
    update_binary = r"""#!/sbin/sh
# JomokOS 23.2 Custom Recovery Flashable Installer (OrangeFox R12.0 / topaz Virtual A/B)
OUTFD="$2"
ZIPFILE="$3"

ui_print() {
  if [ -n "$OUTFD" ] && [ -e "/proc/self/fd/$OUTFD" ]; then
    printf "ui_print %s\nui_print\n" "$1" >&"$OUTFD"
  else
    echo "$1"
  fi
}

abort() {
  ui_print "! ERROR: $1"
  exit 1
}

ui_print "==========================================="
ui_print "         JomokOS 23.2 (topaz) Installer    "
ui_print "   Rust Apps • JomokGameSpace • GPU OC     "
ui_print "==========================================="

DEV="$(getprop ro.product.device)"
[ -z "$DEV" ] && DEV="$(getprop ro.build.product)"
[ -z "$DEV" ] && DEV="$(getprop ro.product.vendor.device)"
ui_print "- Device detected: ${DEV:-unknown}"
if [ -n "$DEV" ] && [ "$DEV" != "topaz" ]; then
  abort "ROM ini khusus Redmi Note 12 4G NFC (topaz), bukan '$DEV'!"
fi

UNZIP_MODE=""
UNZIP_BIN=""
for cand in "/sbin/busybox" "/system/bin/unzip" "$(command -v unzip 2>/dev/null || true)"; do
  [ -z "$cand" ] && continue
  if [ "$(basename "$cand")" = "busybox" ]; then
    if "$cand" unzip -p "$ZIPFILE" META-INF/com/google/android/updater-script >/dev/null 2>&1; then
      UNZIP_MODE="busybox"
      UNZIP_BIN="$cand"
      break
    fi
  elif "$cand" -p "$ZIPFILE" META-INF/com/google/android/updater-script >/dev/null 2>&1; then
    UNZIP_MODE="unzip"
    UNZIP_BIN="$cand"
    break
  fi
done
[ -z "$UNZIP_MODE" ] && abort "Tool unzip -p tidak tersedia di recovery ini."

extract_entry() {
  if [ "$UNZIP_MODE" = "busybox" ]; then
    "$UNZIP_BIN" unzip -p "$ZIPFILE" "$1"
  else
    "$UNZIP_BIN" -p "$ZIPFILE" "$1"
  fi
}

ZSTD_CMD=""
for cand in "/sbin/zstd" "/system/bin/zstd" "$(command -v zstd 2>/dev/null || true)"; do
  if [ -x "$cand" ]; then
    ZSTD_CMD="$cand"
    break
  fi
done
[ -z "$ZSTD_CMD" ] && abort "Binary zstd tidak ditemukan di recovery (gunakan OrangeFox R12.0)."

command -v lptools >/dev/null 2>&1 || abort "lptools tidak ditemukan."
command -v bootctl >/dev/null 2>&1 || abort "bootctl tidak ditemukan."

SLOT_SUFFIX="$(getprop ro.boot.slot_suffix)"
SLOT_NUM="$(bootctl get-current-slot 2>/dev/null || true)"
if [ -z "$SLOT_SUFFIX" ]; then
  if [ "$SLOT_NUM" = "1" ]; then SLOT_SUFFIX="_b"; else SLOT_SUFFIX="_a"; fi
fi
if [ -z "$SLOT_NUM" ]; then
  if [ "$SLOT_SUFFIX" = "_b" ]; then SLOT_NUM="1"; else SLOT_NUM="0"; fi
fi
ui_print "- Flashing slot aktif: ${SLOT_SUFFIX} (slot index ${SLOT_NUM})"

ui_print "- Unmount partisi sistem..."
for mp in /system_root /system /system_ext /product /vendor /odm /vendor_dlkm /system_dlkm /mnt/system /mnt/vendor; do
  umount "$mp" >/dev/null 2>&1 || true
done

lptools clear-cow >/dev/null 2>&1 || true

for part in odm product system system_dlkm system_ext vendor vendor_dlkm mi_ext my_product; do
  lptools unmap "${part}${SLOT_SUFFIX}" >/dev/null 2>&1 || dmctl delete "${part}${SLOT_SUFFIX}" >/dev/null 2>&1 || true
done
lptools remove "mi_ext${SLOT_SUFFIX}" >/dev/null 2>&1 || true
lptools remove "my_product${SLOT_SUFFIX}" >/dev/null 2>&1 || true

ui_print "- Menyiapkan ukuran partisi dinamis..."
SIZES_FILE="/tmp/jomok_sizes.txt"
extract_entry images/sizes.txt > "$SIZES_FILE" || abort "Gagal membaca images/sizes.txt"

while read -r part sz; do
  [ -z "$part" ] && continue
  lptools resize "${part}${SLOT_SUFFIX}" 4096 >/dev/null 2>&1 || true
done < "$SIZES_FILE"

while read -r part sz; do
  [ -z "$part" ] && continue
  ui_print "  * Resize/create ${part}${SLOT_SUFFIX} (${sz} bytes)"
  lptools resize "${part}${SLOT_SUFFIX}" "$sz" >/dev/null 2>&1 || lptools create "${part}${SLOT_SUFFIX}" "$sz" || abort "Gagal mengalokasikan ${part}${SLOT_SUFFIX}"
  lptools map "${part}${SLOT_SUFFIX}" >/dev/null 2>&1 || abort "Gagal map ${part}${SLOT_SUFFIX}"
  n=0
  while [ ! -b "/dev/block/mapper/${part}${SLOT_SUFFIX}" ] && [ "$n" -lt 25 ]; do
    sleep 0.2
    n=$((n + 1))
  done
  [ -b "/dev/block/mapper/${part}${SLOT_SUFFIX}" ] || abort "Device mapper /dev/block/mapper/${part}${SLOT_SUFFIX} tidak muncul"
done < "$SIZES_FILE"
rm -f "$SIZES_FILE"

flash_zst_stream() {
  entry="$1"
  dst="$2"
  rm -f /tmp/.jomok_pipe_err
  ( extract_entry "$entry" || touch /tmp/.jomok_pipe_err ) | "$ZSTD_CMD" -dc > "$dst" || touch /tmp/.jomok_pipe_err
  [ -f /tmp/.jomok_pipe_err ] && abort "Gagal mengekstrak/menulis $entry ke $dst"
}

ui_print "- Flashing partisi dinamis (zstd stream)..."
for part in odm product system system_dlkm system_ext vendor vendor_dlkm; do
  ui_print "  * Flashing ${part}${SLOT_SUFFIX}..."
  flash_zst_stream "images/${part}.img.zst" "/dev/block/mapper/${part}${SLOT_SUFFIX}"
done

ui_print "- Flashing kernel, DTBO, vendor_boot OC, vbmeta, OrangeFox recovery..."
for part in boot dtbo init_boot recovery vendor_boot vbmeta vbmeta_system; do
  BLK="/dev/block/by-name/${part}${SLOT_SUFFIX}"
  [ -e "$BLK" ] || BLK="/dev/block/bootdevice/by-name/${part}${SLOT_SUFFIX}"
  [ -e "$BLK" ] || abort "Block device ${part}${SLOT_SUFFIX} tidak ditemukan"
  ui_print "  * Flashing ${part}${SLOT_SUFFIX}..."
  flash_zst_stream "images/${part}.img.zst" "$BLK"
done

sync
bootctl set-active-boot-slot "$SLOT_NUM" >/dev/null 2>&1 || true

ui_print "==========================================="
ui_print "   JomokOS 23.2 selesai di-flash!          "
ui_print "   Jika pindah dari MIUI/HyperOS/ROM lain, "
ui_print "   lakukan Wipe -> Format Data (ketik yes)."
ui_print "==========================================="
exit 0
"""

    with tempfile.TemporaryDirectory() as ztd:
        ztd_p = Path(ztd)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            ub_info = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
            ub_info.compress_type = zipfile.ZIP_STORED
            ub_info.external_attr = 0o100755 << 16
            zf.writestr(ub_info, update_binary.encode("utf-8"))
            zf.writestr(
                "META-INF/com/google/android/updater-script",
                b"# JomokOS 23.2 Flashable Custom Recovery Package\n",
                compress_type=zipfile.ZIP_STORED,
            )
            zf.writestr("images/sizes.txt", ("\n".join(sizes_lines) + "\n").encode("utf-8"), compress_type=zipfile.ZIP_STORED)

            for part in ALL_PARTITIONS:
                src_img = out_imgs / f"{part}.img"
                zst_out = ztd_p / f"{part}.img.zst"
                run([zstd_bin, "-T0", "-9", "-f", str(src_img), "-o", str(zst_out)])
                zf.write(zst_out, f"images/{part}.img.zst", compress_type=zipfile.ZIP_STORED)
                zst_out.unlink()

    print(f"[ZIP] Built recovery flashable zip: {zip_path.name} ({zip_path.stat().st_size / (1024*1024):.1f} MiB)")
    return zip_path


def ensure_work_images(root_dir: Path, work_imgs: Path, required_parts: list[str]) -> None:
    missing = [p for p in required_parts if not (work_imgs / f"{p}.img").exists()]
    if not missing:
        return
    zips = [z for z in sorted((root_dir / "upstream").glob("*.zip")) if "OrangeFox" not in z.name]
    if not zips:
        raise RuntimeError(f"Missing work images {missing} and no base ROM zip found in {root_dir / 'upstream'}")
    venv_py = root_dir / ".venv" / "bin" / "python"
    py_exe = str(venv_py if venv_py.exists() else "python3")
    unpacker = root_dir / "scripts" / "payload_unpacker.py"
    print(f"[UNPACK] Restoring {len(missing)} base partition(s) from {zips[0].name}...")
    subprocess.run([py_exe, str(unpacker), str(zips[0]), str(work_imgs), "--partitions", *missing], check=True)


def write_flash_docs(out_pkg: Path) -> None:
    flash_sh = r"""#!/usr/bin/env bash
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
      cat <<'EOF'
Usage: ./flash_fastboot.sh [--wipe] [--all-slots]
  --wipe, -w     Wipe userdata & metadata (wajib jika pindah dari MIUI/HyperOS atau ROM lain)
  --all-slots    Flash partisi boot/recovery/vbmeta ke kedua slot A/B
EOF
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 1
      ;;
  esac
done

command -v fastboot >/dev/null 2>&1 || { echo "ERROR: fastboot tidak ditemukan di PATH" >&2; exit 1; }

echo "[1/5] Verifikasi SHA-256..."
(cd "$SCRIPT_DIR" && sha256sum -c SHA256SUMS)

echo "[2/5] Memeriksa perangkat fastboot..."
fastboot devices
PRODUCT="$(fastboot getvar product 2>&1 | awk -F': ' '/^product:/{print $2}' | tr -d '\r')"
CUR_SLOT="$(fastboot getvar current-slot 2>&1 | awk -F': ' '/^current-slot:/{print $2}' | tr -d '\r')"
echo "Terdeteksi product='${PRODUCT:-unknown}', current-slot='${CUR_SLOT:-unknown}'"
if [[ -n "$PRODUCT" && "$PRODUCT" != *"topaz"* && "$PRODUCT" != *"tapas"* ]]; then
  echo "PERINGATAN: product '$PRODUCT' bukan 'topaz'. Tekan Ctrl+C dalam 5 detik untuk batal..."
  sleep 5
fi

echo "[3/5] Flashing bootloader / kernel / OrangeFox recovery / AVB..."
for part in boot dtbo init_boot recovery vendor_boot vbmeta vbmeta_system; do
  fastboot $SLOT_ARG flash "$part" "$IMG_DIR/${part}.img"
done

echo "[4/5] Reboot ke userspace fastbootd (OrangeFox fastbootd)..."
fastboot reboot fastboot

echo "Menunggu fastbootd..."
until fastboot getvar is-userspace 2>&1 | grep -qi "yes"; do
  sleep 1
done

fastboot snapshot-update cancel 2>/dev/null || true

echo "[5/5] Flashing partisi logikal dinamis JomokOS..."
for part in odm product system system_dlkm system_ext vendor vendor_dlkm; do
  fastboot flash "$part" "$IMG_DIR/${part}.img"
done

if [[ "$WIPE_DATA" -eq 1 ]]; then
  echo "Wipe userdata (-w)..."
  fastboot -w
fi

echo "Selesai! Tips: masuk OrangeFox Recovery lalu flash addons/OrangeFox-R12.0-topaz.zip sekali untuk pasang FoxFiles permanen."
fastboot reboot
"""
    flash_bat = r"""@echo off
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
"""
    readme = """# JomokOS 23.2 — Redmi Note 12 4G NFC (`topaz`)

Custom ROM Android 16 super ringan, performa tinggi, font Times New Roman (Liberation Serif), overclock GPU/WALT/DDR (`jomok-oc`), aplikasi bawaan berbasis Rust, **JomokGameSpace** (Game Mode + Real-time FPS Counter), serta **OrangeFox Recovery R12.0** bawaan.

## Fitur Utama
- **Bebas Branding LineageOS:** Tentang Ponsel (*About phone*) dan overlay sistem bersih dengan identitas **JomokOS**.
- **Video Boot Animation & Times New Roman:** Video boot kustom JomokOS (`/product/media/bootanimation.zip`) serta Liberation Serif di seluruh UI & WebView.
- **Aplikasi Rust Pengganti Bawaan:** `JomokCam` (Aperture + LensLauncher), `JomokViewer` (Camelot), `JaMMok` (DeskClock), `CalculMok` (ExactCalculator), `GalleryJomok` (Glimpse), `JomokRecorder`, `JMKPlayer` (Twelve), dan `JomokBoard` (LatinIME keyboard).
- **JomokGameSpace (Rust JNI + FPS Counter & Game Mode):** Deteksi otomatis game yang dibuka, overlay FPS real-time via `TaskFpsCallback` + suhu/CPU/RAM via Rust JNI, mode Performa/Extreme OC, blokir Heads-Up & Edge Back Gesture saat bermain.
- **Overclock, Memori & Termal (`jomok-oc` / `jomok-ctl`):** Unlock GPU Adreno 610 hingga **1260 MHz** pada `vendor_boot` DTB, WALT tuning, ZRAM `zstd`, Hi-Res 24-bit Wired PCM, Low-Latency Wi-Fi, OpenSSH.

## Cara Flash via Custom Recovery (OrangeFox R12.0) — Direkomendasikan
1. Pastikan **Bootloader sudah Unlocked** dan HP sudah menggunakan OrangeFox Recovery R12.0 (`topaz`) + firmware HyperOS OS2.
2. Salin `JomokOS-23.2-topaz-RECOVERY.zip` ke Internal Storage / MicroSD / USB OTG.
3. Di OrangeFox, pilih `JomokOS-23.2-topaz-RECOVERY.zip` lalu **Swipe to Install**.
4. Jika pindah dari MIUI/HyperOS atau ROM lain, lakukan **Wipe -> Format Data** (ketik `yes`), lalu **Reboot System**.
5. Setelah masuk sistem, jalankan (opsional via ADB/Termux root): `su -c "jomok-ctl apply-defaults"` untuk menerapkan AMOLED Pitch Black, animasi `0.25x`, serta set `JomokBoard` default.
"""
    if (out_pkg / "images").exists():
        sh_path = out_pkg / "flash_fastboot.sh"
        sh_path.write_text(flash_sh)
        sh_path.chmod(0o755)
        (out_pkg / "flash_fastboot.bat").write_text(flash_bat)
    (out_pkg / "README_FLASH.md").write_text(readme)


def build(root_dir: Path, clean_work: bool = False, boot_video: Path | None = None, zip_only: bool = False) -> None:
    tools_dir = root_dir / ".tools"
    if tools_dir.exists():
        os.environ["PATH"] = f"{tools_dir}{os.pathsep}{os.environ.get('PATH', '')}"

    work_imgs = root_dir / "work" / "images"
    configs = root_dir / "configs"
    out_pkg = root_dir / "out" / "JomokOS-23.2-topaz"
    out_imgs = out_pkg / "images"
    out_addons = out_pkg / "addons"
    out_imgs.mkdir(parents=True, exist_ok=True)

    debloat_cfg = json.loads((configs / "debloat_list.json").read_text())
    props_cfg = json.loads((configs / "perf_props.json").read_text())
    perf_snippet = (configs / "vendor_kernel_perf.sh").read_text()
    jomok_oc_bytes = (configs / "jomok-oc").read_bytes()
    testkey_pem = configs / "testkey_rsa4096.pem"
    ofox_zip = root_dir / "upstream" / "OrangeFox-R12.0-topaz.zip"

    font_label, font_files = resolve_times_fonts(configs)
    font_names = {k: p.name for k, p in font_files.items()}
    print(f"[FONT] Selected serif family: {font_label} -> {list(font_names.values())}")

    passthrough_parts = [
        "boot",
        "dtbo",
        "init_boot",
        "odm",
        "system_dlkm",
        "vendor_dlkm",
    ]
    modified_parts = ["system", "product", "system_ext", "vendor"]
    needed_work = [*passthrough_parts, *modified_parts, "vendor_boot"]
    ensure_work_images(root_dir, work_imgs, needed_work)

    for p in passthrough_parts:
        src = work_imgs / f"{p}.img"
        dst = out_imgs / f"{p}.img"
        shutil.copy2(src, dst)
        print(f"[COPY] {p}.img -> {dst.stat().st_size / (1024*1024):.1f} MiB")

    with tempfile.TemporaryDirectory() as tmp_s:
        tmp_dir = Path(tmp_s)

        # 1. OrangeFox Recovery + GPU Overclock vendor_boot + JomokOS Static RRO Overlays
        prepare_orangefox_recovery(ofox_zip, out_imgs / "recovery.img", out_addons, testkey_pem)
        patch_vendor_boot_oc(work_imgs / "vendor_boot.img", out_imgs / "vendor_boot.img", testkey_pem, tmp_dir)
        built_overlays = build_jomok_overlays(work_imgs, testkey_pem, tmp_dir)
        print(f"[BRAND] Compiled {len(built_overlays)} JomokOS static RRO overlays")

        # 2. Debloat, brand, font-patch, tune, shrink & AVB sign ext4 partitions
        for p in modified_parts:
            src = work_imgs / f"{p}.img"
            dst = out_imgs / f"{p}.img"
            shutil.copy2(src, dst)
            orig_mb = dst.stat().st_size / (1024 * 1024)
            run(["avbtool", "erase_footer", "--image", str(dst)])

            rm_paths = debloat_cfg.get(p, [])
            if rm_paths:
                cmds: list[str] = []
                removed = 0
                for rp in rm_paths:
                    if collect_rm_commands(dst, rp, cmds):
                        removed += 1
                if cmds:
                    run(["debugfs", "-w", str(dst)], stdin_text="\n".join(cmds) + "\n")
                print(f"[DEBLOAT] {p}: removed {removed} targets")

            if p in props_cfg:
                prop_path = props_cfg[p]["path"]
                orig_prop = read_file_from_img(dst, prop_path)
                new_prop = update_prop_text(orig_prop, props_cfg[p]["props"])
                replace_file_in_img(dst, prop_path, new_prop, tmp_dir)
                print(f"[PROPS] {p}:{prop_path} updated ({len(props_cfg[p]['props'])} keys)")

            if p == "system":
                for _, ttf in font_files.items():
                    write_bytes_in_img(
                        dst,
                        f"/system/fonts/{ttf.name}",
                        ttf.read_bytes(),
                        tmp_dir,
                        uid=0,
                        gid=0,
                        full_mode="0100644",
                        selinux_bytes=b"u:object_r:system_file:s0\x00",
                    )
                fb_new = patch_font_fallback_xml(read_file_from_img(dst, "/system/etc/font_fallback.xml"), font_names)
                replace_file_in_img(dst, "/system/etc/font_fallback.xml", fb_new, tmp_dir)
                fx_new = patch_fonts_xml(read_file_from_img(dst, "/system/etc/fonts.xml"), font_names)
                replace_file_in_img(dst, "/system/etc/fonts.xml", fx_new, tmp_dir)
                for helper_name, wrapper_body in (
                    ("jomok-oc", jomok_oc_bytes),
                    ("jomok-ctl", b'#!/system/bin/sh\nexec /system/bin/jomok-oc "$@"\n'),
                    ("jomok-desktop", b'#!/system/bin/sh\nexec /system/bin/jomok-oc desktop "$@"\n'),
                    ("jomok-deskcast", b'#!/system/bin/sh\nexec /system/bin/jomok-oc deskcast "$@"\n'),
                ):
                    write_bytes_in_img(
                        dst,
                        f"/system/bin/{helper_name}",
                        wrapper_body,
                        tmp_dir,
                        uid=0,
                        gid=2000,
                        full_mode="0100755",
                        selinux_bytes=b"u:object_r:system_file:s0\x00",
                    )
                print("[CUSTOM] system: installed Times serif fonts, patched font XMLs, added jomok-{oc,ctl,desktop,deskcast}")

            elif p == "product":
                for _, ttf in font_files.items():
                    write_bytes_in_img(
                        dst,
                        f"/fonts/{ttf.name}",
                        ttf.read_bytes(),
                        tmp_dir,
                        uid=0,
                        gid=0,
                        full_mode="0100644",
                        selinux_bytes=b"u:object_r:system_file:s0\x00",
                    )
                fc_new = patch_fonts_customization_xml(
                    read_file_from_img(dst, "/etc/fonts_customization.xml"), font_names
                )
                replace_file_in_img(dst, "/etc/fonts_customization.xml", fc_new, tmp_dir)
                trimmed_audio = trim_product_audio(dst)
                vid = boot_video if boot_video is not None else DEFAULT_BOOT_VIDEO
                if vid.exists():
                    ba_bytes = build_video_bootanimation_zip(vid)
                    ba_src = f"video {vid.name}"
                else:
                    ba_bytes = build_bootanimation_zip(font_files["bold"], font_files["italic"])
                    ba_src = "fallback static Times pulse"
                write_bytes_in_img(dst, "/media/bootanimation.zip", ba_bytes, tmp_dir)
                app_cnt = install_rust_apps_and_gamespace(dst, root_dir, tmp_dir)
                for ov_name, ov_apk in built_overlays.items():
                    write_bytes_in_img(
                        dst,
                        f"/overlay/{ov_name}",
                        ov_apk.read_bytes(),
                        tmp_dir,
                        uid=0,
                        gid=0,
                        full_mode="0100644",
                        selinux_bytes=b"u:object_r:system_file:s0\x00",
                    )
                print(
                    f"[CUSTOM] product: patched fonts_customization.xml, trimmed {trimmed_audio} extra audio files, "
                    f"generated bootanimation ({ba_src}, {len(ba_bytes)//1024} KiB), installed {app_cnt} Rust/GameSpace APKs "
                    f"& {len(built_overlays)} static overlays"
                )

            elif p == "vendor":
                pb_path = "/bin/init.kernel.post_boot-bengal.sh"
                pb_new = patch_post_boot_bengal(read_file_from_img(dst, pb_path), perf_snippet)
                replace_file_in_img(dst, pb_path, pb_new, tmp_dir)

                rc_path = "/etc/init/hw/init.qti.kernel.rc"
                rc_new = patch_qti_kernel_rc(read_file_from_img(dst, rc_path))
                replace_file_in_img(dst, rc_path, rc_new, tmp_dir)

                qdma_path = "/etc/init/init.qdmastats.rc"
                replace_file_in_img(
                    dst, qdma_path, disable_rc_service(read_file_from_img(dst, qdma_path), "vendor.qcc-trd"), tmp_dir
                )
                qcc_path = "/etc/init/init.qccvendor.rc"
                replace_file_in_img(
                    dst, qcc_path, disable_rc_service(read_file_from_img(dst, qcc_path), "vendor.qcc-vendor"), tmp_dir
                )
                wfdv_path = "/etc/init/wfdvndservice.rc"
                replace_file_in_img(
                    dst, wfdv_path, disable_rc_service(read_file_from_img(dst, wfdv_path), "wfdvndservice"), tmp_dir
                )
                wcnss_path = "/etc/wifi/WCNSS_qcom_cfg.ini"
                wcnss_new = patch_wcnss_wifi_cfg(read_file_from_img(dst, wcnss_path))
                replace_file_in_img(dst, wcnss_path, wcnss_new, tmp_dir)

                ap_path = "/etc/audio/audio_policy_configuration.xml"
                ap_new = patch_audio_policy_hires(read_file_from_img(dst, ap_path))
                replace_file_in_img(dst, ap_path, ap_new, tmp_dir)

                print(
                    "[TUNING] vendor: patched SM6225 OC/zstd post_boot, kernel rc, Wi-Fi low-latency ini, "
                    "Hi-Res 24-bit Wired PCM, disabled QCC & WFD vendor services"
                )

            shrink_and_add_avb(dst, p)
            new_mb = dst.stat().st_size / (1024 * 1024)
            print(f"[PACK] {p}.img: {orig_mb:.1f} MiB -> {new_mb:.1f} MiB (saved {orig_mb - new_mb:.1f} MiB)")

        # 3. Rebuild vbmeta_system.img and vbmeta.img (flags=3, testkey_rsa4096.pem)
        pubkey_file = tmp_dir / "testkey_rsa4096.pub"
        run(["avbtool", "extract_public_key", "--key", str(testkey_pem), "--output", str(pubkey_file)])

        vbmeta_sys = out_imgs / "vbmeta_system.img"
        run(
            [
                "avbtool",
                "make_vbmeta_image",
                "--output",
                str(vbmeta_sys),
                "--algorithm",
                "SHA256_RSA4096",
                "--key",
                str(testkey_pem),
                "--rollback_index",
                ROLLBACK_INDEX,
                "--include_descriptors_from_image",
                str(out_imgs / "product.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "system.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "system_dlkm.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "system_ext.img"),
                "--padding_size",
                "4096",
            ]
        )

        vbmeta = out_imgs / "vbmeta.img"
        run(
            [
                "avbtool",
                "make_vbmeta_image",
                "--output",
                str(vbmeta),
                "--algorithm",
                "SHA256_RSA4096",
                "--key",
                str(testkey_pem),
                "--flags",
                "3",
                "--chain_partition",
                f"boot:4:{pubkey_file}",
                "--chain_partition",
                f"dtbo:3:{pubkey_file}",
                "--chain_partition",
                f"recovery:1:{pubkey_file}",
                "--chain_partition",
                f"vbmeta_system:2:{pubkey_file}",
                "--chain_partition",
                f"vendor_boot:5:{pubkey_file}",
                "--include_descriptors_from_image",
                str(out_imgs / "init_boot.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "odm.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "vendor.img"),
                "--include_descriptors_from_image",
                str(out_imgs / "vendor_dlkm.img"),
                "--padding_size",
                "4096",
            ]
        )

        run(["avbtool", "verify_image", "--image", str(vbmeta), "--key", str(testkey_pem), "--follow_chain_partitions"])
        run(["avbtool", "verify_image", "--image", str(vbmeta_sys), "--key", str(testkey_pem)])
        print("[OK] avbtool verify_image passed across entire partition chain (incl. OrangeFox & vendor_boot OC)!")

    rec_zip = build_recovery_flashable_zip(out_pkg, out_imgs)

    if zip_only:
        shutil.rmtree(out_imgs, ignore_errors=True)
        shutil.rmtree(out_addons, ignore_errors=True)
        for p in (out_pkg / "flash_fastboot.sh", out_pkg / "flash_fastboot.bat"):
            p.unlink(missing_ok=True)
        print("[ZIP-ONLY] Cleaned intermediate raw partition images and fastboot helpers")

    write_flash_docs(out_pkg)

    sums_lines = []
    targets = [rec_zip] if zip_only else sorted([rec_zip, *out_imgs.glob("*.img"), *out_addons.glob("*")])
    for fpath in targets:
        if not fpath.exists():
            continue
        h = hashlib.sha256()
        with open(fpath, "rb") as f:
            while buf := f.read(4 * 1024 * 1024):
                h.update(buf)
        sums_lines.append(f"{h.hexdigest()}  {fpath.relative_to(out_pkg)}")
    (out_pkg / "SHA256SUMS").write_text("\n".join(sums_lines) + "\n")

    if clean_work and work_imgs.exists():
        shutil.rmtree(work_imgs)
        print(f"[CLEAN] Removed intermediate images in {work_imgs}")
    print(f"[OK] Built JomokOS package in {out_pkg}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build JomokOS custom ROM images")
    ap.add_argument(
        "--root",
        type=Path,
        default=Path("/home/jomok/.gemini/antigravity/scratch/topaz-perf-rom"),
    )
    ap.add_argument(
        "--clean-work",
        action="store_true",
        help="Remove unpacked base images in work/images after building",
    )
    ap.add_argument(
        "--zip-only",
        action="store_true",
        help="Keep only JomokOS-23.2-topaz-RECOVERY.zip (+ SHA256SUMS/README) and remove raw images/",
    )
    ap.add_argument(
        "--boot-video",
        type=Path,
        default=DEFAULT_BOOT_VIDEO,
        help="Optional MP4 path to convert into /product/media/bootanimation.zip",
    )
    args = ap.parse_args()
    build(args.root, clean_work=args.clean_work, boot_video=args.boot_video, zip_only=args.zip_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
