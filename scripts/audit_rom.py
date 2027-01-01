#!/usr/bin/env python3
"""
Audit extracted Android partition images without root privileges:
- AVB metadata via avbtool info_image
- ext4 filesystem usage and installed apps/props/init scripts via debugfs
- SELinux security.selinux xattrs on key paths
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run_cmd(cmd: list[str], stdin_text: str | None = None) -> tuple[int, str, str]:
    p = subprocess.run(cmd, input=stdin_text, text=True, capture_output=True)
    return p.returncode, p.stdout, p.stderr


def debugfs_cmd(img: Path, commands: list[str]) -> str:
    rc, out, _ = run_cmd(["debugfs", str(img)], "\n".join(commands) + "\n")
    if rc != 0:
        return ""
    return out


def list_dir_entries(img: Path, path: str) -> list[str]:
    out = debugfs_cmd(img, [f"ls -l {path}"])
    entries: list[str] = []
    for line in out.splitlines():
        parts = line.split()
        # debugfs ls -l format: inode mode(octal) uid gid size ... name
        if len(parts) >= 8 and parts[0].isdigit():
            name = parts[-1]
            if name not in (".", ".."):
                entries.append(f"{parts[1]} {parts[4]} {name}")
    return entries


def read_file_from_img(img: Path, path: str) -> str:
    rc, out, _ = run_cmd(["debugfs", "-R", f"cat {path}", str(img)])
    return out if rc == 0 else ""


def get_selinux_ctx(img: Path, path: str) -> str:
    rc, out, _ = run_cmd(["debugfs", "-R", f"ea_get {path} security.selinux", str(img)])
    if rc != 0:
        return ""
    for line in out.splitlines():
        if "security.selinux" in line and "=" in line:
            return line.split("=", 1)[1].strip().strip('"')
    return out.strip()


def detect_fs_type(img: Path) -> str:
    with open(img, "rb") as f:
        head = f.read(2048)
    if len(head) >= 1082 and head[1080:1082] == b"\x53\xef":
        return "ext4"
    if head[:8] == b"ANDROID!":
        return "android_boot"
    if head[:4] == b"VNDR":
        return "vendor_boot"
    if head[:4] == b"AVB0":
        return "vbmeta"
    if head[:4] == b"\xd7\xb7\xab\x1e":
        return "dtbo"
    return "unknown"


def audit_images(img_dir: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict = {"images": {}}

    app_dirs = {
        "system": ["/system/app", "/system/priv-app", "/system/etc/init"],
        "system_ext": ["/app", "/priv-app", "/etc/init"],
        "product": ["/app", "/priv-app", "/overlay", "/etc/init"],
        "vendor": ["/app", "/etc/init", "/etc/init/hw"],
        "odm": ["/etc"],
    }
    prop_paths = {
        "system": ["/system/build.prop"],
        "system_ext": ["/etc/build.prop"],
        "product": ["/etc/build.prop"],
        "vendor": ["/build.prop", "/etc/build.prop"],
        "odm": ["/etc/build.prop"],
    }

    for img in sorted(img_dir.glob("*.img")):
        name = img.stem
        fs_type = detect_fs_type(img)
        _, avb_out, avb_err = run_cmd(["avbtool", "info_image", "--image", str(img)])
        info: dict = {
            "size_bytes": img.stat().st_size,
            "detected_type": fs_type,
            "avb_info": avb_out.strip() if avb_out.strip() else avb_err.strip(),
        }

        if fs_type == "ext4":
            _, tune_out, _ = run_cmd(["tune2fs", "-l", str(img)])
            tune_summary = {}
            for line in tune_out.splitlines():
                for key in (
                    "Block count:",
                    "Free blocks:",
                    "Block size:",
                    "Filesystem features:",
                    "Inode count:",
                    "Free inodes:",
                ):
                    if line.startswith(key):
                        tune_summary[key.rstrip(":")] = line.split(":", 1)[1].strip()
            info["ext4"] = tune_summary
            info["dirs"] = {}
            for d in app_dirs.get(name, []):
                entries = list_dir_entries(img, d)
                if entries:
                    info["dirs"][d] = entries
            info["selinux_samples"] = {}
            for p in prop_paths.get(name, []):
                content = read_file_from_img(img, p)
                if content:
                    (out_dir / f"{name}_{Path(p).name}").write_text(content)
                    info["selinux_samples"][p] = get_selinux_ctx(img, p)
            for d in app_dirs.get(name, []):
                ctx = get_selinux_ctx(img, d)
                if ctx:
                    info["selinux_samples"][d] = ctx

        report["images"][name] = info

    (out_dir / "audit_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Wrote audit report to {out_dir / 'audit_report.json'}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit extracted topaz ROM images")
    ap.add_argument("img_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    audit_images(args.img_dir, args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
