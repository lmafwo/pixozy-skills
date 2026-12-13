#!/usr/bin/env python3
"""
Pack a staged directory (containing uploads/custom/export/info.txt and uploads/...)
into a clean, standard unencrypted Pixozy model ZIP and validate it immediately.

Usage:
    python3 pack_pixozy_zip.py <stage_dir> <output.zip>
"""

import sys
import zipfile
from pathlib import Path
from validate_pixozy_zip import validate_zip


def pack_zip(stage_dir: Path, out_zip: Path):
    uploads_dir = stage_dir / "uploads"
    if not uploads_dir.is_dir():
        raise SystemExit(f"Error: {uploads_dir} does not exist. Stage files under <stage_dir>/uploads/...")
    if not (uploads_dir / "custom/export/info.txt").is_file():
        raise SystemExit(f"Error: Missing {uploads_dir / 'custom/export/info.txt'}")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(uploads_dir.rglob("*")):
            if file_path.is_file() and file_path.name != ".DS_Store":
                arcname = file_path.relative_to(stage_dir).as_posix()
                zf.write(file_path, arcname)
    print(f"Packed: {out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")


def main():
    if len(sys.argv) != 3:
        print("Usage: python3 pack_pixozy_zip.py <stage_dir> <output.zip>")
        sys.exit(2)

    stage_dir = Path(sys.argv[1]).resolve()
    out_zip = Path(sys.argv[2]).resolve()
    pack_zip(stage_dir, out_zip)

    errors, warnings, _ = validate_zip(out_zip)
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
