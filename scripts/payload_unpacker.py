#!/usr/bin/env python3
"""
Storage-efficient Android OTA payload.bin extractor for full OTA zips.
Streams payload.bin directly from uncompressed ZIP entries without writing
an intermediate payload.bin copy to disk, and verifies SHA-256 hashes.
"""

from __future__ import annotations

import argparse
import bz2
import hashlib
import json
import lzma
import os
import struct
import sys
import zipfile
from pathlib import Path

import update_metadata_pb2 as um


PAYLOAD_MAGIC = b"CrAU"


class SubFileReader:
    """Seekable read-only window over a stored ZIP member."""

    def __init__(self, fh, start: int, size: int) -> None:
        self._fh = fh
        self._start = start
        self._size = size
        self._pos = 0

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        if whence == os.SEEK_SET:
            target = offset
        elif whence == os.SEEK_CUR:
            target = self._pos + offset
        elif whence == os.SEEK_END:
            target = self._size + offset
        else:
            raise ValueError(f"Unsupported whence: {whence}")
        if target < 0 or target > self._size:
            raise ValueError(f"Seek out of bounds: {target}")
        self._pos = target
        return self._pos

    def tell(self) -> int:
        return self._pos

    def read(self, n: int = -1) -> bytes:
        remaining = self._size - self._pos
        if n < 0 or n > remaining:
            n = remaining
        self._fh.seek(self._start + self._pos)
        data = self._fh.read(n)
        self._pos += len(data)
        return data


def _find_zip_payload_range(zip_path: Path) -> tuple[int, int] | None:
    """Return (data_offset, size) if payload.bin is ZIP_STORED in zip_path."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        info = zf.getinfo("payload.bin")
        if info.compress_type != zipfile.ZIP_STORED:
            return None
        with open(zip_path, "rb") as fh:
            fh.seek(info.header_offset)
            local_hdr = fh.read(30)
            sig, _, _, _, _, _, _, _, _, fname_len, extra_len = struct.unpack(
                "<IHHHHHIIIHH", local_hdr
            )
            if sig != 0x04034B50:
                raise RuntimeError("Invalid ZIP local file header signature")
            data_offset = info.header_offset + 30 + fname_len + extra_len
            return data_offset, info.file_size


def _decompress_op(op_type: int, raw: bytes) -> bytes:
    if op_type == um.InstallOperation.REPLACE:
        return raw
    if op_type == um.InstallOperation.REPLACE_BZ:
        return bz2.decompress(raw)
    if op_type == um.InstallOperation.REPLACE_XZ:
        return lzma.decompress(raw)
    raise NotImplementedError(f"Unsupported InstallOperation type: {op_type}")


def unpack_payload(
    source_path: Path,
    out_dir: Path,
    partitions_filter: set[str] | None = None,
    verify: bool = True,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    temp_payload: Path | None = None

    if source_path.suffix.lower() == ".zip":
        stored = _find_zip_payload_range(source_path)
        if stored is not None:
            offset, size = stored
            raw_fh = open(source_path, "rb")
            reader = SubFileReader(raw_fh, offset, size)
        else:
            temp_payload = out_dir / "_tmp_payload.bin"
            with zipfile.ZipFile(source_path, "r") as zf, open(temp_payload, "wb") as dst:
                with zf.open("payload.bin", "r") as src:
                    while chunk := src.read(4 * 1024 * 1024):
                        dst.write(chunk)
            raw_fh = open(temp_payload, "rb")
            reader = raw_fh
    else:
        raw_fh = open(source_path, "rb")
        reader = raw_fh

    try:
        magic = reader.read(4)
        if magic != PAYLOAD_MAGIC:
            raise RuntimeError(f"Invalid payload magic: {magic!r}")
        (version,) = struct.unpack(">Q", reader.read(8))
        if version != 2:
            raise RuntimeError(f"Unsupported payload format version: {version}")
        (manifest_size,) = struct.unpack(">Q", reader.read(8))
        (metadata_sig_size,) = struct.unpack(">I", reader.read(4))

        manifest_bytes = reader.read(manifest_size)
        _ = reader.read(metadata_sig_size)
        data_start = reader.tell()

        manifest = um.DeltaArchiveManifest()
        manifest.ParseFromString(manifest_bytes)
        if manifest.minor_version != 0:
            raise RuntimeError(
                f"Expected full OTA (minor_version=0), got minor_version={manifest.minor_version}"
            )

        block_size = manifest.block_size or 4096
        summary: dict = {
            "block_size": block_size,
            "security_patch_level": manifest.security_patch_level,
            "dynamic_groups": [],
            "partitions": {},
        }
        if manifest.HasField("dynamic_partition_metadata"):
            dpm = manifest.dynamic_partition_metadata
            summary["snapshot_enabled"] = dpm.snapshot_enabled
            summary["vabc_enabled"] = dpm.vabc_enabled
            for grp in dpm.groups:
                summary["dynamic_groups"].append(
                    {
                        "name": grp.name,
                        "size": grp.size,
                        "partitions": list(grp.partition_names),
                    }
                )

        for part in manifest.partitions:
            name = part.partition_name
            if partitions_filter and name not in partitions_filter:
                continue
            target_size = part.new_partition_info.size
            expected_hash = part.new_partition_info.hash.hex()
            img_path = out_dir / f"{name}.img"

            # Sparse/zero-initialized output file saves time on ZERO ops
            with open(img_path, "w+b") as img:
                img.truncate(target_size)
                for op in part.operations:
                    if op.type in (
                        um.InstallOperation.ZERO,
                        um.InstallOperation.DISCARD,
                    ):
                        continue
                    reader.seek(data_start + op.data_offset)
                    blob = reader.read(op.data_length)
                    if verify and op.HasField("data_sha256_hash") and op.data_sha256_hash:
                        if hashlib.sha256(blob).digest() != op.data_sha256_hash:
                            raise RuntimeError(f"Operation hash mismatch in {name}")
                    data = _decompress_op(op.type, blob)
                    pos = 0
                    for ext in op.dst_extents:
                        ext_bytes = ext.num_blocks * block_size
                        img.seek(ext.start_block * block_size)
                        chunk = data[pos : pos + ext_bytes]
                        if len(chunk) < ext_bytes:
                            chunk = chunk + b"\x00" * (ext_bytes - len(chunk))
                        img.write(chunk)
                        pos += ext_bytes

            actual_hash = ""
            if verify and expected_hash:
                h = hashlib.sha256()
                with open(img_path, "rb") as chk:
                    while buf := chk.read(4 * 1024 * 1024):
                        h.update(buf)
                actual_hash = h.hexdigest()
                if actual_hash != expected_hash:
                    raise RuntimeError(
                        f"Partition {name} SHA-256 mismatch: {actual_hash} != {expected_hash}"
                    )

            summary["partitions"][name] = {
                "size": target_size,
                "sha256": actual_hash or expected_hash,
                "path": str(img_path),
            }
            print(f"[OK] {name}.img ({target_size / (1024*1024):.1f} MiB) verified={verify}")

        return summary
    finally:
        raw_fh.close()
        if temp_payload and temp_payload.exists():
            temp_payload.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract Android payload.bin or OTA zip")
    ap.add_argument("input", type=Path, help="Path to OTA .zip or payload.bin")
    ap.add_argument("output_dir", type=Path, help="Output directory for .img files")
    ap.add_argument("--partitions", nargs="*", help="Optional subset of partition names")
    ap.add_argument("--no-verify", action="store_true", help="Skip SHA-256 verification")
    ap.add_argument("--json-out", type=Path, help="Optional JSON metadata summary path")
    args = ap.parse_args()

    flt = set(args.partitions) if args.partitions else None
    summary = unpack_payload(args.input, args.output_dir, flt, verify=not args.no_verify)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
