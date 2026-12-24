#!/usr/bin/env python3
"""
Pack a staged directory (containing uploads/custom/export/info.txt and uploads/...)
into a clean, standard unencrypted Pixozy model ZIP and validate it immediately.

Optional:
    --ensure-transparent-base uploads/pixozy/<slug>/transparent-800x800.png
        Generates a pure 800x800 transparent RGBA PNG using Python stdlib only
        (no Pillow required) if the file does not already exist.

Usage:
    python3 pack_pixozy_zip.py <stage_dir> <output.zip> [--ensure-transparent-base <rel_path>]
"""

import argparse
import struct
import sys
import zipfile
import zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pixozy_zip_io import DEFAULT_PIXOZY_ZIP_PASSWORD, write_pixozy_zip
from validate_pixozy_zip import validate_zip


def write_transparent_png(dest: Path, width: int = 800, height: int = 800):
    """Generate a valid RGBA fully-transparent PNG using Python stdlib only."""
    def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    dest.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    # Each scanline: 1 filter byte (0) + width * 4 zero RGBA bytes
    raw_scanlines = (b"\x00" + (b"\x00\x00\x00\x00" * width)) * height
    idat = zlib.compress(raw_scanlines, level=9)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", idat)
        + png_chunk(b"IEND", b"")
    )
    dest.write_bytes(png_bytes)


def pack_zip(stage_dir: Path, out_zip: Path, encrypt_password: str = ""):
    uploads_dir = stage_dir / "uploads"
    if not uploads_dir.is_dir():
        raise SystemExit(f"Error: {uploads_dir} does not exist. Stage files under <stage_dir>/uploads/...")
    if not (uploads_dir / "custom/export/info.txt").is_file():
        raise SystemExit(f"Error: Missing {uploads_dir / 'custom/export/info.txt'}")

    entries = []
    for file_path in sorted(uploads_dir.rglob("*")):
        if file_path.is_file() and file_path.name != ".DS_Store":
            arcname = file_path.relative_to(stage_dir).as_posix()
            entries.append((arcname, file_path.read_bytes()))
    write_pixozy_zip(entries, out_zip, encrypt_password=encrypt_password or None)
    enc_note = " [WinZip AES-256]" if encrypt_password else ""
    print(f"Packed: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB){enc_note}")


def main():
    parser = argparse.ArgumentParser(description="Pack & validate a Pixozy POD model ZIP.")
    parser.add_argument("stage_dir", type=Path, help="Directory containing uploads/")
    parser.add_argument("out_zip", type=Path, help="Output .zip file path")
    parser.add_argument(
        "--ensure-transparent-base",
        type=str,
        default=None,
        help="Optional relative path under stage_dir to auto-generate an 800x800 transparent PNG if missing",
    )
    parser.add_argument(
        "--encrypt-password",
        type=str,
        default="",
        help="Optional WinZip AES-256 password (e.g. 123456) matching Pixozy Tools format; omit for unencrypted standard ZIP",
    )
    args = parser.parse_args()

    stage_dir = args.stage_dir.resolve()
    out_zip = args.out_zip.resolve()

    if args.ensure_transparent_base:
        rel = args.ensure_transparent_base.lstrip("/")
        target = stage_dir / rel
        if not target.exists():
            write_transparent_png(target, 800, 800)
            print(f"Generated 800x800 transparent base: {target}")

    pack_zip(stage_dir, out_zip, encrypt_password=args.encrypt_password)

    errors, warnings, _ = validate_zip(out_zip, password=args.encrypt_password or DEFAULT_PIXOZY_ZIP_PASSWORD)
    for w in warnings:
        print(f"  [WARN]  {w}")
    for e in errors:
        print(f"  [ERROR] {e}")
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} errors)")
        sys.exit(1)
    print("VALIDATION PASSED (ready to import into Pixozy Admin)")


if __name__ == "__main__":
    main()
