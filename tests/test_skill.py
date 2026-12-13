#!/usr/bin/env python3
"""Automated regression tests for pixozy-pod-model-builder validator & packer."""

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1] / "skills/pixozy-pod-model-builder"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from pack_pixozy_zip import pack_zip, write_transparent_png
from validate_pixozy_zip import read_image_dimensions, validate_zip

# Minimal valid TTF magic header (12+ bytes)
FAKE_VALID_TTF = b"\x00\x01\x00\x00" + b"\x00" * 32


def build_stage_from_example(stage: Path, example_name: str):
    example_path = SKILL_ROOT / "examples" / example_name
    data = json.loads(example_path.read_text(encoding="utf-8"))
    info_dest = stage / "uploads/custom/export/info.txt"
    info_dest.parent.mkdir(parents=True, exist_ok=True)
    info_dest.write_text(json.dumps(data, indent=2), encoding="utf-8")

    # Populate all referenced /uploads/... files with valid PNG/TTF stubs
    refs = set()
    def walk(obj):
        if isinstance(obj, str) and obj.startswith("/uploads/"):
            refs.add(obj.lstrip("/"))
        elif isinstance(obj, list):
            for x in obj:
                walk(x)
        elif isinstance(obj, dict):
            for v in obj.values():
                walk(v)
    walk(data)

    for rel in refs:
        p = stage / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix.lower() in (".ttf", ".otf"):
            p.write_bytes(FAKE_VALID_TTF)
        elif "800x800" in p.name:
            write_transparent_png(p, 800, 800)
        else:
            write_transparent_png(p, 1600, 1600)
    return data


class TestPixozySkillScripts(unittest.TestCase):
    def test_pack_and_validate_both_examples_pass(self):
        for ex in ("minimal-acrylic-nightlight-info.json", "minimal-calendar-polaroid-info.json"):
            with tempfile.TemporaryDirectory() as tmp:
                stage = Path(tmp) / "stage"
                out_zip = Path(tmp) / f"{ex}.zip"
                build_stage_from_example(stage, ex)
                pack_zip(stage, out_zip)
                errors, warnings, summary = validate_zip(out_zip)
                self.assertEqual(errors, [], f"{ex} failed with errors: {errors}")
                self.assertEqual(warnings, [], f"{ex} had unexpected warnings: {warnings}")
                self.assertGreater(len(summary["production_layers"]), 0)

    def test_write_transparent_png_is_exact_800x800(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.png"
            write_transparent_png(p, 800, 800)
            self.assertEqual(read_image_dimensions(p.read_bytes()), (800, 800))

    def test_catches_2x_zoom_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad.zip"
            data = build_stage_from_example(stage, "minimal-calendar-polaroid-info.json")
            data["plan_config"]["imported_previews"]["images"][0]["width"] = 1600
            data["plan_config"]["imported_previews"]["images"][0]["height"] = 1600
            data["plan_config"]["imported_previews"]["images"][0]["layers"][0]["rect"]["width"] = 1600
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("natural image size 800x800" in e for e in errors), errors)
            self.assertTrue(any("zoom clipping" in e for e in errors), errors)

    def test_catches_invalid_contain_align_and_acrylic_bounds_and_corrupt_font(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad.zip"
            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 301:
                    l["property"]["imageUpload"]["type"] = 3  # invalid with orderedProcessing!
                    l["property"]["imageUpload"]["containAlign"] = "bottom"  # invalid!
                if l["id"] == 401:
                    l["property"]["base_text"]["acrylicPreset"]["edgeWidth"] = 99  # out of [0.2, 8]
                    l["tools"]["curveEnable"] = True  # conflicts with acrylicPreset!
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            # Corrupt font file with HTML 404
            (stage / "uploads/pixozy/fonts/serif.otf").write_bytes(b"<html>404 Not Found</html>")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("imageUpload.type=3" in e for e in errors), errors)
            self.assertTrue(any("containAlign" in e for e in errors), errors)
            self.assertTrue(any("edgeWidth" in e for e in errors), errors)
            self.assertTrue(any("straight text only" in e for e in errors), errors)
            self.assertTrue(any("corrupt font" in e for e in errors), errors)

    def test_catches_bad_calendar_date_and_bad_fee_and_orphaned_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad.zip"
            data = build_stage_from_example(stage, "minimal-calendar-polaroid-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 501:
                    l["property"]["calendar"]["selectedDate"] = "2026-02-30"  # impossible date!
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            (stage / "uploads/pixozy/polaroid/unused-junk.png").write_bytes(b"junk")
            pack_zip(stage, out_zip)
            errors, warnings, _ = validate_zip(out_zip)
            self.assertTrue(any("not a valid calendar date" in e for e in errors), errors)
            self.assertTrue(any("Unreferenced file in ZIP" in w for w in warnings), warnings)

    def test_catches_unsafe_zip_traversal_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "traversal.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("../evil.txt", "boom")
                zf.writestr("uploads/custom/export/info.txt", "{}")
            errors, _, _ = validate_zip(bad)
            self.assertTrue(any("Unsafe ZIP entry path" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
