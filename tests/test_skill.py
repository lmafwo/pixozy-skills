#!/usr/bin/env python3
"""Automated regression tests for pixozy-pod-model-builder validator & packer."""

import copy
import json
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1] / "skills/pixozy-pod-model-builder"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

from pack_pixozy_zip import pack_zip, write_transparent_png
from validate_pixozy_zip import read_image_dimensions, validate_font_bytes, validate_zip


def _sfnt_checksum(data: bytes) -> int:
    padded = data + b"\x00" * ((4 - len(data) % 4) % 4)
    return sum(struct.unpack(f">{len(padded) // 4}I", padded)) & 0xFFFFFFFF


def build_minimal_valid_ttf() -> bytes:
    """Build a genuine 400-byte TrueType font parseable by fontkit (unitsPerEm=1000)."""
    head = bytearray(54)
    struct.pack_into(">II", head, 0, 0x00010000, 0x00010000)
    struct.pack_into(">I", head, 12, 0x5F0F3CF5)
    struct.pack_into(">HH", head, 16, 0x000B, 1000)
    struct.pack_into(">hhhh", head, 36, 0, 0, 500, 700)
    struct.pack_into(">HHhh", head, 44, 0, 8, 2, 0)

    hhea = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, 800, -200, 0, 500, 0, 0, 500, 1, 0, 0, 0, 0, 0, 0, 0, 1)
    maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0)
    hmtx = struct.pack(">Hh", 500, 0)
    loca = struct.pack(">HH", 0, 0)
    glyf = b"\x00\x00\x00\x00"

    subtable = struct.pack(">HHHHHHHH", 4, 24, 0, 2, 2, 0, 0, 0xFFFF) + struct.pack(">HHHH", 0, 0xFFFF, 1, 0)
    cmap = struct.pack(">HH", 0, 1) + struct.pack(">HHI", 3, 1, 12) + subtable

    name_str = "PixozyTest".encode("utf-16-be")
    name = struct.pack(">HHH", 0, 1, 18) + struct.pack(">HHHHHH", 3, 1, 0x0409, 1, len(name_str), 0) + name_str
    post = struct.pack(">IIhhIIIII", 0x00030000, 0, -100, 50, 0, 0, 0, 0, 0)

    tables = {
        b"cmap": cmap, b"glyf": glyf, b"head": bytes(head), b"hhea": hhea,
        b"hmtx": hmtx, b"loca": loca, b"maxp": maxp, b"name": name, b"post": post,
    }
    tags = sorted(tables.keys())
    num_tables = len(tags)
    entry_sel = num_tables.bit_length() - 1
    search_range = (1 << entry_sel) * 16
    range_shift = num_tables * 16 - search_range
    header = struct.pack(">IHHHH", 0x00010000, num_tables, search_range, entry_sel, range_shift)

    offset = 12 + num_tables * 16
    records = []
    body = bytearray()
    for tag in tags:
        tdata = tables[tag]
        pad = (4 - len(tdata) % 4) % 4
        records.append(struct.pack(">4sIII", tag, _sfnt_checksum(tdata), offset, len(tdata)))
        body.extend(tdata + b"\x00" * pad)
        offset += len(tdata) + pad

    font_bytes = bytearray(header + b"".join(records) + body)
    head_idx = tags.index(b"head")
    head_off = struct.unpack(">I", records[head_idx][8:12])[0]
    adj = (0xB1B0AFBA - _sfnt_checksum(bytes(font_bytes))) & 0xFFFFFFFF
    struct.pack_into(">I", font_bytes, head_off + 8, adj)
    return bytes(font_bytes)


VALID_TEST_TTF = build_minimal_valid_ttf()


def build_stage_from_example(stage: Path, example_name: str):
    example_path = SKILL_ROOT / "examples" / example_name
    data = json.loads(example_path.read_text(encoding="utf-8"))
    info_dest = stage / "uploads/custom/export/info.txt"
    info_dest.parent.mkdir(parents=True, exist_ok=True)
    info_dest.write_text(json.dumps(data, indent=2), encoding="utf-8")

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
            p.write_bytes(VALID_TEST_TTF)
        elif "800x800" in p.name:
            write_transparent_png(p, 800, 800)
        else:
            write_transparent_png(p, 1600, 1600)
    return data


class TestPixozySkillScripts(unittest.TestCase):
    def test_pack_and_validate_all_examples_pass(self):
        for ex in (
            "minimal-acrylic-nightlight-info.json",
            "minimal-calendar-polaroid-info.json",
            "modular-character-clipart-ai-info.json",
        ):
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

    def test_font_validator_rejects_stub_and_accepts_real_ttf(self):
        self.assertIsNone(validate_font_bytes(VALID_TEST_TTF))
        fake_magic_only = b"\x00\x01\x00\x00" + b"\x00" * 32
        self.assertIsNotNone(validate_font_bytes(fake_magic_only))
        self.assertIsNotNone(validate_font_bytes(b"<html>404 Not Found</html>"))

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

    def test_catches_invalid_contain_align_and_acrylic_bounds_and_stub_font(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad.zip"
            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 301:
                    l["property"]["imageUpload"]["type"] = 3
                    l["property"]["imageUpload"]["containAlign"] = "bottom"
                if l["id"] == 401:
                    l["property"]["base_text"]["acrylicPreset"]["edgeWidth"] = 99
                    l["tools"]["curveEnable"] = True
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            # Fake header-only TTF stub must now be rejected too!
            (stage / "uploads/pixozy/fonts/serif.otf").write_bytes(b"\x00\x01\x00\x00" + b"\x00" * 32)
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("imageUpload.type=3" in e for e in errors), errors)
            self.assertTrue(any("containAlign" in e for e in errors), errors)
            self.assertTrue(any("edgeWidth" in e for e in errors), errors)
            self.assertTrue(any("straight text only" in e for e in errors), errors)
            self.assertTrue(any("Invalid or corrupt font file" in e for e in errors), errors)

    def test_catches_second_template_errors(self):
        """Regression for P1: templates[1] must be validated, not just templates[0]."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "multi_bad.zip"
            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            tpl2 = copy.deepcopy(data["templates"][0])
            tpl2["id"] = 2
            tpl2["tid"] = 2
            tpl2["name"] = "Second Variant"
            for l in tpl2["layers"]:
                if l["id"] == 301:
                    l["property"]["imageUpload"]["containAlign"] = "bottom"  # invalid in template 2!
            data["templates"].append(tpl2)
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, summary = validate_zip(out_zip)
            self.assertEqual(summary["template_count"], 2)
            self.assertTrue(any("Template[1]" in e and "containAlign" in e for e in errors), errors)

    def test_catches_ordered_processing_effectset_and_false_booleans(self):
        """Regression for P1: orderedProcessing + imageEffectSet and explicit false booleans."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "op_bad.zip"
            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 301:
                    l["property"]["imageUpload"]["imageEffectSet"] = {"imageEffects": ["remove_bg"]}
                    l["property"]["imageUpload"]["orderedProcessing"]["trimTransparentBounds"] = False
                    l["property"]["imageUpload"]["orderedProcessing"]["removeSolidBlackBackdrop"] = False
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("imageEffectSet.imageEffects" in e for e in errors), errors)
            self.assertTrue(any("trimTransparentBounds must be omitted or strictly true" in e for e in errors), errors)
            self.assertTrue(any("removeSolidBlackBackdrop must be omitted or strictly true" in e for e in errors), errors)

    def test_catches_case_insensitive_duplicate_zip_entries(self):
        """Regression for P2: case-only duplicate paths in ZIP must be rejected."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            base_zip = Path(tmp) / "base.zip"
            dup_zip = Path(tmp) / "dup.zip"
            build_stage_from_example(stage, "minimal-calendar-polaroid-info.json")
            pack_zip(stage, base_zip)
            with zipfile.ZipFile(base_zip, "r") as zin, zipfile.ZipFile(dup_zip, "w") as zout:
                for item in zin.infolist():
                    zout.writestr(item, zin.read(item.filename))
                # Add a case-only duplicate path
                zout.writestr("uploads/pixozy/polaroid/Cover.JPG", zin.read("uploads/pixozy/polaroid/cover.jpg"))
            errors, _, _ = validate_zip(dup_zip)
            self.assertTrue(any("Duplicate ZIP entry path" in e for e in errors), errors)

    def test_catches_bad_calendar_date_and_orphaned_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad.zip"
            data = build_stage_from_example(stage, "minimal-calendar-polaroid-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 501:
                    l["property"]["calendar"]["selectedDate"] = "2026-02-30"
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

    def test_catches_invalid_clipart_category_follow_and_grouped_reposition(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad_follow.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 303:
                    # Unknown child category + invalid reposition dimensions
                    l["property"]["clipartGroup"]["categoryFollow"]["categoryIdsBySourceCategoryId"] = {"999": 301, "102": 998}
                    l["tools"]["grouped_reposition"]["301"]["width"] = 0
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("source category 999" in e for e in errors), errors)
            self.assertTrue(any("target category 998" in e for e in errors), errors)
            self.assertTrue(any("grouped_reposition[301].width" in e for e in errors), errors)

    def test_catches_ai_processing_prompt_tokens_reference_layer_and_text_to_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad_ai.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 501:
                    ai = l["property"]["imageUpload"]["aiProcessing"]
                    # Undeclared token + unused promptInput + non-clipart referenceLayerId + conflicting referenceImage
                    ai["prompt"] = "Draw {当前上传图片} with {UndeclaredVar}"
                    ai["referenceLayerId"] = "401"  # text layer, NOT clipart!
                    ai["referenceImage"] = "http://insecure.example/ref.png"
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("undeclared token '{UndeclaredVar}'" in e for e in errors), errors)
            self.assertTrue(any("unused token(s): ['PetName']" in e for e in errors), errors)
            self.assertTrue(any("cannot combine with fixed referenceImage" in e for e in errors), errors)
            self.assertTrue(any("must target an independent clipart" in e for e in errors), errors)
            self.assertTrue(any("must use an https:// URL" in e for e in errors), errors)

        # Also check pure text-to-image forbids photo token & referenceLayerId
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad_t2i.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 501:
                    l["property"]["imageUpload"]["aiProcessing"] = {
                        "mode": "text-to-image",
                        "enabled": True,
                        "prompt": "Paint {当前上传图片} for {PetName}",
                        "referenceLayerId": "301",
                        "promptInputs": [{"token": "PetName", "layerId": "401", "kind": "text"}],
                    }
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("mode='text-to-image' cannot combine" in e for e in errors), errors)
            self.assertTrue(any("cannot contain {当前上传图片}" in e for e in errors), errors)

    def test_prepare_clipart_part_align_thumb_and_composite(self):
        from prepare_clipart_part import (
            _SimpleRGBA,
            _read_png_rgba,
            _write_png_rgba,
            align_part_to_canvas,
            composite_layers,
            make_zoomed_thumbnail,
        )

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # Create a small red "hat" off-center inside a 200x200 transparent PNG
            raw_hat = _SimpleRGBA.new(200, 200, (0, 0, 0, 0))
            for y in range(30, 60):
                for x in range(50, 110):
                    i = (y * 200 + x) * 4
                    raw_hat.pixels[i : i + 4] = bytes((220, 40, 40, 255))
            raw_hat_path = t / "raw-hat.png"
            _write_png_rgba(raw_hat, raw_hat_path)

            aligned_path = t / "hat-aligned.png"
            thumb_path = t / "thumb-hat.png"
            align_part_to_canvas(
                raw_hat_path,
                aligned_path,
                canvas_size=(400, 400),
                anchor=(100, 40, 200, 100),
                align="bottom-center",
                thumb_path=thumb_path,
                thumb_size=128,
            )
            aligned = _read_png_rgba(aligned_path)
            self.assertEqual((aligned.width, aligned.height), (400, 400))
            bbox = aligned.getbbox()
            self.assertIsNotNone(bbox)
            self.assertEqual(bbox[3], 140)  # bottom-center anchored at y = 40 + 100
            self.assertGreaterEqual(bbox[0], 100)
            self.assertLessEqual(bbox[2], 300)

            thumb = _read_png_rgba(thumb_path)
            self.assertEqual((thumb.width, thumb.height), (128, 128))
            tbbox = thumb.getbbox()
            self.assertIsNotNone(tbbox)
            self.assertGreater(tbbox[2] - tbbox[0], 90)

            # Standalone thumb + composite check
            thumb2 = t / "thumb2.png"
            make_zoomed_thumbnail(aligned_path, thumb2, size=64, bg_color="#f8f9fb")
            self.assertEqual(read_image_dimensions(thumb2.read_bytes()), (64, 64))

            base_path = t / "base.png"
            _write_png_rgba(_SimpleRGBA.new(400, 400, (20, 80, 160, 255)), base_path)
            comp_path = t / "comp.png"
            composite_layers([base_path, aligned_path], comp_path, bg_color="#ffffff")
            comp = _read_png_rgba(comp_path)
            self.assertEqual((comp.width, comp.height), (400, 400))
            self.assertEqual(comp.getpixel((200, 110))[:3], (220, 40, 40))
            self.assertEqual(comp.getpixel((10, 10))[:3], (20, 80, 160))

    def test_catches_ai_processing_non_boolean_and_non_string_fields(self):
        """Regression for P1: allowRegenerate='false' etc. must be rejected to match Pixozy engine."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad_ai_types.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 501:
                    l["property"]["imageUpload"]["aiProcessing"]["allowRegenerate"] = "false"
                    l["property"]["imageUpload"]["aiProcessing"]["enabled"] = "true"
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("aiProcessing.allowRegenerate must be a boolean" in e for e in errors), errors)
            self.assertTrue(any("aiProcessing.enabled must be a boolean" in e for e in errors), errors)

    def test_catches_cross_category_clipart_defaults(self):
        """Regression for P2: clipart/clipartGroup defaults from another category must be rejected."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "bad_defaults.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 302:  # single clipart (cat 201 has 2011, 2012)
                    l["property"]["clipart"]["category"]["valueDefault"] = 1011
                if l["id"] == 301:  # clipartGroup root 100 (children 101 -> 1011/1012, 102 -> 1021)
                    l["property"]["clipartGroup"]["group"]["valueDefault"] = 1021  # belongs to 102, not 101!
                    l["property"]["clipartGroup"]["defaultOptionIdsByCategoryId"]["101"] = 1021
                if l["id"] == 303:  # clipartGroup root 300 (children 301, 302)
                    l["property"]["clipartGroup"]["group"]["valueDefaultGroup"] = 101  # child of 100, not 300!
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("clipart.category.valueDefault (1011)" in e for e in errors), errors)
            self.assertTrue(any("clipartGroup.group.valueDefault (1021)" in e for e in errors), errors)
            self.assertTrue(any("defaultOptionIdsByCategoryId[101] option 1021" in e for e in errors), errors)
            self.assertTrue(any("clipartGroup.group.valueDefaultGroup (101)" in e for e in errors), errors)

    def test_malformed_clipart_group_does_not_crash_validator(self):
        """Regression for P2: non-dict clipartGroup.group must report clean errors, never AttributeError."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "malformed_cg.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            for l in data["templates"][0]["layers"]:
                if l["id"] == 301:
                    l["property"]["clipartGroup"]["group"] = "not-an-object"
                if l["id"] == 303:
                    l["property"]["clipartGroup"]["group"] = [1, 2, 3]
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, _, _ = validate_zip(out_zip)
            self.assertTrue(any("clipartGroup.group must be an object" in e for e in errors), errors)
            self.assertTrue(any("source layer '301' has invalid clipartGroup.group" in e for e in errors), errors)

    def test_prepare_clipart_part_preserves_trns_transparency_and_premultiplied_resize(self):
        """Regression for P1: tRNS transparency (RGB/Gray/Indexed) preserved + premultiplied resize avoids dark halos."""
        import zlib
        from prepare_clipart_part import _SimpleRGBA, _read_png_rgba, align_part_to_canvas

        def png_chunk(ctype: bytes, cdata: bytes) -> bytes:
            return struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", zlib.crc32(ctype + cdata) & 0xFFFFFFFF)

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Color type 2 (RGB) with tRNS key = (0, 255, 0) green chroma transparent
            w, h = 20, 20
            rows_rgb = bytearray()
            for y in range(h):
                rows_rgb.append(0)
                for x in range(w):
                    if 6 <= x < 14 and 6 <= y < 14:
                        rows_rgb.extend((255, 40, 40))  # opaque red square
                    else:
                        rows_rgb.extend((0, 255, 0))  # transparent key
            rgb_trns_png = (
                b"\x89PNG\r\n\x1a\n"
                + png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + png_chunk(b"tRNS", struct.pack(">HHH", 0, 255, 0))
                + png_chunk(b"IDAT", zlib.compress(bytes(rows_rgb)))
                + png_chunk(b"IEND", b"")
            )
            p_rgb = t / "rgb_trns.png"
            p_rgb.write_bytes(rgb_trns_png)
            decoded_rgb = _read_png_rgba(p_rgb)
            self.assertEqual(decoded_rgb.getpixel((0, 0))[3], 0)
            self.assertEqual(decoded_rgb.getpixel((10, 10)), (255, 40, 40, 255))
            self.assertEqual(decoded_rgb.getbbox(), (6, 6, 14, 14))

            # 2. Color type 3 (Indexed palette + tRNS alpha)
            rows_idx = bytearray()
            for y in range(h):
                rows_idx.append(0)
                for x in range(w):
                    rows_idx.append(1 if (4 <= x < 16 and 8 <= y < 12) else 0)
            plte = bytes([0, 0, 0, 30, 140, 255])  # idx 0=transparent, idx 1=opaque blue
            idx_png = (
                b"\x89PNG\r\n\x1a\n"
                + png_chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
                + png_chunk(b"PLTE", plte)
                + png_chunk(b"tRNS", bytes([0, 255]))
                + png_chunk(b"IDAT", zlib.compress(bytes(rows_idx)))
                + png_chunk(b"IEND", b"")
            )
            p_idx = t / "indexed_trns.png"
            p_idx.write_bytes(idx_png)
            decoded_idx = _read_png_rgba(p_idx)
            self.assertEqual(decoded_idx.getpixel((0, 0))[3], 0)
            self.assertEqual(decoded_idx.getpixel((10, 10)), (30, 140, 255, 255))
            self.assertEqual(decoded_idx.getbbox(), (4, 8, 16, 12))

            # Align indexed tRNS PNG and confirm transparency is kept
            out_aligned = t / "aligned_idx.png"
            align_part_to_canvas(p_idx, out_aligned, (100, 100), (20, 20, 60, 20), align="center")
            al = _read_png_rgba(out_aligned)
            self.assertEqual(al.getpixel((0, 0))[3], 0)
            self.assertEqual(al.getpixel((50, 30)), (30, 140, 255, 255))

            # 3. Premultiplied-alpha resize: pure red next to transparent black must NOT darken into maroon!
            img = _SimpleRGBA.new(4, 4, (0, 0, 0, 0))
            for y in range(1, 3):
                for x in range(1, 3):
                    i = (y * 4 + x) * 4
                    img.pixels[i : i + 4] = bytes((255, 0, 0, 255))
            resized = img.resize(9, 9)
            semi_pixels = []
            for y in range(9):
                for x in range(9):
                    r, g, b, a = resized.getpixel((x, y))
                    if 0 < a < 255:
                        semi_pixels.append((r, g, b, a))
            self.assertGreater(len(semi_pixels), 0)
            for r, g, b, a in semi_pixels:
                self.assertEqual(r, 255, f"Dark fringe detected on semi-transparent pixel {(r, g, b, a)}")
                self.assertEqual(g, 0)
                self.assertEqual(b, 0)

    def _build_admin_export_zip(self, dest: Path, hidden_slot: str = "image", img_pool_oob: bool = False, prod_mismatch: bool = False):
        doc = {
            "type": "pixozy_artwork_template_export",
            "version": 1,
            "exportedAt": "2026-12-18T00:00:00.000Z",
            "artwork": {
                "id": "art-1",
                "name": "Couple Pixel Blanket",
                "width": 789,
                "high": 982,
                "style": "PNG-RGB",
                "img_pool": ["https://assets.getpixozy.com/bg.png", "https://assets.getpixozy.com/char1.png"],
                "clipart_categories": [
                    {
                        "id": 5001,
                        "pid": 0,
                        "name": "1st Player Character",
                        "category_type": "clipart_category",
                        "list": [
                            {"id": 50011, "relation_id": 5001, "name": "Swordfighter", "type": "image", "image_url": 1},
                            {"id": 50012, "relation_id": 5001, "name": "Mage", "type": "image", "image_url": 99 if img_pool_oob else 1},
                        ],
                    }
                ],
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Default",
                        "layers": [
                            {
                                "id": 100,
                                "layer_id": 100,
                                "index_layer": 3,
                                "visible": True,
                                "title": "Template",
                                "type": "option",
                                "multiple_control": [{"group_id": 900100, "type": hidden_slot, "visible": False}],
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "pixozy": {
                                        "id": "100",
                                        "type": "option",
                                        "label": "Template",
                                        "required": True,
                                        "hiddenControls": [hidden_slot],
                                        "controlGroups": [{"slot": hidden_slot, "groupId": "900100"}],
                                        "config": {"option": {"defaultOptionId": 9001, "options": [{"id": 9001, "name": "Custom"}]}},
                                    },
                                    "condition": {},
                                    "base_option": {
                                        "text": "Template",
                                        "requiredOn": True,
                                        "priceOn": False,
                                        "category": {
                                            "value": 8186,
                                            "valueDefault": 9001,
                                            "showType": 1,
                                            "apidata": [{"id": 9001, "relation_id": 8186, "name": "Custom", "type": "addition", "order": 1}],
                                        },
                                    },
                                },
                            },
                            {
                                "id": 101,
                                "layer_id": 101,
                                "index_layer": 2,
                                "visible": True,
                                "title": "Name",
                                "type": "text",
                                "tools": {
                                    "type": "text",
                                    "left": 396,
                                    "top": 834,
                                    "width": 419,
                                    "height": 48,
                                    "text": "ERIC & TINA",
                                    "fontUrl": "https://cdn.thirdparty.example/font.ttf",
                                },
                                "property": {
                                    "base_text": {"text": "ERIC & TINA", "option": 1, "renderToCanvas": not prod_mismatch, "previewShow": True},
                                    "individuation_text": {"title": "Name", "option": 1, "inputType": 1, "inputParse": 1, "requiredOn": True, "defaultValue": "ERIC & TINA"},
                                },
                            },
                            {
                                "id": 102,
                                "layer_id": 102,
                                "index_layer": 1,
                                "visible": True,
                                "title": "1st Player Character",
                                "type": "image",
                                "tools": {"type": "image", "left": 0, "top": 0, "width": 789, "height": 982, "src": 1},
                                "property": {
                                    "individuation_image": {"option": 1, "renderToCanvas": True, "previewShow": True},
                                    "clipart": {"title": "1st Player Character", "requiredOn": True, "category": {"valueCategoryId": 5001, "valueDefault": 50011}},
                                },
                            },
                        ],
                    }
                ],
            },
            "pixozy": {
                "id": "art-1",
                "name": "Couple Pixel Blanket",
                "status": "active",
                "schema": {
                    "version": 1,
                    "name": "Couple Pixel Blanket",
                    "mockup": {"url": "https://assets.getpixozy.com/bg.png", "width": 789, "height": 982},
                    "printArea": {"x": 0, "y": 0, "width": 789, "height": 982},
                    "layers": [
                        {
                            "id": "100",
                            "type": "option",
                            "label": "Template",
                            "required": True,
                            "hiddenControls": [hidden_slot],
                            "controlGroups": [{"slot": hidden_slot, "groupId": "900100"}],
                            "config": {"option": {"defaultOptionId": 9001, "options": [{"id": 9001, "name": "Custom"}]}},
                        },
                        {"id": "101", "type": "text", "label": "Name", "required": True},
                        {"id": "102", "type": "image", "label": "1st Player Character", "required": True},
                    ],
                },
            },
        }
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("artwork.json", json.dumps(doc, ensure_ascii=False, indent=2))
        return doc

    def test_diagnose_and_autofix_admin_export_artwork_json(self):
        from diagnose_and_fix_pixozy_zip import fix_pixozy_zip
        from validate_pixozy_zip import read_skill_version

        self.assertRegex(read_skill_version(), r"^\d+\.\d+\.\d+$")

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            orig_zip = t / "blanket.zip"
            fixed_zip = t / "blanket-fixed.zip"
            self._build_admin_export_zip(orig_zip, hidden_slot="image", img_pool_oob=True, prod_mismatch=True)
            orig_bytes_before = orig_zip.read_bytes()

            errors, warnings, summary = validate_zip(orig_zip)
            self.assertEqual(summary["format"], "pixozy_artwork_template_export")
            self.assertEqual(summary["template_count"], 1)
            self.assertEqual(summary["layer_count"], 3)
            self.assertTrue(any("hidden control type mismatch" in e for e in errors), errors)
            self.assertTrue(any("img_pool index out of bounds" in e for e in errors), errors)
            self.assertTrue(any("visible option layer has only 1 choice" in w for w in warnings), warnings)
            self.assertTrue(any("external third-party font URL" in w for w in warnings), warnings)
            self.assertTrue(any("excluded from production" in w for w in warnings), warnings)
            self.assertEqual(len(summary["buyer_form"]["leaked_by_mismatch"]), 1)
            self.assertEqual(summary["buyer_form"]["leaked_by_mismatch"][0]["label"], "Template")

            # Clean export with ONLY hidden-control mismatch -> auto-fix produces 0 errors and hides Template!
            orig_clean = t / "blanket-mismatch-only.zip"
            self._build_admin_export_zip(orig_clean, hidden_slot="image", img_pool_oob=False, prod_mismatch=False)
            clean_bytes_before = orig_clean.read_bytes()
            fixes, out_path = fix_pixozy_zip(orig_clean, fixed_zip)
            self.assertEqual(out_path, fixed_zip)
            self.assertEqual(orig_clean.read_bytes(), clean_bytes_before, "Original ZIP must not be modified")
            self.assertEqual(len(fixes), 1)

            post_errors, post_warnings, post_summary = validate_zip(fixed_zip)
            self.assertEqual(post_errors, [], post_errors)
            self.assertEqual(post_summary["buyer_form"]["leaked_by_mismatch"], [])
            hidden_labels = [h["label"] for h in post_summary["buyer_form"]["hidden_properly"]]
            visible_labels = [v["label"] for v in post_summary["buyer_form"]["visible_always"]]
            self.assertIn("Template", hidden_labels)
            self.assertNotIn("Template", visible_labels)
            self.assertIn("Name", visible_labels)
            self.assertIn("1st Player Character", visible_labels)
            # Confirm defaultOptionId was preserved in the fixed JSON
            with zipfile.ZipFile(fixed_zip, "r") as zf:
                fixed_doc = json.loads(zf.read("artwork.json").decode("utf-8"))
            self.assertEqual(fixed_doc["artwork"]["templates"][0]["layers"][0]["property"]["base_option"]["category"]["valueDefault"], 9001)
            self.assertEqual(fixed_doc["pixozy"]["schema"]["layers"][0]["hiddenControls"], ["option"])
            self.assertEqual(fixed_doc["pixozy"]["schema"]["layers"][0]["controlGroups"], [{"slot": "option", "groupId": "900100"}])

    def test_autofix_hide_single_option_flag(self):
        from diagnose_and_fix_pixozy_zip import fix_pixozy_zip

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            src = t / "single-opt.zip"
            dst = t / "single-opt-fixed.zip"
            doc = self._build_admin_export_zip(src, hidden_slot="option")
            # Remove all hidden controls from Template so it's a visible redundant single-option layer
            del doc["artwork"]["templates"][0]["layers"][0]["multiple_control"]
            del doc["artwork"]["templates"][0]["layers"][0]["property"]["pixozy"]["hiddenControls"]
            del doc["pixozy"]["schema"]["layers"][0]["hiddenControls"]
            with zipfile.ZipFile(src, "w") as zf:
                zf.writestr("artwork.json", json.dumps(doc))

            errors, warnings, summary = validate_zip(src)
            self.assertEqual(errors, [])
            self.assertTrue(any("visible option layer has only 1 choice" in w for w in warnings), warnings)

            fixes, _ = fix_pixozy_zip(src, dst, hide_single_option=True)
            self.assertEqual(len(fixes), 1)
            post_errors, post_warnings, post_summary = validate_zip(dst)
            self.assertEqual(post_errors, [])
            self.assertFalse(any("visible option layer has only 1 choice" in w for w in post_warnings), post_warnings)
            self.assertIn("Template", [h["label"] for h in post_summary["buyer_form"]["hidden_properly"]])

    def test_catches_text_occlusion_invisible_text_and_pip_preview(self):
        """Regression for v2.0.0: blanket name covered by full-frame image + socks PiP undersized preview."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "pip_occlude.zip"
            data = build_stage_from_example(stage, "minimal-calendar-polaroid-info.json")
            # Shrink print rect inside 800x800 while artwork already embeds full-canvas mockup-bg.jpg -> PiP + aspect mismatch!
            data["plan_config"]["imported_previews"]["images"][0]["layers"][0]["rect"] = {
                "left": 180,
                "top": 180,
                "width": 440,
                "height": 300,
                "angle": 0,
            }
            # Put full-canvas opaque mockup ABOVE editable text (overlapping!) + add an off-canvas invisible text layer
            for l in data["templates"][0]["layers"]:
                if l["id"] == 101:  # mockup bg (0..1600)
                    l["index_layer"] = 99
                    l["title"] = "Blanket Color Background"
                if l["id"] == 301:  # editable text inside canvas -> occluded by 101!
                    l["index_layer"] = 2
                    l["property"]["base_text"]["previewShow"] = False
            off_text = copy.deepcopy(next(l for l in data["templates"][0]["layers"] if l["id"] == 301))
            off_text["id"] = 302
            off_text["layer_id"] = 302
            off_text["title"] = "Off-Canvas Name"
            off_text["property"]["base_text"]["previewShow"] = True
            off_text["tools"]["left"] = 2800
            data["templates"][0]["layers"].append(off_text)
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, warnings, _ = validate_zip(out_zip)
            self.assertEqual(errors, [], errors)
            self.assertTrue(any("picture-in-picture" in w for w in warnings), warnings)
            self.assertTrue(any("aspect ratio" in w for w in warnings), warnings)
            self.assertTrue(any("placed ABOVE editable text" in w for w in warnings), warnings)
            self.assertTrue(any("previewShow=false" in w for w in warnings), warnings)
            self.assertTrue(any("outside canvas" in w for w in warnings), warnings)

    def test_validate_store_csv_clean_and_defects(self):
        launch_scripts = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts"
        sys.path.insert(0, str(launch_scripts))
        from validate_store_csv import read_skill_version as launch_ver, validate_store_csv

        self.assertEqual(launch_ver(), "2.7.4")

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Clean universal Shopify / Shoplazza / Shopline CSV
            clean_csv = t / "clean.csv"
            clean_csv.write_text(
                "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Variant Compare At Price,Image Src,Image Position,Image Alt Text,Variant Image\n"
                'custom-block-sign,"Personalized Building Block Name Sign","<p>Custom name sign with bright yellow outer rim.</p>",MyBrand,Home Decor,"custom,gift",FALSE,Size,Small,Color,Yellow Rim,MB-BLK-S,29.99,39.99,https://cdn.mybrand.com/hero-finished-sign.jpg,1,"Finished personalized name sign",https://cdn.mybrand.com/hero-finished-sign.jpg\n'
                'custom-block-sign,,,,,,,Size,Large,Color,Yellow Rim,MB-BLK-L,39.99,49.99,https://cdn.mybrand.com/detail-yellow-border.jpg,2,"Close-up outer yellow border",https://cdn.mybrand.com/detail-yellow-border.jpg\n'
                'custom-block-sign,,,,,,,,,,,,,,https://cdn.mybrand.com/size-chart.jpg,3,"Dimension guide",\n',
                encoding="utf-8",
            )
            errors, warnings, summary = validate_store_csv(
                clean_csv,
                competitor_domains=["duckbe.com", "gossby.com"],
                competitor_brands=["Duckbe", "Gossby"],
            )
            self.assertEqual(errors, [], errors)
            self.assertEqual(warnings, [], warnings)
            self.assertEqual(len(summary["products"]), 1)
            self.assertEqual(summary["products"][0]["variant_count"], 2)
            self.assertEqual(summary["products"][0]["gallery_count"], 3)

            # 2. Defective CSV: blank mockup at Position 1, leaked competitor brand/domain, Compare At < Price, duplicate variant, gap in positions, low-res thumb
            bad_csv = t / "bad.csv"
            bad_csv.write_text(
                "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Variant SKU,Variant Price,Variant Compare At Price,Image Src,Image Position,Image Alt Text,Variant Image\n"
                'bad-socks,"Duckbe Fuzzy Socks","<p>Visit https://duckbe.com for details</p>",Duckbe,Socks,socks,TRUE,Color,Beige,SKU-1,19.99,14.99,https://cdn.example.com/blank-mockup-bg.jpg,1,"Blank sock base",https://cdn.example.com/unlinked-variant.jpg\n'
                'bad-socks,,,,,,,Color,Beige,SKU-2,19.99,,https://cdn.example.com/detail_small.jpg,3,"Detail",\n',
                encoding="utf-8",
            )
            errors2, warnings2, _ = validate_store_csv(
                bad_csv,
                competitor_domains=["duckbe.com"],
                competitor_brands=["Duckbe"],
            )
            self.assertTrue(any("blank/template/preview-base mockup" in e for e in errors2), errors2)
            self.assertTrue(any("competitor domain 'duckbe.com' leaked" in e for e in errors2), errors2)
            self.assertTrue(any("competitor brand 'Duckbe' leaked" in e for e in errors2), errors2)
            self.assertTrue(any("Variant Compare At Price (14.99) < Variant Price (19.99)" in e for e in errors2), errors2)
            self.assertTrue(any("duplicate variant option combination" in e for e in errors2), errors2)
            self.assertTrue(any("not contiguous" in w for w in warnings2), warnings2)
            self.assertTrue(any("low-res thumbnail" in w for w in warnings2), warnings2)
            self.assertTrue(any("Variant Image is not in Image Src gallery" in w for w in warnings2), warnings2)

    def test_transparent_clipart_above_text_no_false_positive_and_scaled_mockup_pip(self):
        """Deep review regression: transparent PNG hat above text must NOT false-alarm; scaled mockup triggers PiP."""
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            out_zip = Path(tmp) / "trans_hat.zip"
            data = build_stage_from_example(stage, "modular-character-clipart-ai-info.json")
            # Put transparent PNG hat (303) ABOVE editable Pet Name (401) -> must NOT warn about occlusion!
            for l in data["templates"][0]["layers"]:
                if l["id"] == 303:
                    l["index_layer"] = 6
                    l["tools"]["width"] = 1600
                    l["tools"]["height"] = 1600
                    l["tools"]["left"] = 0
                    l["tools"]["top"] = 0
                if l["id"] == 401:
                    l["index_layer"] = 5
                if l["id"] == 501:
                    l["index_layer"] = 7
                if l["id"] == 101:
                    # 800x800 with scaleX=2, scaleY=2 fills 1600x1600 canvas
                    l["tools"]["width"] = 800
                    l["tools"]["height"] = 800
                    l["tools"]["scaleX"] = 2
                    l["tools"]["scaleY"] = 2
            data["templates"][0]["layers"].sort(key=lambda x: x["index_layer"], reverse=True)
            # Shrink imported_previews rect to 400x400 inside 800x800 -> scaled 2x mockup must trigger PiP!
            data["plan_config"]["imported_previews"]["images"][0]["layers"][0]["rect"] = {
                "left": 200, "top": 200, "width": 400, "height": 400, "angle": 0,
            }
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, out_zip)
            errors, warnings, _ = validate_zip(out_zip)
            self.assertEqual(errors, [], errors)
            self.assertFalse(any("placed ABOVE editable text" in w for w in warnings), warnings)
            self.assertTrue(any("picture-in-picture" in w for w in warnings), warnings)

    def test_validate_store_csv_deep_edge_cases(self):
        """Deep review regression: unquoted comma, duplicate SKU, unnamed Option2, invalid Published, Chinese/CamelCase blank hero, case-only handle."""
        launch_scripts = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts"
        sys.path.insert(0, str(launch_scripts))
        from validate_store_csv import validate_store_csv

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            edge_csv = t / "edge.csv"
            edge_csv.write_text(
                "Handle,Title,Body (HTML),Vendor,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Image Src,Image Position,Image Alt Text\n"
                'My-Blanket,"Plush Blanket","<img src=\'http://insecure.example/a.jpg\'>",MyBrand,yes,Size,Small,,Pink,DUP-SKU,29.99,https://cdn.mybrand.com/BlankMockup.png,1,"空白底图"\n'
                'my-blanket,,,,,,Large,,Blue,DUP-SKU,$39.99,,2,"Missing src"\n'
                'unquoted-prod,Bad, Title, With Comma,"<p>hi</p>",MyBrand,FALSE,Size,M,,,19.99,https://cdn.mybrand.com/hero.jpg,1,"Hero"\n',
                encoding="utf-8",
            )
            errors, warnings, _ = validate_store_csv(edge_csv)
            self.assertTrue(any("Published must be TRUE or FALSE" in e for e in errors), errors)
            self.assertTrue(any("Option2 Value ('Pink') provided without Option2 Name" in e for e in errors), errors)
            self.assertTrue(any("blank/template/preview-base mockup" in e for e in errors), errors)
            self.assertTrue(any("case-only Handle collision" in e for e in errors), errors)
            self.assertTrue(any("duplicate Variant SKU 'DUP-SKU'" in e for e in errors), errors)
            self.assertTrue(any("without currency symbol" in e for e in errors), errors)
            self.assertTrue(any("Image Position ('2') provided without Image Src" in e for e in errors), errors)
            self.assertTrue(any("extra overflow column(s)" in e for e in errors), errors)
            self.assertTrue(any("insecure http:// or local image src" in w for w in warnings), warnings)

    def test_catches_gossby_export_bugs_1_to_4_and_compatibility_report(self):
        """Regression for v2.1.0: Gossby Building Block Name Sign Bugs 1-4 + Compatibility Risk Summary."""
        import io
        from contextlib import redirect_stdout
        from diagnose_and_fix_pixozy_zip import main as diagnose_main

        doc = {
            "type": "pixozy_artwork_template_export",
            "version": 1,
            "artwork": {
                "id": "art-brick",
                "name": "Personalized Building Block Name Sign",
                "width": 1000,
                "high": 1000,
                "style": "PNG-RGB",
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Default",
                        "layers": [
                            # Bug 1 & Bug 4: Exposed internal variant-mapping option defaulting to Large
                            {
                                "id": 1001,
                                "layer_id": 1001,
                                "index_layer": 7,
                                "visible": True,
                                "title": "Size (map theo variant)",
                                "type": "option",
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Size (map theo variant)",
                                        "requiredOn": True,
                                        "priceOn": False,
                                        "category": {
                                            "valueDefault": 10013,
                                            "apidata": [
                                                {"id": 10011, "name": "Small"},
                                                {"id": 10012, "name": "Medium"},
                                                {"id": 10013, "name": "Large"},
                                            ],
                                        },
                                    },
                                },
                            },
                            # Bug 1 & Bug 4: Exposed internal option defaulting to Small (contradicts 1001!)
                            {
                                "id": 1002,
                                "layer_id": 1002,
                                "index_layer": 6,
                                "visible": True,
                                "title": "Name Size (white)",
                                "type": "option",
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Name Size (white)",
                                        "requiredOn": False,
                                        "priceOn": False,
                                        "category": {
                                            "valueDefault": 10021,
                                            "apidata": [
                                                {"id": 10021, "name": "Small"},
                                                {"id": 10022, "name": "Large"},
                                            ],
                                        },
                                    },
                                },
                            },
                            # Bug 2: Unwired Print Color option (never referenced by any condition/binding)
                            {
                                "id": 1003,
                                "layer_id": 1003,
                                "index_layer": 5,
                                "visible": True,
                                "title": "Print Color",
                                "type": "option",
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Print Color",
                                        "requiredOn": True,
                                        "priceOn": False,
                                        "category": {
                                            "valueDefault": 10031,
                                            "apidata": [
                                                {"id": 10031, "name": "Red"},
                                                {"id": 10032, "name": "Blue"},
                                                {"id": 10033, "name": "Pink"},
                                            ],
                                        },
                                    },
                                },
                            },
                            # Bug 3: Two overlapping Blue text layers with IDENTICAL condition signature + lost stroke!
                            {
                                "id": 1011,
                                "layer_id": 1011,
                                "index_layer": 4,
                                "visible": True,
                                "title": "Name Size (Blue) - Small",
                                "type": "text",
                                "tools": {
                                    "type": "text",
                                    "left": 200,
                                    "top": 400,
                                    "width": 600,
                                    "height": 140,
                                    "text": "LUCAS",
                                    "fill": "#f2f0f2",
                                    "stroke": "#000000",
                                    "strokeWidth": 0,
                                },
                                "property": {
                                    "base_text": {"text": "LUKAS", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Front Name", "option": 1, "inputType": 1},
                                },
                            },
                            {
                                "id": 1012,
                                "layer_id": 1012,
                                "index_layer": 3,
                                "visible": True,
                                "title": "Name Size (Blue) - Large",
                                "type": "text",
                                "tools": {
                                    "type": "text",
                                    "left": 205,
                                    "top": 402,
                                    "width": 590,
                                    "height": 138,
                                    "text": "LUCAS",
                                    "fill": "#f2f0f2",
                                },
                                "property": {
                                    "base_text": {"text": "LUKAS", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Front Name", "option": 1, "inputType": 1},
                                },
                            },
                            # Bug 1: Duplicate visible unconditional Front Name buyer inputs
                            {
                                "id": 1013,
                                "layer_id": 1013,
                                "index_layer": 2,
                                "visible": True,
                                "title": "Front Name",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 100, "width": 400, "height": 80, "text": "LUCAS"},
                                "property": {
                                    "base_text": {"text": "LUKAS", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Front Name", "option": 1, "inputType": 1},
                                },
                            },
                            {
                                "id": 1014,
                                "layer_id": 1014,
                                "index_layer": 1,
                                "visible": True,
                                "title": "Front Name",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 750, "width": 400, "height": 80, "text": "LUCAS"},
                                "property": {
                                    "base_text": {"text": "LUKAS", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Front Name", "option": 1, "inputType": 1},
                                },
                            },
                        ],
                    }
                ],
            },
            "pixozy": {
                "id": "art-brick",
                "name": "Personalized Building Block Name Sign",
                "status": "active",
                "schema": {
                    "version": 1,
                    "name": "Personalized Building Block Name Sign",
                    "mockup": {"url": "https://assets.getpixozy.com/brick.png", "width": 1000, "height": 1000},
                    "printArea": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                    "layers": [
                        {"id": "1001", "type": "option", "label": "Size (map theo variant)"},
                        {"id": "1002", "type": "option", "label": "Name Size (white)"},
                        {"id": "1003", "type": "option", "label": "Print Color"},
                        {
                            "id": "1011",
                            "type": "text",
                            "label": "Name Size (Blue) - Small",
                            "condition": {
                                "logic": "all",
                                "rules": [
                                    {"dependsOnLayerId": "1002", "values": ["10021"]},
                                    {"dependsOnLayerId": "9999", "values": ["1"]},  # Bug 2: missing layer
                                ],
                            },
                        },
                        {
                            "id": "1012",
                            "type": "text",
                            "label": "Name Size (Blue) - Large",
                            "condition": {
                                "logic": "all",
                                "rules": [
                                    {"dependsOnLayerId": "1002", "values": ["10021"]},
                                    {"dependsOnLayerId": "9999", "values": ["1"]},  # identical -> Bug 3 ghosting!
                                ],
                            },
                        },
                        {
                            "id": "1013",
                            "type": "text",
                            "label": "Front Name",
                            "condition": {
                                "logic": "all",
                                "rules": [{"dependsOnLayerId": "1002", "values": ["88888"]}],  # Bug 2: invalid option id
                            },
                        },
                        {"id": "1014", "type": "text", "label": "Front Name"},
                    ],
                },
            },
        }
        # Make 1013 unconditional too by putting invalid option id on 1012 instead, keeping 1013 & 1014 unconditional duplicates
        doc["pixozy"]["schema"]["layers"][4]["condition"]["rules"].append({"dependsOnLayerId": "1002", "values": ["88888"]})
        doc["pixozy"]["schema"]["layers"][3]["condition"]["rules"].append({"dependsOnLayerId": "1002", "values": ["88888"]})
        del doc["pixozy"]["schema"]["layers"][5]["condition"]

        with tempfile.TemporaryDirectory() as tmp:
            zp = Path(tmp) / "gossby-brick.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("artwork.json", json.dumps(doc))

            errors, warnings, summary = validate_zip(zp)
            # Bug 1 checks
            self.assertTrue(any("internal/variant-mapping control" in w for w in warnings), warnings)
            self.assertTrue(any("Duplicate visible unconditional text input 'front name'" in w for w in warnings), warnings)
            # Bug 2 checks
            self.assertTrue(any("dependsOnLayerId '9999' does not match" in e for e in errors), errors)
            self.assertTrue(any("value '88888' not found in option layer 1002" in e for e in errors), errors)
            self.assertTrue(any("Print Color" in w and "not referenced by any condition" in w for w in warnings), warnings)
            # Bug 3 checks
            self.assertTrue(any("Text ghosting conflict" in w for w in warnings), warnings)
            self.assertTrue(any("strokeWidth=0" in w and "outer stroke/border will NOT render" in w for w in warnings), warnings)
            # Bug 4 check
            self.assertTrue(any("Multi-variant size default mismatch" in w for w in warnings), warnings)

            # Compatibility summary check
            compat = summary.get("compatibility")
            self.assertIsInstance(compat, dict)
            self.assertEqual(compat["status"], "BLOCKED")
            self.assertFalse(compat["production_ready"])
            self.assertIn("conditions", compat["detected_components"])
            rc = compat["risk_counts"]
            self.assertGreaterEqual(rc["internal_control_leaks"], 2)
            self.assertGreaterEqual(rc["unwired_visual_options"], 2)
            self.assertGreaterEqual(rc["text_ghosting_conflicts"], 1)
            self.assertGreaterEqual(rc["lost_stroke_or_invisible_text"], 1)
            self.assertEqual(rc["size_default_mismatches"], 1)

            # Confirm diagnose CLI renders compatibility summary cleanly
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_code = diagnose_main([str(zp)])
            self.assertEqual(rc_code, 1)
            out_txt = buf.getvalue()
            self.assertIn("导出兼容性与风险评估", out_txt)
            self.assertIn("BLOCKED", out_txt)
            self.assertIn("文字重影/同位重叠冲突=1", out_txt)
            self.assertIn("多规格 Size 默认值冲突=1", out_txt)

    def test_deep_review_no_false_positives_and_edge_cases(self):
        """Deep review regressions: negate/textLength no ghosting FP, paintBindings no unwired FP, static text no dup FP, string default ID, canonical schema compat."""
        doc = {
            "type": "pixozy_artwork_template_export",
            "version": 1,
            "artwork": {
                "id": "art-clean-adv",
                "name": "Advanced Keychain & Paint Binding",
                "width": 1000,
                "high": 1000,
                "style": "PNG-RGB",
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Default",
                        "layers": [
                            # Color option wired ONLY via pixozy.schema text paintBindings -> must NOT false-alarm unwired!
                            {
                                "id": 2001,
                                "layer_id": 2001,
                                "index_layer": 6,
                                "visible": True,
                                "title": "Print Color",
                                "type": "option",
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Print Color",
                                        "category": {
                                            "valueDefault": 20011,
                                            "apidata": [
                                                {"id": 20011, "name": "Red"},
                                                {"id": 20012, "name": "Blue"},
                                            ],
                                        },
                                    }
                                },
                            },
                            # Two overlapping text layers separated by textLength (1..4 vs 5..8) -> NOT ghosting!
                            {
                                "id": 2002,
                                "layer_id": 2002,
                                "index_layer": 5,
                                "visible": True,
                                "title": "Name Short",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 400, "width": 600, "height": 140, "text": "EMMA"},
                                "property": {
                                    "base_text": {"text": "EMMA", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Name", "option": 1, "inputType": 1},
                                },
                            },
                            {
                                "id": 2003,
                                "layer_id": 2003,
                                "index_layer": 4,
                                "visible": True,
                                "title": "Name Long",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 400, "width": 600, "height": 140, "text": "BENJAMIN"},
                                "property": {
                                    "base_text": {"text": "BENJAMIN", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Name", "option": 1, "inputType": 1},
                                },
                            },
                            # Two overlapping text layers separated by negate=False vs negate=True -> NOT ghosting!
                            {
                                "id": 2004,
                                "layer_id": 2004,
                                "index_layer": 3,
                                "visible": True,
                                "title": "Red Badge",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 700, "width": 400, "height": 100, "text": "RED"},
                                "property": {
                                    "base_text": {"renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Badge", "option": 0},
                                },
                            },
                            {
                                "id": 2005,
                                "layer_id": 2005,
                                "index_layer": 2,
                                "visible": True,
                                "title": "Other Badge",
                                "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 700, "width": 400, "height": 100, "text": "OTHER"},
                                "property": {
                                    "base_text": {"renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Badge", "option": 0},
                                },
                            },
                            # Two static decorative labels (option: 0) with identical title at different positions -> NOT duplicate buyer input!
                            {
                                "id": 2006,
                                "layer_id": 2006,
                                "index_layer": 1,
                                "visible": True,
                                "title": "Static Note",
                                "type": "text",
                                "tools": {"type": "text", "left": 50, "top": 50, "width": 200, "height": 40, "text": "EST 2026"},
                                "property": {
                                    "base_text": {"renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Static Note", "option": 0},
                                },
                            },
                            {
                                "id": 2007,
                                "layer_id": 2007,
                                "index_layer": 0,
                                "visible": True,
                                "title": "Static Note",
                                "type": "text",
                                "tools": {"type": "text", "left": 50, "top": 900, "width": 200, "height": 40, "text": "HANDMADE"},
                                "property": {
                                    "base_text": {"renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Static Note", "option": 0},
                                },
                            },
                        ],
                    }
                ],
            },
            "pixozy": {
                "id": "art-clean-adv",
                "name": "Advanced Keychain & Paint Binding",
                "schema": {
                    "version": 1,
                    "name": "Advanced Keychain & Paint Binding",
                    "mockup": {"url": "https://assets.getpixozy.com/m.png", "width": 1000, "height": 1000},
                    "printArea": {"x": 0, "y": 0, "width": 1000, "height": 1000},
                    "layers": [
                        {"id": "2001", "type": "option", "label": "Print Color"},
                        {
                            "id": "2002",
                            "type": "text",
                            "label": "Name Short",
                            "condition": {"rules": [{"dependsOnLayerId": "2002", "values": [], "textLength": {"min": 1, "max": 4}}]},
                            "config": {"text": {"paintBindings": [{"sourceLayerId": "2001", "slot": "fill", "colors": ["#ff0000", "#0000ff"]}]}},
                        },
                        {
                            "id": "2003",
                            "type": "text",
                            "label": "Name Long",
                            "condition": {"rules": [{"dependsOnLayerId": "2002", "values": [], "textLength": {"min": 5, "max": 8}}]},
                        },
                        {
                            "id": "2004",
                            "type": "text",
                            "label": "Red Badge",
                            "condition": {"rules": [{"dependsOnLayerId": "2001", "values": ["20011"], "negate": False}]},
                        },
                        {
                            "id": "2005",
                            "type": "text",
                            "label": "Other Badge",
                            "condition": {"rules": [{"dependsOnLayerId": "2001", "values": ["20011"], "negate": True}]},
                        },
                        {"id": "2006", "type": "text", "label": "Static Note"},
                        {"id": "2007", "type": "text", "label": "Static Note"},
                    ],
                },
            },
        }
        # Point 2002's textLength condition at a real separate layer 2006 or keep 2002 unconditional?
        # Use a dedicated root input layer 2001? Better: make 2002 & 2003 depend on 2006 (avoiding self-dependency error)
        doc["pixozy"]["schema"]["layers"][1]["condition"]["rules"][0]["dependsOnLayerId"] = "2006"
        doc["pixozy"]["schema"]["layers"][2]["condition"]["rules"][0]["dependsOnLayerId"] = "2006"

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            zp = t / "clean-adv.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("artwork.json", json.dumps(doc))
            errors, warnings, summary = validate_zip(zp)
            self.assertEqual(errors, [], errors)
            self.assertEqual(warnings, [], f"Unexpected false-positive warnings: {warnings}")
            self.assertEqual(summary["compatibility"]["status"], "READY")

            # Standalone canonical_pixozy_schema must also emit compatibility summary & catch bad dependsOnLayerId
            schema_zip = t / "canonical-only.zip"
            canon_doc = {
                "version": 1,
                "name": "Standalone Schema",
                "mockup": {"url": "https://assets.getpixozy.com/m.png", "width": 800, "height": 800},
                "layers": [
                    {"id": "1", "type": "option", "label": "Color", "hiddenControls": ["image"]},
                    {"id": "2", "type": "text", "label": "Name", "condition": {"rules": [{"dependsOnLayerId": "999", "values": ["1"]}]}},
                ],
            }
            with zipfile.ZipFile(schema_zip, "w") as zf:
                zf.writestr("artwork.json", json.dumps(canon_doc))
            s_errors, _, s_summary = validate_zip(schema_zip)
            self.assertEqual(s_summary["format"], "canonical_pixozy_schema")
            self.assertEqual(s_summary["compatibility"]["status"], "BLOCKED")
            self.assertEqual(s_summary["compatibility"]["risk_counts"]["hidden_control_mismatches"], 1)
            self.assertTrue(any("dependsOnLayerId '999'" in e for e in s_errors), s_errors)

    def test_feedback_collector_redaction_dedup_and_stats(self):
        """Verify collect_pixozy_feedback.py redacts secrets/PII, dedups fingerprints, generates Issue draft/URL, and aggregates stats."""
        from collect_pixozy_feedback import (
            aggregate_feedback_stats,
            build_feedback_record,
            build_prefilled_github_issue_url,
            redact_text,
            render_github_issue_markdown,
            save_feedback_bundle,
        )

        # 1. Privacy redaction unit test
        dirty = (
            "Merchant alice@secretshop.com at https://my-private-brand.myshopify.com/admin?token=abc123 "
            "using /Users/alice/private/raw.zip with Bearer eyJhbGciOiJIUzI1NiJ9.abcdef123456 and shpat_1234567890abcdef1234"
        )
        cleaned = redact_text(dirty)
        self.assertNotIn("alice@secretshop.com", cleaned)
        self.assertNotIn("my-private-brand", cleaned)
        self.assertNotIn("token=abc123", cleaned)
        self.assertNotIn("/Users/alice", cleaned)
        self.assertNotIn("eyJhbGci", cleaned)
        self.assertNotIn("shpat_123456", cleaned)
        self.assertIn("<redacted-email>", cleaned)
        self.assertIn("<redacted-shop>", cleaned)
        self.assertIn("<local-home>", cleaned)
        self.assertIn("<redacted-secret>", cleaned)

        # 2. End-to-end collection + dedup + stats on a defective Admin export ZIP
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            zpath = t / "blanket.zip"
            fb_dir = t / "feedback"
            self._build_admin_export_zip(zpath, hidden_slot="image", img_pool_oob=False, prod_mismatch=False)

            rec1 = build_feedback_record(
                category="export-bug",
                summary_text="Template leaked for alice@shop.com on https://demo1.myshoplaza.com",
                expected="Template should stay hidden",
                actual="Template appears at /Users/alice/Desktop/test.zip",
                source_platform="Gossby",
                target_platform="Shoplazza",
                collector_version="0.2.87",
                source_url="https://gossby.com/en-us/product/123?utm_source=secret",
                stage="3-tools-zip",
                zip_path=zpath,
            )
            saved1 = save_feedback_bundle(rec1, fb_dir)
            self.assertTrue(saved1["json"].is_file())
            self.assertTrue(saved1["markdown"].is_file())
            self.assertTrue(saved1["log"].is_file())

            md_text = saved1["markdown"].read_text(encoding="utf-8")
            self.assertNotIn("alice@shop.com", md_text)
            self.assertNotIn("demo1.myshoplaza.com", md_text)
            self.assertNotIn("/Users/alice", md_text)
            self.assertNotIn("utm_source=secret", md_text)
            self.assertIn("hidden_control_mismatches", md_text)

            title, body = render_github_issue_markdown(rec1)
            url = build_prefilled_github_issue_url(title, body, "export-bug")
            self.assertTrue(url.startswith("https://github.com/lmafwo/pixozy-skills/issues/new?"))

            # Second identical defect from a different product -> MUST share the same dedup fingerprint!
            rec2 = build_feedback_record(
                category="export-bug",
                summary_text="Another blanket with same Template leak",
                source_platform="Gossby",
                target_platform="Shopify",
                stage="3-tools-zip",
                zip_path=zpath,
            )
            self.assertEqual(rec1["fingerprint"], rec2["fingerprint"])
            save_feedback_bundle(rec2, fb_dir)

            stats = aggregate_feedback_stats(fb_dir)
            self.assertEqual(stats["total_records"], 2)
            self.assertEqual(stats["unique_fingerprints"], 1)
            self.assertEqual(stats["by_category"]["export-bug"], 2)
            self.assertEqual(stats["by_source_platform"]["Gossby"], 2)
            self.assertEqual(stats["top_risks"]["hidden_control_mismatches"], 2)
            self.assertEqual(stats["top_fingerprints"][0]["count"], 2)

    def test_adversarial_review_fixes_redaction_cli_and_visible_false(self):
        """Adversarial review regressions: full redaction coverage, missing path exit 2, webhook fail exit 1, no same-second overwrite, MD escaping, visible=False no FP."""
        import io
        from contextlib import redirect_stderr, redirect_stdout
        from collect_pixozy_feedback import main as fb_main, redact_text, render_github_issue_markdown, build_feedback_record

        # 1. Expanded privacy redaction checks
        r1 = redact_text("https://admin.shopify.com/store/secret-brand-42/products/999?tab=1")
        self.assertNotIn("secret-brand-42", r1)
        self.assertNotIn("tab=1", r1)
        self.assertIn("https://admin.shopify.com/store/<redacted-shop>/products/999?<redacted-query>", r1)

        r2 = redact_text("https://my-brand.shoplazza.com/admin?sig=abc and https://my-brand.shoplineapp.com/admin")
        self.assertNotIn("my-brand", r2)
        self.assertNotIn("sig=abc", r2)

        r3 = redact_text("font (https://cdn.example.com/a.ttf?Expires=999&Signature=TOPSECRET) failed")
        self.assertNotIn("TOPSECRET", r3)
        self.assertIn("(https://cdn.example.com/a.ttf?<redacted-query>) failed", r3)

        r4 = redact_text("github_pat_11AAAAAA_BBBBBBBBBBBBBBBBBBBB xoxb-1234567890-abcdefg https://alice:supersecret@hook.example.com/x")
        self.assertNotIn("11AAAAAA", r4)
        self.assertNotIn("1234567890", r4)
        self.assertNotIn("alice", r4)
        self.assertNotIn("supersecret", r4)
        self.assertIn("https://<redacted-auth>@hook.example.com/x", r4)

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 2. Non-existent --zip must return exit 2 and NOT pollute feedback-log.jsonl
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_missing = fb_main(["--zip", str(t / "nope.zip"), "--summary", "typo", "--out-dir", str(t)])
            self.assertEqual(rc_missing, 2)
            self.assertFalse((t / "feedback-log.jsonl").exists())

            # 3. Failed --submit-webhook must return exit 1
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc_wh = fb_main(["--summary", "wh fail", "--submit-webhook", "http://insecure.example/hook", "--out-dir", str(t / "wh"), "--json"])
            self.assertEqual(rc_wh, 1)

            # 4. Same-second same-fingerprint bundles must NOT overwrite each other
            fb_dir = t / "dup"
            with redirect_stdout(io.StringIO()):
                rc_a = fb_main(["--summary", "same sec", "--stage-note", "1-source=has | pipe\nline2", "--out-dir", str(fb_dir)])
                rc_b = fb_main(["--summary", "same sec", "--out-dir", str(fb_dir)])
            self.assertEqual((rc_a, rc_b), (0, 0))
            bundle_dirs = [p for p in fb_dir.iterdir() if p.is_dir()]
            self.assertEqual(len(bundle_dirs), 2)

            # 5. Markdown title single-line & table pipe/newline escaping
            rec_md = build_feedback_record(
                category="export-bug",
                summary_text="Line1\nLine2",
                stage_notes={"1-source": "has | pipe\nand newline"},
            )
            title, body = render_github_issue_markdown(rec_md)
            self.assertNotIn("\n", title)
            self.assertIn("| 1. 来源站点 | has \\| pipe and newline |", body)

            # 6. visible: false disabled text layer must NOT trigger text ghosting or duplicate input warnings
            doc_vis_false = {
                "name": "Disabled Draft Layer Test",
                "width": 1000,
                "high": 1000,
                "templates": [{
                    "id": 1,
                    "tid": 1,
                    "name": "Default",
                    "layers": [
                        {
                            "id": 1, "index_layer": 2, "visible": True, "title": "Front Name", "type": "text",
                            "tools": {"type": "text", "left": 200, "top": 400, "width": 500, "height": 120, "text": "LUCAS"},
                            "property": {"base_text": {"text": "LUCAS", "option": 1, "renderToCanvas": True, "previewShow": True}, "individuation_text": {"option": 1, "inputType": 1}},
                        },
                        {
                            "id": 2, "index_layer": 1, "visible": False, "title": "Front Name", "type": "text",
                            "tools": {"type": "text", "left": 200, "top": 400, "width": 500, "height": 120, "text": "LUCAS"},
                            "property": {"base_text": {"text": "LUCAS", "option": 1, "renderToCanvas": True, "previewShow": True}, "individuation_text": {"option": 1, "inputType": 1}},
                        },
                    ],
                }],
            }
            zp = t / "vis_false.zip"
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(doc_vis_false))
            errs, warns, _ = validate_zip(zp)
            self.assertEqual(errs, [], errs)
            self.assertFalse(any("Text ghosting conflict" in w for w in warns), warns)
            self.assertFalse(any("Duplicate visible unconditional" in w for w in warns), warns)

    def test_feedback_pixozy_relay_feishu_card_and_support_copy_card(self):
        """Regression for v2.2.0: --submit-pixozy receipt flow, native Feishu interactive card + HMAC sign + error code check, and WeChat copy card."""
        import io
        from unittest.mock import patch
        from collect_pixozy_feedback import (
            build_feedback_record,
            build_feishu_card_payload,
            render_support_copy_card,
            sign_feishu_webhook,
            submit_to_pixozy,
            submit_webhook,
        )

        rec = build_feedback_record(
            category="export-bug",
            summary_text="积木姓名牌颜色不联动",
            source_platform="Gossby",
            target_platform="Shoplazza",
            collector_version="0.2.87",
            stage="3-tools-zip",
            actual="切换 Blue 无变化",
            expected="切换 Blue 显示蓝色底板",
        )

        # 1. Native Feishu interactive card + HMAC-SHA256 signing
        card = build_feishu_card_payload(rec, receipt_id="FB-20261223-AABBCC", feishu_secret="my-secret", now_ts=1766460000)
        self.assertEqual(card["msg_type"], "interactive")
        self.assertEqual(card["card"]["header"]["template"], "red")
        self.assertIn("FB-20261223-AABBCC", card["card"]["header"]["title"]["content"])
        self.assertEqual(card["timestamp"], "1766460000")
        self.assertEqual(card["sign"], sign_feishu_webhook("1766460000", "my-secret"))

        # 2. WeChat / Feishu compact copy card
        copy_card = render_support_copy_card(rec, receipt_id="FB-20261223-AABBCC")
        self.assertIn("FB-20261223-AABBCC", copy_card)
        self.assertIn("Gossby → Shoplazza", copy_card)
        self.assertIn("积木姓名牌颜色不联动", copy_card)

        class _FakeResp:
            def __init__(self, status: int, body: str):
                self.status = status
                self._body = body.encode("utf-8")

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        # 3. submit_webhook auto-detects Feishu URL and catches HTTP 200 with Feishu code != 0
        feishu_url = "https://open.feishu.cn/open-apis/bot/v2/hook/11111111-2222-3333-4444-555555555555"
        sent_bodies = []

        def _fake_feishu_err(req, timeout=None):
            sent_bodies.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp(200, json.dumps({"code": 19021, "msg": "sign match fail"}))

        with patch("urllib.request.urlopen", side_effect=_fake_feishu_err):
            ok, detail = submit_webhook(feishu_url, rec)
        self.assertFalse(ok)
        self.assertIn("19021", detail)
        self.assertEqual(sent_bodies[0]["msg_type"], "interactive")

        # 4. submit_to_pixozy returns parsed receiptId
        def _fake_pixozy_ok(req, timeout=None):
            return _FakeResp(201, json.dumps({"ok": True, "receiptId": "FB-20261223-99EEFF", "delivered": "feishu"}))

        with patch("urllib.request.urlopen", side_effect=_fake_pixozy_ok):
            ok_p, rcpt, detail_p = submit_to_pixozy(rec, endpoint="https://app.getpixozy.com/api/public/skills-feedback")
        self.assertTrue(ok_p)
        self.assertEqual(rcpt, "FB-20261223-99EEFF")
        self.assertIn("201", detail_p)

    def test_multilingual_target_locale_csv_and_zip_font_cmap_audits(self):
        """Regression for v2.3.0: EN->DE CSV translation/metric/comma-decimal checks + ZIP SFNT cmap glyph & buyer-label audit."""
        launch_scripts = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts"
        sys.path.insert(0, str(launch_scripts))
        from validate_store_csv import validate_store_csv
        from validate_pixozy_zip import check_font_locale_glyphs

        def build_ttf_with_unicode_range(start_cp: int, end_cp: int) -> bytes:
            """Build a genuine minimal TTF whose Format 4 cmap covers [start_cp, end_cp] cleanly."""
            head = bytearray(54)
            struct.pack_into(">II", head, 0, 0x00010000, 0x00010000)
            struct.pack_into(">I", head, 12, 0x5F0F3CF5)
            struct.pack_into(">HH", head, 16, 0x000B, 1000)
            struct.pack_into(">hhhh", head, 36, 0, 0, 500, 700)
            struct.pack_into(">HHhh", head, 44, 0, 8, 2, 0)

            hhea = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, 800, -200, 0, 500, 0, 0, 500, 1, 0, 0, 0, 0, 0, 0, 0, 1)
            maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0)
            hmtx = struct.pack(">Hh", 500, 0)
            loca = struct.pack(">HH", 0, 0)
            glyf = b"\x00\x00\x00\x00"

            # 2 segments: [start_cp..end_cp] mapped to glyph 1..N (idDelta = 1 - start_cp), plus sentinel 0xFFFF
            id_delta = (1 - start_cp) & 0xFFFF
            subtable = (
                struct.pack(">HHHHHHH", 4, 32, 0, 4, 4, 1, 0)
                + struct.pack(">HH", end_cp, 0xFFFF)
                + struct.pack(">H", 0)
                + struct.pack(">HH", start_cp, 0xFFFF)
                + struct.pack(">HH", id_delta, 1)
                + struct.pack(">HH", 0, 0)
            )
            cmap = struct.pack(">HH", 0, 1) + struct.pack(">HHI", 3, 1, 12) + subtable
            name_str = "PixozyDE".encode("utf-16-be")
            name = struct.pack(">HHH", 0, 1, 18) + struct.pack(">HHHHHH", 3, 1, 0x0409, 1, len(name_str), 0) + name_str
            post = struct.pack(">IIhhIIIII", 0x00030000, 0, -100, 50, 0, 0, 0, 0, 0)

            tables = {
                b"cmap": cmap, b"glyf": glyf, b"head": bytes(head), b"hhea": hhea,
                b"hmtx": hmtx, b"loca": loca, b"maxp": maxp, b"name": name, b"post": post,
            }
            tags = sorted(tables.keys())
            num_tables = len(tags)
            entry_sel = num_tables.bit_length() - 1
            search_range = (1 << entry_sel) * 16
            range_shift = num_tables * 16 - search_range
            header = struct.pack(">IHHHH", 0x00010000, num_tables, search_range, entry_sel, range_shift)
            offset = 12 + num_tables * 16
            records = []
            body = bytearray()
            for tag in tags:
                tdata = tables[tag]
                pad = (4 - len(tdata) % 4) % 4
                records.append(struct.pack(">4sIII", tag, _sfnt_checksum(tdata), offset, len(tdata)))
                body.extend(tdata + b"\x00" * pad)
                offset += len(tdata) + pad
            font_bytes = bytearray(header + b"".join(records) + body)
            head_off = struct.unpack(">I", records[tags.index(b"head")][8:12])[0]
            adj = (0xB1B0AFBA - _sfnt_checksum(bytes(font_bytes))) & 0xFFFFFFFF
            struct.pack_into(">I", font_bytes, head_off + 8, adj)
            return bytes(font_bytes)

        # 1. SFNT cmap check: ASCII-only test font misses German ÄÖÜäöüß; Latin-1 font covers all of them
        missing_ascii = check_font_locale_glyphs(VALID_TEST_TTF, "de")
        self.assertEqual(missing_ascii, list("ÄÖÜäöüß"))
        de_ttf = build_ttf_with_unicode_range(0x0020, 0x00FF)
        self.assertEqual(check_font_locale_glyphs(de_ttf, "de"), [])

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 2. Clean German CSV passes with 0 errors and 0 warnings
            clean_de = t / "clean-de.csv"
            clean_de.write_text(
                "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Variant Compare At Price,Image Src,Image Position,Image Alt Text,Variant Image\n"
                'personalisiertes-bausteine-namensschild,"Personalisiertes Bausteine-Namensschild","<p>Individuelles Namensschild (20 × 8 cm) mit gelbem Rand.</p>",MeinShop,Wohndeko,"geschenk,personalisiert",FALSE,Größe,Klein,Farbe,Rot,DE-BLK-S,29.99,39.99,https://cdn.meinshop.de/hero-namensschild.jpg,1,"Fertiges personalisiertes Bausteine-Namensschild",https://cdn.meinshop.de/hero-namensschild.jpg\n'
                'personalisiertes-bausteine-namensschild,,,,,,,Größe,Groß,Farbe,Blau,DE-BLK-L,39.99,49.99,https://cdn.meinshop.de/detail-rand.jpg,2,"Nahaufnahme gelber Außenrand",https://cdn.meinshop.de/detail-rand.jpg\n',
                encoding="utf-8",
            )
            e_ok, w_ok, s_ok = validate_store_csv(clean_de, target_locale="de-DE")
            self.assertEqual(e_ok, [], e_ok)
            self.assertEqual(w_ok, [], w_ok)
            self.assertEqual(s_ok["target_locale"], "de")

            # 3. Defective German CSV catches comma-decimal price, untranslated English copy/options, and imperial-only inches
            bad_de = t / "bad-de.csv"
            bad_de.write_text(
                "Handle,Title,Body (HTML),Vendor,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Image Src,Image Position,Image Alt Text\n"
                'bad-de-blanket,"Personalized Plush Blanket","<p>Gift for Husband. Size: 50 x 60 in. Machine wash cold.</p>",MeinShop,FALSE,Size,Small,Color,Red,DE-1,"29,99",https://cdn.meinshop.de/hero.jpg,1,"Personalized blanket"\n',
                encoding="utf-8",
            )
            e_bad, w_bad, _ = validate_store_csv(bad_de, target_locale="de")
            self.assertTrue(any("European comma decimal" in e for e in e_bad), e_bad)
            self.assertTrue(any("Title still contains untranslated English" in w for w in w_bad), w_bad)
            self.assertTrue(any("Option1 Name 'Size' appears untranslated English" in w for w in w_bad), w_bad)
            self.assertTrue(any("Option1 Value 'Small' appears untranslated English" in w for w in w_bad), w_bad)
            self.assertTrue(any("Option2 Name 'Color' appears untranslated English" in w for w in w_bad), w_bad)
            self.assertTrue(any("Option2 Value 'Red' appears untranslated English" in w for w in w_bad), w_bad)
            self.assertTrue(any("imperial inches without metric cm" in w for w in w_bad), w_bad)

            # 4. ZIP --target-locale de catches missing font glyphs & untranslated buyer labels, then passes once localized
            stage = t / "stage_de"
            en_zip = t / "en-for-de.zip"
            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            # Add an untranslated English buyer label + option choice
            for l in data["templates"][0]["layers"]:
                if l["id"] == 401:
                    l["title"] = "Custom Name"
                if l["id"] == 201:
                    l["title"] = "Color"
                    l["property"]["base_option"]["category"]["apidata"][0]["name"] = "Red"
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            pack_zip(stage, en_zip)
            ze, zw, zs = validate_zip(en_zip, target_locale="de")
            self.assertEqual(ze, [], ze)
            self.assertTrue(any("missing 7 required 'de' glyph(s)" in w for w in zw), zw)
            self.assertTrue(any("Custom Name" in w and "untranslated English" in w for w in zw), zw)
            self.assertTrue(any("['Red']" in w and "untranslated English" in w for w in zw), zw)
            self.assertGreaterEqual(zs["compatibility"]["risk_counts"]["missing_locale_glyphs"], 1)
            self.assertGreaterEqual(zs["compatibility"]["risk_counts"]["untranslated_buyer_labels"], 2)

            # Localize font + buyer labels + options -> 0 warnings!
            (stage / "uploads/pixozy/fonts/serif.otf").write_bytes(de_ttf)
            for l in data["templates"][0]["layers"]:
                if l["id"] == 401:
                    l["title"] = "Wunschname"
                    l["tools"]["text"] = "LUKAS & MÜLLER"
                    l["property"]["base_text"]["text"] = "LUKAS & MÜLLER"
                    l["property"]["individuation_text"]["title"] = "Wunschname"
                if l["id"] == 301:
                    l["title"] = "Foto hochladen"
                    l["property"]["imageUpload"]["title"] = "Foto hochladen"
                if l["id"] == 201:
                    l["title"] = "Sockel-Option"
                    l["property"]["base_option"]["text"] = "Sockel-Option"
                    l["property"]["base_option"]["category"]["apidata"][0]["name"] = "Ohne Sockel"
                    l["property"]["base_option"]["category"]["apidata"][1]["name"] = "Holzsockel (+LED)"
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data), encoding="utf-8")
            de_zip = t / "clean-de.zip"
            pack_zip(stage, de_zip)
            ze2, zw2, zs2 = validate_zip(de_zip, target_locale="de")
            self.assertEqual(ze2, [], ze2)
            self.assertEqual(zw2, [], zw2)
            self.assertEqual(zs2["compatibility"]["status"], "READY")

    def test_v230_deep_review_i18n_cognates_buyer_labels_aliases_and_canonical_schema(self):
        """Deep review regressions for v2.3.0: DE/FR native cognates no FP, forgotten individuation/base_option/schema labels caught, locale aliases + unknown warning, canonical schema parity."""
        launch_scripts = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts"
        sys.path.insert(0, str(launch_scripts))
        from validate_store_csv import normalize_locale as csv_norm, validate_store_csv
        from validate_pixozy_zip import normalize_locale as zip_norm

        # 1. Locale alias normalization
        self.assertEqual(csv_norm("german"), "de")
        self.assertEqual(csv_norm("Deutsch"), "de")
        self.assertEqual(csv_norm("Français"), "fr")
        self.assertEqual(zip_norm("德语"), "de")
        self.assertEqual(zip_norm("日本語"), "ja")

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 2. Authentic German & French CSVs with native cognates (Beige/Gold/Orange/Pink/Style) -> 0 errors, 0 warnings!
            de_csv = t / "authentic-de.csv"
            de_csv.write_text(
                "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Image Src,Image Position,Image Alt Text\n"
                'kuscheldecke-mit-namen,"Kuscheldecke mit Namen","<p>Weiche Decke 130 × 150 cm.</p>",MeinShop,Decken,"decke,geschenk",FALSE,Größe,Klein,Farbe,Beige,DE-1,39.99,https://cdn.de/hero.jpg,1,"Kuscheldecke Beige"\n'
                'kuscheldecke-mit-namen,,,,,,,Größe,Mittel,Farbe,Gold,DE-2,49.99,https://cdn.de/2.jpg,2,"Kuscheldecke Gold"\n'
                'kuscheldecke-mit-namen,,,,,,,Größe,Groß,Farbe,Orange,DE-3,59.99,https://cdn.de/3.jpg,3,"Kuscheldecke Orange"\n'
                'kuscheldecke-mit-namen,,,,,,,Größe,Groß,Farbe,Pink,DE-4,59.99,https://cdn.de/4.jpg,4,"Kuscheldecke Pink"\n',
                encoding="utf-8",
            )
            e_de, w_de, s_de = validate_store_csv(de_csv, target_locale="german")
            self.assertEqual(e_de, [], e_de)
            self.assertEqual(w_de, [], w_de)
            self.assertEqual(s_de["target_locale"], "de")

            fr_csv = t / "authentic-fr.csv"
            fr_csv.write_text(
                "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Option2 Name,Option2 Value,Variant SKU,Variant Price,Image Src,Image Position,Image Alt Text\n"
                'plaque-prenom,"Plaque Prénom Personnalisée","<p>Format 20 × 10 cm.</p>",MaBoutique,Déco,"cadeau",FALSE,Style,Classique,Couleur,Orange,FR-1,29.99,https://cdn.fr/hero.jpg,1,"Plaque Orange"\n'
                'plaque-prenom,,,,,,,Style,Moderne,Couleur,Beige,FR-2,29.99,https://cdn.fr/2.jpg,2,"Plaque Beige"\n',
                encoding="utf-8",
            )
            e_fr, w_fr, _ = validate_store_csv(fr_csv, target_locale="fr")
            self.assertEqual(e_fr, [], e_fr)
            self.assertEqual(w_fr, [], w_fr)

            # Unrecognized locale emits explicit warning instead of silently skipping
            _, w_unk, _ = validate_store_csv(de_csv, target_locale="klingon")
            self.assertTrue(any("Unrecognized --target-locale" in w for w in w_unk), w_unk)

            # 3. Partially translated ZIP: layer.title translated, but individuation_text.title / base_option.text / schema.label forgotten -> MUST catch!
            partial_doc = {
                "type": "pixozy_artwork_template_export",
                "version": 1,
                "artwork": {
                    "id": "art-partial",
                    "name": "Partial DE",
                    "width": 1000,
                    "high": 1000,
                    "templates": [{
                        "id": 1, "tid": 1, "name": "Default",
                        "layers": [
                            {
                                "id": 101, "index_layer": 2, "visible": True, "title": "Wunschname", "type": "text",
                                "tools": {"type": "text", "left": 200, "top": 400, "width": 500, "height": 100, "text": "LUKAS"},
                                "property": {
                                    "base_text": {"text": "LUKAS", "option": 1, "renderToCanvas": True, "previewShow": True},
                                    "individuation_text": {"title": "Front Name", "option": 1, "inputType": 1},
                                },
                            },
                            {
                                "id": 102, "index_layer": 1, "visible": True, "title": "Druckfarbe", "type": "option",
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Print Color",
                                        "category": {
                                            "valueDefault": 1,
                                            "apidata": [{"id": 1, "name": "Rot"}, {"id": 2, "name": "Beige"}],
                                        },
                                    },
                                },
                            },
                        ],
                    }],
                },
                "pixozy": {
                    "id": "art-partial", "name": "Partial DE",
                    "schema": {
                        "version": 1, "name": "Partial DE",
                        "mockup": {"url": "https://assets.getpixozy.com/m.png", "width": 1000, "height": 1000},
                        "layers": [
                            {"id": "101", "type": "text", "label": "Front Name"},
                            {"id": "102", "type": "option", "label": "Print Color"},
                        ],
                    },
                },
            }
            zp_part = t / "partial.zip"
            with zipfile.ZipFile(zp_part, "w") as zf:
                zf.writestr("artwork.json", json.dumps(partial_doc))
            ep, wp, sp = validate_zip(zp_part, target_locale="Deutsch")
            self.assertEqual(ep, [], ep)
            self.assertEqual(sp["target_locale"], "de")
            self.assertTrue(any("individuation_text.title='Front Name'" in w for w in wp), wp)
            self.assertTrue(any("base_option.text='Print Color'" in w for w in wp), wp)
            # Native German cognate 'Beige' must NOT trigger option-value false positive
            self.assertFalse(any("['Beige']" in w for w in wp), wp)

            # 4. Canonical schema export honors --target-locale & exposes both new risk_counts keys
            zp_canon = t / "canon_de.zip"
            canon_doc = {
                "version": 1, "name": "Canon DE",
                "mockup": {"url": "https://assets.getpixozy.com/m.png", "width": 800, "height": 800},
                "layers": [{"id": "1", "type": "text", "label": "Front Name"}],
            }
            with zipfile.ZipFile(zp_canon, "w") as zf:
                zf.writestr("artwork.json", json.dumps(canon_doc))
            ec, wc, sc = validate_zip(zp_canon, target_locale="de")
            self.assertEqual(ec, [], ec)
            self.assertTrue(any("Front Name" in w and "untranslated English" in w for w in wc), wc)
            self.assertIn("missing_locale_glyphs", sc["compatibility"]["risk_counts"])
            self.assertEqual(sc["compatibility"]["risk_counts"]["untranslated_buyer_labels"], 1)

    def test_v240_aes_123456_zip_localization_extract_apply_recompress_and_font_swap(self):
        """Regression for v2.4.0: 123456 WinZip AES-256 decrypt -> extract -> translate -> font swap -> re-compress 123456 -> validate."""
        import pixozy_zip_io as zio
        from localize_pixozy_zip import (
            extract_translatable_strings_from_doc,
            localize_pixozy_zip,
        )

        # Build a Latin-1 font covering German ÄÖÜäöüß for font replacement test
        def build_de_ttf() -> bytes:
            head = bytearray(54)
            struct.pack_into(">II", head, 0, 0x00010000, 0x00010000)
            struct.pack_into(">I", head, 12, 0x5F0F3CF5)
            struct.pack_into(">HH", head, 16, 0x000B, 1000)
            struct.pack_into(">hhhh", head, 36, 0, 0, 500, 700)
            struct.pack_into(">HHhh", head, 44, 0, 8, 2, 0)
            hhea = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, 800, -200, 0, 500, 0, 0, 500, 1, 0, 0, 0, 0, 0, 0, 0, 1)
            maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0)
            hmtx = struct.pack(">Hh", 500, 0)
            loca = struct.pack(">HH", 0, 0)
            glyf = b"\x00\x00\x00\x00"
            subtable = (
                struct.pack(">HHHHHHH", 4, 32, 0, 4, 4, 1, 0)
                + struct.pack(">HH", 0x00FF, 0xFFFF)
                + struct.pack(">H", 0)
                + struct.pack(">HH", 0x0020, 0xFFFF)
                + struct.pack(">HH", (1 - 0x0020) & 0xFFFF, 1)
                + struct.pack(">HH", 0, 0)
            )
            cmap = struct.pack(">HH", 0, 1) + struct.pack(">HHI", 3, 1, 12) + subtable
            name_str = "PixozyDE".encode("utf-16-be")
            name = struct.pack(">HHH", 0, 1, 18) + struct.pack(">HHHHHH", 3, 1, 0x0409, 1, len(name_str), 0) + name_str
            post = struct.pack(">IIhhIIIII", 0x00030000, 0, -100, 50, 0, 0, 0, 0, 0)
            tables = {b"cmap": cmap, b"glyf": glyf, b"head": bytes(head), b"hhea": hhea, b"hmtx": hmtx, b"loca": loca, b"maxp": maxp, b"name": name, b"post": post}
            tags = sorted(tables.keys())
            nt = len(tags)
            es = nt.bit_length() - 1
            header = struct.pack(">IHHHH", 0x00010000, nt, (1 << es) * 16, es, nt * 16 - (1 << es) * 16)
            off = 12 + nt * 16
            recs, body = [], bytearray()
            for tag in tags:
                td = tables[tag]
                pad = (4 - len(td) % 4) % 4
                recs.append(struct.pack(">4sIII", tag, _sfnt_checksum(td), off, len(td)))
                body.extend(td + b"\x00" * pad)
                off += len(td) + pad
            fb = bytearray(header + b"".join(recs) + body)
            hoff = struct.unpack(">I", recs[tags.index(b"head")][8:12])[0]
            struct.pack_into(">I", fb, hoff + 8, (0xB1B0AFBA - _sfnt_checksum(bytes(fb))) & 0xFFFFFFFF)
            return bytes(fb)

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            stage = t / "stage"
            enc_zip = t / "tools-export-123456.zip"
            out_de_zip = t / "tools-export-de-123456.zip"
            de_font_file = t / "full-latin.otf"
            de_font_file.write_bytes(build_de_ttf())

            data = build_stage_from_example(stage, "minimal-acrylic-nightlight-info.json")
            # Put English buyer labels & option values + an internal hidden option that MUST NOT be translated
            for l in data["templates"][0]["layers"]:
                if l["id"] == 401:
                    l["title"] = "Custom Name"
                    l["property"].setdefault("individuation_text", {"option": 1})["title"] = "Custom Name"
                    l["tools"]["text"] = "ALEX & SAM"
                if l["id"] == 201:
                    l["title"] = "Color"
                    l["property"]["base_option"]["text"] = "Color"
                    l["property"]["base_option"]["category"]["apidata"][0]["name"] = "Red"
                    l["property"]["base_option"]["category"]["apidata"][1]["name"] = "Blue"
            (stage / "uploads/custom/export/info.txt").write_text(json.dumps(data, indent=2), encoding="utf-8")

            # Pack as WinZip AES-256 encrypted with 123456 (exact Pixozy Tools format!)
            pack_zip(stage, enc_zip, encrypt_password="123456")

            # Verify wrong password fails cleanly and default 123456 validates
            e_wrong, _, _ = validate_zip(enc_zip, password="wrong")
            self.assertTrue(any("Invalid ZIP password" in e for e in e_wrong), e_wrong)
            e_pre, w_pre, s_pre = validate_zip(enc_zip, target_locale="de", password="123456")
            self.assertEqual(e_pre, [], e_pre)
            self.assertEqual(s_pre["encryption"], "winzip-aes")
            self.assertTrue(any("missing 7 required 'de' glyph(s)" in w for w in w_pre), w_pre)
            self.assertTrue(any("untranslated English" in w for w in w_pre), w_pre)

            # Extract translatable strings with --prefill-builtin for German
            with zipfile.ZipFile(enc_zip, "r") as zf:
                minfo = [i for i in zf.infolist() if i.filename.endswith("info.txt")][0]
                raw_doc = json.loads(zio.read_zip_entry_bytes(zf, enc_zip, minfo, password="123456").decode("utf-8-sig"))
            extracted = extract_translatable_strings_from_doc(raw_doc, "de", prefill_builtin=True)
            entries_by_src = {e["source"]: e["translation"] for e in extracted["entries"]}
            self.assertEqual(entries_by_src["Custom Name"], "Wunschname")
            self.assertEqual(entries_by_src["Color"], "Farbe")
            self.assertEqual(entries_by_src["Red"], "Rot")
            self.assertEqual(entries_by_src["Blue"], "Blau")
            # Fill custom phrases
            mapping = {k: v for k, v in entries_by_src.items() if v}
            mapping["ALEX & SAM"] = "LUKAS & MÜLLER"
            mapping[data["name"]] = "Personalisiertes Acryl-Nachtlicht"

            # Apply translations + swap missing-glyph font + preserve 123456 WinZip AES-256 encryption!
            stats, final_zip = localize_pixozy_zip(
                enc_zip,
                out_de_zip,
                mapping,
                replace_fonts={"uploads/pixozy/fonts/serif.otf": de_font_file},
                password="123456",
                encrypt_password="auto",
            )
            self.assertEqual(final_zip, out_de_zip)
            self.assertEqual(stats["output_encryption"], "winzip-aes-256")
            self.assertEqual(stats["fonts_replaced"], 1)
            self.assertGreaterEqual(stats["fields_updated"], 6)

            # Validate localized 123456 ZIP with --target-locale de -> 0 errors, 0 warnings, READY!
            e_post, w_post, s_post = validate_zip(out_de_zip, target_locale="de", password="123456")
            self.assertEqual(e_post, [], e_post)
            self.assertEqual(w_post, [], w_post)
            self.assertEqual(s_post["encryption"], "winzip-aes")
            self.assertEqual(s_post["compatibility"]["status"], "READY")

            # Confirm AI prompt & IDs were NOT corrupted!
            with zipfile.ZipFile(out_de_zip, "r") as zf_out:
                minfo_out = [i for i in zf_out.infolist() if i.filename.endswith("info.txt")][0]
                loc_doc = json.loads(zio.read_zip_entry_bytes(zf_out, out_de_zip, minfo_out, password="123456").decode("utf-8"))
            self.assertEqual(loc_doc["name"], "Personalisiertes Acryl-Nachtlicht")
            l401 = next(l for l in loc_doc["templates"][0]["layers"] if l["id"] == 401)
            l201 = next(l for l in loc_doc["templates"][0]["layers"] if l["id"] == 201)
            self.assertEqual(l401["title"], "Wunschname")
            self.assertEqual(l401["property"]["individuation_text"]["title"], "Wunschname")
            self.assertEqual(l401["tools"]["text"], "LUKAS & MÜLLER")
            self.assertEqual(l201["property"]["base_option"]["category"]["apidata"][0]["name"], "Rot")
            self.assertEqual(l201["property"]["base_option"]["category"]["apidata"][0]["id"], 20001)

    def test_v240_deep_review_sandbox_fallback_slug_filter_and_workspace_feedback_dir(self):
        """Deep review regressions: openssl PermissionError falls back cleanly to pure-Python AES, machine slugs skipped on extract, feedback defaults inside workspace."""
        from unittest.mock import patch
        import pixozy_zip_io as zio
        from collect_pixozy_feedback import DEFAULT_FEEDBACK_DIR
        from localize_pixozy_zip import extract_translatable_strings_from_doc

        # 1. Feedback default dir must be relative workspace-local (never writing outside workspace into ~/)
        self.assertFalse(DEFAULT_FEEDBACK_DIR.is_absolute())

        # 2. Sandbox PermissionError on openssl falls back cleanly to pure-Python AES (matches reference NIST vector!)
        nist_key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        nist_pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        nist_ct = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")
        orig_bin = zio._OPENSSL_BIN
        try:
            zio._OPENSSL_BIN = "/usr/bin/openssl"
            with patch("subprocess.run", side_effect=PermissionError("sandbox blocked")):
                ct = zio._aes_ecb_encrypt_blocks(nist_key, nist_pt)
            self.assertEqual(ct, nist_ct)
            self.assertIsNone(zio._OPENSSL_BIN)
        finally:
            zio._OPENSSL_BIN = orig_bin

        # 3. Machine slugs (ver-1-skin-1, Layer_3-002, From_selection-001) & pure numbers are skipped during extract
        doc = {
            "name": "Custom Visor Clip",
            "width": 1000,
            "high": 1000,
            "templates": [{
                "id": 1, "tid": 1, "name": "Default",
                "layers": [{
                    "id": 1001, "index_layer": 1, "visible": True, "title": "Choose Man's Pose", "type": "option",
                    "tools": {"type": "option"},
                    "property": {
                        "base_option": {
                            "text": "Choose Man's Pose",
                            "category": {
                                "valueDefault": 1,
                                "apidata": [
                                    {"id": 1, "name": "Man's Skin Tone"},
                                    {"id": 2, "name": "ver-1-skin-1"},
                                    {"id": 3, "name": "From_selection-001"},
                                    {"id": 4, "name": "Layer_3-002"},
                                    {"id": 5, "name": "2026"},
                                ],
                            },
                        },
                    },
                }],
            }],
        }
        ext = extract_translatable_strings_from_doc(doc, "de", prefill_builtin=True)
        sources = {e["source"] for e in ext["entries"]}
        self.assertIn("Choose Man's Pose", sources)
        self.assertIn("Man's Skin Tone", sources)
        self.assertNotIn("ver-1-skin-1", sources)
        self.assertNotIn("From_selection-001", sources)
        self.assertNotIn("Layer_3-002", sources)
        self.assertNotIn("2026", sources)
        self.assertIn("ver-1-skin-1", ext["skipped_machine_slugs"])
        self.assertIn("Layer_3-002", ext["skipped_machine_slugs"])


    def test_localize_static_defaults_and_hidden_schema(self):
        from localize_pixozy_zip import apply_translations_to_doc, extract_translatable_strings_from_doc
        for kind in ("text", "paragraph"):
            key = "individuation_" + kind
            layer = {"type": kind, "id": 1, "title": "Internal", "tools": {"text": "Hello"},
                     "property": {key: {"option": "0", "defaultValue": "Original"}}}
            doc = {"templates": [{"layers": [layer]}]}
            self.assertEqual(extract_translatable_strings_from_doc(doc, "de")["entries"], [])
            self.assertEqual(apply_translations_to_doc(doc, {"Hello": "Hallo"})[0], doc)
            layer["title"] = "Static Headline"
            entries = extract_translatable_strings_from_doc(doc, "de")["entries"]
            self.assertEqual({e["source"] for e in entries}, {"Original", "Hello"})
            result, _ = apply_translations_to_doc(doc, {"Original": "Beispiel", "Hello": "Hallo"})
            self.assertEqual(result["templates"][0]["layers"][0]["property"][key]["defaultValue"], "Beispiel")
        hidden = {"version": 1, "layers": [{"id": 1, "type": "text", "visible": False,
                  "label": "Name", "config": {"text": {"defaultValue": "Hello"}}}]}
        self.assertEqual(extract_translatable_strings_from_doc(hidden, "de")["entries"], [])
        self.assertEqual(apply_translations_to_doc(hidden, {"Hello": "Hallo"})[0], hidden)

    def test_localize_property_choices_and_protected_ids(self):
        from localize_pixozy_zip import apply_translations_to_doc, extract_translatable_strings_from_doc
        options = [{"name": name} for name in ("Gift-Box-1", "opt-1", "123")]
        layer = {"type": "option", "id": 1, "property": {"pixozy": {"config": {"option": {"options": options}}}}}
        doc = {"templates": [{"layers": [layer]}]}
        entries = extract_translatable_strings_from_doc(doc, "de")["entries"]
        self.assertEqual([e["source"] for e in entries], ["Gift-Box-1"])
        result, _ = apply_translations_to_doc(doc, {"Gift-Box-1": "Geschenk", "opt-1": "A", "123": "B"})
        config = result["templates"][0]["layers"][0]["property"]["pixozy"]["config"]
        self.assertEqual([o["name"] for o in config["option"]["options"]], ["Geschenk", "opt-1", "123"])

    def test_localize_rejects_added_tokens(self):
        from localize_pixozy_zip import apply_translations_to_doc
        with self.assertRaisesRegex(ValueError, "Placeholder mismatch"):
            apply_translations_to_doc({"templates": []}, {"Hello": "Hallo {name}"})

    def test_v240_static_canvas_text_schema_default_sync_and_human_hyphen_options(self):
        """Second deep review regressions: static canvas text (option=0) translated, artwork.json schema text defaultValue synced, human hyphenated options (Pack-2/Gift-Box-1/Style-1) preserved."""
        from localize_pixozy_zip import (
            _is_machine_slug_or_non_text,
            apply_translations_to_doc,
            extract_translatable_strings_from_doc,
        )

        # 1. Human hyphenated options must NOT be skipped; machine slugs still skipped
        for human in ("Pack-2", "Gift-Box-1", "Style-1", "2-Side", "T-Shirt"):
            self.assertFalse(_is_machine_slug_or_non_text(human, "option_choice"), human)
        for slug in ("ver-1-skin-1", "Layer_3-002", "From_selection-001", "Skin-tone-6", "opt-1"):
            self.assertTrue(_is_machine_slug_or_non_text(slug, "option_choice"), slug)

        # 2. Static canvas text (option=0) extracted & translated; schema/property.pixozy text defaultValue synced
        doc = {
            "type": "pixozy_artwork_template_export",
            "version": 1,
            "artwork": {
                "id": "art-1", "name": "Mom Plaque", "width": 1000, "high": 1000,
                "templates": [{
                    "id": 1, "tid": 1, "name": "Default",
                    "layers": [
                        {
                            "id": 10, "index_layer": 2, "visible": True, "title": "Static Headline", "type": "text",
                            "tools": {"type": "text", "left": 200, "top": 100, "width": 600, "height": 80, "text": "BEST MOM EVER"},
                            "property": {
                                "base_text": {"renderToCanvas": True, "previewShow": True},
                                "individuation_text": {"option": 0},
                                "pixozy": {"label": "Static Headline", "config": {"text": {"defaultValue": "BEST MOM EVER"}}},
                            },
                        },
                        {
                            "id": 11, "index_layer": 1, "visible": True, "title": "Custom Name", "type": "text",
                            "tools": {"type": "text", "left": 200, "top": 500, "width": 600, "height": 80, "text": "EMMA"},
                            "property": {
                                "base_text": {"renderToCanvas": True, "previewShow": True},
                                "individuation_text": {"title": "Custom Name", "option": 1, "defaultValue": "EMMA"},
                                "pixozy": {"label": "Custom Name", "config": {"text": {"defaultValue": "EMMA"}}},
                            },
                        },
                    ],
                }],
            },
            "pixozy": {
                "id": "art-1", "name": "Mom Plaque",
                "schema": {
                    "version": 1, "name": "Mom Plaque",
                    "mockup": {"url": "https://assets.getpixozy.com/m.png", "width": 1000, "height": 1000},
                    "layers": [
                        {"id": "10", "type": "text", "label": "Static Headline", "hiddenControls": ["text"], "config": {"text": {"defaultValue": "BEST MOM EVER"}}},
                        {"id": "11", "type": "text", "label": "Custom Name", "config": {"text": {"defaultValue": "EMMA"}}},
                    ],
                },
            },
        }
        ext = extract_translatable_strings_from_doc(doc, "de", prefill_builtin=True)
        by_src = {e["source"]: e for e in ext["entries"]}
        self.assertIn("BEST MOM EVER", by_src)
        self.assertEqual(by_src["BEST MOM EVER"]["kind"], "canvas_static_text")
        self.assertNotIn("Static Headline", by_src)  # internal title of static text layer stays untouched!

        applied, _ = apply_translations_to_doc(
            doc,
            {"Custom Name": "Wunschname", "EMMA": "HANNAH", "BEST MOM EVER": "BESTE MAMA DER WELT"},
        )
        l10 = applied["artwork"]["templates"][0]["layers"][0]
        l11 = applied["artwork"]["templates"][0]["layers"][1]
        s10 = applied["pixozy"]["schema"]["layers"][0]
        s11 = applied["pixozy"]["schema"]["layers"][1]
        self.assertEqual(l10["title"], "Static Headline")
        self.assertEqual(l10["tools"]["text"], "BESTE MAMA DER WELT")
        self.assertEqual(l10["property"]["pixozy"]["config"]["text"]["defaultValue"], "BESTE MAMA DER WELT")
        self.assertEqual(s10["config"]["text"]["defaultValue"], "BESTE MAMA DER WELT")
        self.assertEqual(l11["tools"]["text"], "HANNAH")
        self.assertEqual(l11["property"]["individuation_text"]["defaultValue"], "HANNAH")
        self.assertEqual(l11["property"]["pixozy"]["config"]["text"]["defaultValue"], "HANNAH")
        self.assertEqual(s11["config"]["text"]["defaultValue"], "HANNAH")

    def test_v250_chrome_tab_lifecycle_protocol_and_link_integrity(self):
        """Regression for v2.5.0: single-window 2+2 Chrome tab protocol, PASS closes preview+ref, version sync & markdown link integrity."""
        import re

        repo_root = Path(__file__).resolve().parents[1]
        builder_dir = repo_root / "skills/pixozy-pod-model-builder"
        launch_dir = repo_root / "skills/pixozy-storefront-launch-qa"

        # 1. Version parity across VERSION files, SKILL.md frontmatter/headings, README & CHANGELOG
        expected = "2.7.4"
        self.assertEqual((builder_dir / "VERSION").read_text(encoding="utf-8").strip(), expected)
        self.assertEqual((launch_dir / "VERSION").read_text(encoding="utf-8").strip(), expected)
        builder_skill = (builder_dir / "SKILL.md").read_text(encoding="utf-8")
        launch_skill = (launch_dir / "SKILL.md").read_text(encoding="utf-8")
        readme = (repo_root / "README.md").read_text(encoding="utf-8")
        changelog = (repo_root / "CHANGELOG.md").read_text(encoding="utf-8")

        for label, text in (("builder SKILL.md", builder_skill), ("launch SKILL.md", launch_skill)):
            self.assertIn(f'version: "{expected}"', text, label)
            self.assertIn(f"`v{expected}`", text, label)
        self.assertIn(f"`v{expected}`", readme)
        self.assertIn(f"## [{expected}]", changelog)

        # 2. Chrome Tab Lifecycle reference & core SKILL.md invariants
        ref02 = (launch_dir / "references/02-pixozy-tools-campaign-and-visual-qa.md").read_text(encoding="utf-8")
        ref05_path = launch_dir / "references/05-chrome-tab-lifecycle-and-memory.md"
        self.assertTrue(ref05_path.is_file(), "Missing 05-chrome-tab-lifecycle-and-memory.md")
        ref05 = ref05_path.read_text(encoding="utf-8")

        # Ensure old tab-spawning wording is removed
        self.assertNotIn("open **both**", launch_skill.lower())
        self.assertNotIn("open **both**", ref02.lower())

        # Required V2 protocol clauses in both SKILL.md and 05-chrome-tab-lifecycle-and-memory.md
        for needle in (
            "STORE_ADMIN_TAB",
            "PIXOZY_ADMIN_TAB",
            "REF_TAB",
            "PREVIEW_TAB",
            "baseline_tabs",
            "adminUiPath",
            "platform",
            "total_tabs >= 2",
            ".crdownload",
            "./.pixozy-launch.db",
            "osascript",
            "预览检查无问题",
            "Chrome 标签清理：",
        ):
            self.assertIn(needle, launch_skill, f"Missing '{needle}' in launch SKILL.md")
            self.assertIn(needle, ref05, f"Missing '{needle}' in 05-chrome-tab-lifecycle-and-memory.md")

        # Confirm PASS closes BOTH REF_TAB and PREVIEW_TAB (0 temp product tabs left)
        self.assertIn("close_page` BOTH `REF_TAB` AND `PREVIEW_TAB`", launch_skill)
        self.assertIn("close BOTH `REF_TAB` AND `PREVIEW_TAB`", ref02)
        self.assertIn("Auto-close immediately when Phase 5 QA passes", ref05)

        # 3. Every local markdown link in both SKILL.md files resolves to an existing path
        link_re = re.compile(r"\]\((\.\.?/[^)#\s]+)\)")
        for skill_file in (builder_dir / "SKILL.md", launch_dir / "SKILL.md"):
            content = skill_file.read_text(encoding="utf-8")
            for rel in link_re.findall(content):
                resolved = (skill_file.parent / rel).resolve()
                self.assertTrue(resolved.exists(), f"Broken link '{rel}' in {skill_file}")

    def test_v260_csv_multiline_word_boundaries_and_interleaved_handles(self):
        """Regression for v2.6.0 P1: preserve multiline Body (HTML) newlines & flag non-contiguous batch Handles."""
        launch_scripts = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts"
        sys.path.insert(0, str(launch_scripts))
        from validate_store_csv import validate_store_csv

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Multiline Body (HTML) must NOT glue lines together across \n
            ml_csv = t / "multiline.csv"
            ml_csv.write_text(
                'Handle,Title,Body (HTML),Vendor,Published,Option1 Name,Option1 Value,Variant Price,Image Src,Image Position\n'
                'p1,"Geschenk","<p>Free\nshipping</p>\n<p>Gossby\nBrand</p>\n<p>20 cm</p>",MyBrand,FALSE,Größe,Klein,29.99,https://cdn.mybrand.com/h.jpg,1\n',
                encoding="utf-8",
            )
            errs, warns, _ = validate_store_csv(ml_csv, target_locale="de", competitor_brands=["Gossby"])
            self.assertTrue(any("competitor brand 'Gossby'" in e for e in errs), errs)
            self.assertTrue(any("untranslated English" in w for w in warns), warns)

            # 2. Interleaved (non-contiguous) Handle rows must be rejected
            interleaved = t / "interleaved.csv"
            interleaved.write_text(
                'Handle,Title,Body (HTML),Vendor,Published,Option1 Name,Option1 Value,Variant Price,Image Src,Image Position\n'
                'prod-1,"Prod 1","<p>Desc 1</p>",MyBrand,FALSE,Size,Small,29.99,https://cdn.mybrand.com/1a.jpg,1\n'
                'prod-2,"Prod 2","<p>Desc 2</p>",MyBrand,FALSE,Size,Small,19.99,https://cdn.mybrand.com/2a.jpg,1\n'
                'prod-1,,,,,Size,Large,39.99,https://cdn.mybrand.com/1b.jpg,2\n',
                encoding="utf-8",
            )
            e_int, _, _ = validate_store_csv(interleaved)
            self.assertTrue(any("non-contiguous Handle 'prod-1'" in e for e in e_int), e_int)

            # 3. Clean 10-product merged DE batch CSV passes cleanly
            rows = ['Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Option1 Name,Option1 Value,Variant SKU,Variant Price,Variant Compare At Price,Image Src,Image Position,Image Alt Text,Variant Image']
            for i in range(1, 11):
                rows.append(f'prod-{i},"Personalisiertes Geschenk {i}","<p>Maße: 20 x 30 cm</p>",MyBrand,Geschenke,"geschenk,custom",FALSE,Größe,Klein,SKU-{i}-S,29.99,39.99,https://cdn.mybrand.com/p{i}-hero.jpg,1,"Fertiges Geschenk {i}",https://cdn.mybrand.com/p{i}-hero.jpg')
                rows.append(f'prod-{i},,,,,,,Größe,Groß,SKU-{i}-L,39.99,49.99,https://cdn.mybrand.com/p{i}-detail.jpg,2,"Detailansicht {i}",https://cdn.mybrand.com/p{i}-detail.jpg')
            batch10 = t / "batch10.csv"
            batch10.write_text("\n".join(rows) + "\n", encoding="utf-8")
            e10, w10, s10 = validate_store_csv(batch10, target_locale="de", competitor_domains=["duckbe.com"], competitor_brands=["Duckbe"])
            self.assertEqual(e10, [], e10)
            self.assertEqual(w10, [], w10)
            self.assertEqual(len(s10["products"]), 10)

    def test_v260_workspace_local_default_outputs_and_graceful_zip_errors(self):
        """Regression for v2.6.0 P1: default --out stays inside cwd (never ~/Downloads) and bad ZIPs exit cleanly with rc=2."""
        import subprocess
        from pixozy_zip_io import write_pixozy_zip

        diag_script = str(SKILL_ROOT / "scripts/diagnose_and_fix_pixozy_zip.py")
        loc_script = str(SKILL_ROOT / "scripts/localize_pixozy_zip.py")

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dl_dir = t / "fake_downloads"
            work_dir = t / "fake_workspace"
            dl_dir.mkdir()
            work_dir.mkdir()

            sample_zip = dl_dir / "sample.zip"
            write_pixozy_zip(
                [("uploads/custom/export/info.txt", json.dumps({"name": "Mug", "width": 800, "high": 800, "templates": [{"id": 1, "layers": []}]}).encode())],
                sample_zip,
                encrypt_password="123456",
            )
            corrupt_zip = dl_dir / "corrupt.zip"
            corrupt_zip.write_bytes(b"not a zip file")

            # 1. Default --out lands in work_dir (cwd), leaving dl_dir completely untouched!
            p_ext = subprocess.run([sys.executable, loc_script, "extract", str(sample_zip), "--target-locale", "de"], cwd=work_dir, capture_output=True, text=True)
            self.assertEqual(p_ext.returncode, 0, p_ext.stderr)
            self.assertTrue((work_dir / "sample-de-strings.json").is_file())
            self.assertFalse((dl_dir / "sample-de-strings.json").exists())

            p_fix = subprocess.run([sys.executable, diag_script, str(sample_zip), "--fix"], cwd=work_dir, capture_output=True, text=True)
            self.assertIn(p_fix.returncode, (0, 1), p_fix.stderr)
            self.assertTrue((work_dir / "sample-fixed.zip").is_file())
            self.assertFalse((dl_dir / "sample-fixed.zip").exists())

            # 2. Missing, corrupt, wrong-password, and self-overwrite return rc=2 with zero raw tracebacks
            for cmd in (
                [sys.executable, diag_script, str(dl_dir / "missing.zip"), "--fix"],
                [sys.executable, diag_script, str(corrupt_zip), "--fix"],
                [sys.executable, diag_script, str(sample_zip), "--fix", "--password", "wrong"],
                [sys.executable, diag_script, str(sample_zip), "--fix", "--out", str(sample_zip)],
                [sys.executable, loc_script, "extract", str(corrupt_zip), "--target-locale", "de"],
            ):
                proc = subprocess.run(cmd, cwd=work_dir, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 2, f"{cmd}: rc={proc.returncode}, stderr={proc.stderr}")
                self.assertNotIn("Traceback", proc.stderr, proc.stderr)

            # 3. --json error payload remains valid JSON when --fix fails
            p_json = subprocess.run([sys.executable, diag_script, str(corrupt_zip), "--fix", "--json"], cwd=work_dir, capture_output=True, text=True)
            self.assertEqual(p_json.returncode, 2)
            parsed = json.loads(p_json.stdout)
            self.assertIn("fix_error", parsed)

    def test_v260_deep_nested_clipart_tree_cycle_safe_and_pixozy_name(self):
        """Regression for v2.6.0 P2: 3+ level nested clipartGroup trees (with cycle guard) and pixozy.name localize cleanly."""
        from localize_pixozy_zip import apply_translations_to_doc, extract_translatable_strings_from_doc

        doc = {
            "type": "pixozy_artwork_template_export",
            "version": 1,
            "artwork": {
                "id": "a1", "name": "Art Name", "width": 1000, "high": 1000,
                "clipart_categories": [
                    {"id": 100, "pid": 0, "name": "Root Characters", "list": []},
                    {"id": 101, "pid": 100, "name": "Women", "list": [{"id": 1, "name": "Woman 1"}]},
                    {"id": 102, "pid": 101, "name": "Summer Dresses", "list": [{"id": 2, "name": "Red Dress"}]},
                    {"id": 103, "pid": 102, "name": "Floral Print", "list": [{"id": 3, "name": "Rose Dress"}]},
                    # Deliberate parent cycle to verify termination without infinite loop
                    {"id": 104, "pid": 105, "name": "Cycle A", "list": []},
                    {"id": 105, "pid": 104, "name": "Cycle B", "list": []},
                ],
                "templates": [{
                    "id": 1, "tid": 1, "name": "Default",
                    "layers": [{
                        "id": 10, "index_layer": 1, "visible": True, "title": "Choose Character", "type": "image",
                        "tools": {"type": "image", "left": 0, "top": 0, "width": 1000, "height": 1000},
                        "property": {
                            "individuation_image": {"option": 2, "title": "Choose Character"},
                            "clipartGroup": {"title": "Choose Character", "group": {"valueCategoryId": 100}},
                        },
                    }],
                }],
            },
            "pixozy": {"id": "a1", "name": "Pixozy Wrapper Name", "schema": {"version": 1, "name": "Schema Name", "layers": []}},
        }
        ext = extract_translatable_strings_from_doc(doc, "de")
        srcs = {e["source"] for e in ext["entries"]}
        for expected_str in ("Summer Dresses", "Red Dress", "Floral Print", "Rose Dress", "Pixozy Wrapper Name"):
            self.assertIn(expected_str, srcs, f"Missing {expected_str!r} in extracted entries")
        self.assertNotIn("Cycle A", srcs)

        applied, stats = apply_translations_to_doc(
            doc,
            {
                "Summer Dresses": "Sommerkleider",
                "Red Dress": "Rotes Kleid",
                "Floral Print": "Blumenmuster",
                "Rose Dress": "Rosenkleid",
                "Pixozy Wrapper Name": "Pixozy Modellname",
            },
        )
        cats_by_id = {c["id"]: c for c in applied["artwork"]["clipart_categories"]}
        self.assertEqual(cats_by_id[102]["name"], "Sommerkleider")
        self.assertEqual(cats_by_id[102]["list"][0]["name"], "Rotes Kleid")
        self.assertEqual(cats_by_id[103]["name"], "Blumenmuster")
        self.assertEqual(cats_by_id[103]["list"][0]["name"], "Rosenkleid")
        self.assertEqual(applied["pixozy"]["name"], "Pixozy Modellname")
        self.assertGreaterEqual(stats["fields_updated"], 5)

    def test_v260_autonomous_batch_protocol_and_phase4_order(self):
        """Regression for v2.6.0: autonomous completion & 10-product batch protocol + Phase 4 fix-before-localize ordering."""
        repo_root = Path(__file__).resolve().parents[1]
        launch_dir = repo_root / "skills/pixozy-storefront-launch-qa"
        launch_skill = (launch_dir / "SKILL.md").read_text(encoding="utf-8")
        ref06_path = launch_dir / "references/06-autonomous-completion-and-checkpoint.md"
        self.assertTrue(ref06_path.is_file(), "Missing 06-autonomous-completion-and-checkpoint.md")
        ref06 = ref06_path.read_text(encoding="utf-8")

        for needle in (
            "COMPLETED",
            "BLOCKED_WITH_CHECKPOINT",
            "./.pixozy-launch.db",
            "scripts/launch_batch.py",
            "./batch-products-import.csv",
            "evaluate_script",
            "codex exec",
        ):
            self.assertIn(needle, ref06, f"Missing '{needle}' in 06-autonomous-completion-and-checkpoint.md")

        # Verify Phase 4 runs diagnose_and_fix_pixozy_zip.py BEFORE localize_pixozy_zip.py
        phase4 = launch_skill[launch_skill.index("### Phase 4:"):launch_skill.index("### Phase 5:")]
        self.assertLess(
            phase4.index("diagnose_and_fix_pixozy_zip.py"),
            phase4.index("localize_pixozy_zip.py"),
            "Phase 4 must run diagnose_and_fix_pixozy_zip.py before localize_pixozy_zip.py",
        )

    def test_v261_real_engine_text_inputtype_limits_stroke_effectlist_and_autofix(self):
        """Regression for v2.6.1 P0/P1/P2: missing inputType blocks Admin input box, maxLen/minLength/defaultText/strokeEnable/imageEffectList caught & auto-fixed."""
        from diagnose_and_fix_pixozy_zip import fix_pixozy_zip

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            broken_doc = {
                "name": "Text & AI Contract Test",
                "width": 1600,
                "high": 1600,
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Default",
                        "layers": [
                            {
                                "id": 401,
                                "layer_id": 401,
                                "index_layer": 2,
                                "index_preview": 1,
                                "visible": 1,
                                "title": "Enter Name",
                                "type": "text",
                                "tools": {
                                    "type": "text",
                                    "left": 800,
                                    "top": 1200,
                                    "width": 600,
                                    "height": 100,
                                    "text": "Noah & Ashley",
                                    "fill": "#f6dfba",
                                    "stroke": "#261106",
                                    "strokeWidth": 2,
                                },
                                "property": {
                                    "base_text": {
                                        "defaultText": "Noah & Ashley",
                                        "maxLen": 35,
                                        "renderToCanvas": True,
                                        "previewShow": True,
                                    },
                                    "individuation_text": {
                                        "option": 1,
                                        "title": "Enter Name",
                                        "minLength": 2,
                                        "maxLength": 35,
                                    },
                                },
                            },
                            {
                                "id": 301,
                                "layer_id": 301,
                                "index_layer": 1,
                                "index_preview": 2,
                                "visible": 1,
                                "title": "Upload Photo",
                                "type": "image",
                                "tools": {"type": "image", "left": 200, "top": 200, "width": 800, "height": 800},
                                "property": {
                                    "individuation_image": {"option": 3, "renderToCanvas": True, "previewShow": True},
                                    "imageUpload": {
                                        "type": 3,
                                        "title": "Upload Photo",
                                        "aiProcessing": {
                                            "enabled": True,
                                            "prompt": "Stylize {当前上传图片} on pure white background",
                                        },
                                        "imageEffectSet": {
                                            "imageEffects": ["background.remove_background"],
                                        },
                                    },
                                },
                            },
                        ],
                    }
                ],
            }
            bad_zip = t / "broken.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(broken_doc))

            errs, warns, _ = validate_zip(bad_zip)
            self.assertTrue(any("individuation_text.inputType" in e for e in errs), errs)
            self.assertTrue(any("inputLimit" in w for w in warns), warns)
            self.assertTrue(any("inputMinLength" in w for w in warns), warns)
            self.assertTrue(any("base_text.text" in w for w in warns), warns)
            self.assertTrue(any("strokeEnable=true" in w for w in warns), warns)
            self.assertTrue(any("imageEffectList" in w for w in warns), warns)

            # Non-integer inputType="1" must also be rejected (JS switch uses strict ===)
            broken_doc["templates"][0]["layers"][0]["property"]["individuation_text"]["inputType"] = "1"
            str_zip = t / "str_input_type.zip"
            with zipfile.ZipFile(str_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(broken_doc))
            str_errs, _, _ = validate_zip(str_zip)
            self.assertTrue(any("individuation_text.inputType" in e for e in str_errs), str_errs)

            # Auto-fix repairs text contract fields cleanly
            fixed_zip = t / "fixed.zip"
            fixes, _ = fix_pixozy_zip(bad_zip, fixed_zip)
            self.assertTrue(any("inputType -> 1" in f and "strokeEnable -> true" in f for f in fixes), fixes)
            fe, fw, _ = validate_zip(fixed_zip)
            self.assertEqual(fe, [], fe)
            self.assertFalse(any("inputLimit" in w or "inputMinLength" in w or "strokeEnable" in w or "base_text.text" in w for w in fw), fw)
            # Only imageEffectList warning remains (metadata needs explicit merchant/agent effect entry)
            self.assertTrue(any("imageEffectList" in w for w in fw), fw)

            with zipfile.ZipFile(fixed_zip, "r") as zf:
                fixed_doc = json.loads(zf.read("uploads/custom/export/info.txt").decode("utf-8"))
            l401 = fixed_doc["templates"][0]["layers"][0]
            self.assertEqual(l401["property"]["individuation_text"]["inputType"], 1)
            self.assertEqual(l401["property"]["individuation_text"]["inputLimit"], 35)
            self.assertEqual(l401["property"]["individuation_text"]["inputMinLength"], 2)
            self.assertEqual(l401["property"]["base_text"]["text"], "Noah & Ashley")
            self.assertTrue(l401["tools"]["strokeEnable"])

    def test_v261_localize_base_text_imageupload_calendar_and_2d_resource(self):
        """Regression for v2.6.1 P1: localize_pixozy_zip covers base_text.text, imageUpload.title/uploadRemark, toggleTitle, calendar.title, and 2D resource: [[...]]."""
        from localize_pixozy_zip import apply_translations_to_doc, extract_translatable_strings_from_doc

        doc = {
            "name": "Carved Wood Plaque",
            "width": 1600,
            "high": 1600,
            "resource": [
                [
                    {
                        "type": "clipart",
                        "category": {"id": 100, "pid": 0, "name": "Pet Base Pose"},
                        "list": [],
                    },
                    {
                        "type": "clipart",
                        "category": {"id": 101, "pid": 100, "name": "Cat Pose"},
                        "list": [{"id": 1011, "name": "Orange Tabby"}],
                    },
                ]
            ],
            "templates": [
                {
                    "id": 1,
                    "tid": 1,
                    "name": "Default",
                    "layers": [
                        {
                            "id": 401,
                            "layer_id": 401,
                            "index_layer": 4,
                            "visible": 1,
                            "title": "Enter Name",
                            "type": "text",
                            "tools": {"type": "text", "left": 800, "top": 1300, "width": 600, "height": 100, "text": "Noah & Ashley"},
                            "property": {
                                "base_text": {"text": "Noah & Ashley", "option": 1, "renderToCanvas": True, "previewShow": True},
                                "individuation_text": {
                                    "option": 1,
                                    "inputType": 1,
                                    "title": "Enter Name",
                                    "placeholder": "e.g. Noah & Ashley",
                                    "remark": "Max 35 characters",
                                },
                            },
                        },
                        {
                            "id": 301,
                            "layer_id": 301,
                            "index_layer": 3,
                            "visible": 1,
                            "title": "Upload Photo",
                            "type": "image",
                            "tools": {"type": "image", "left": 200, "top": 200, "width": 800, "height": 800},
                            "property": {
                                "individuation_image": {"option": 3, "title": "Upload Photo", "layerToggle": True, "toggleTitle": "Include Portrait"},
                                "imageUpload": {
                                    "type": 3,
                                    "title": "Upload Your Photo",
                                    "uploadRemark": "Use a bright front-facing photo.",
                                    "aiProcessing": {
                                        "enabled": True,
                                        "prompt": "Transform {当前上传图片} into carved wood",
                                    },
                                },
                            },
                        },
                        {
                            "id": 302,
                            "layer_id": 302,
                            "index_layer": 2,
                            "visible": 1,
                            "title": "Choose Pet Pose",
                            "type": "image",
                            "tools": {"type": "image", "left": 200, "top": 200, "width": 800, "height": 800},
                            "property": {
                                "individuation_image": {"option": 2},
                                "clipartGroup": {"title": "Choose Pet Pose", "group": {"valueCategoryId": 100, "valueDefaultGroup": 101, "valueDefault": 1011}},
                            },
                        },
                        {
                            "id": 501,
                            "layer_id": 501,
                            "index_layer": 1,
                            "visible": 1,
                            "title": "Anniversary Date",
                            "type": "calendar",
                            "tools": {"type": "calendar", "left": 100, "top": 100, "width": 200, "height": 200},
                            "property": {"calendar": {"title": "Select Anniversary Date", "selectedDate": "2026-02-14"}},
                        },
                    ],
                }
            ],
        }

        extracted = extract_translatable_strings_from_doc(doc, "de")
        by_src = {e["source"]: e for e in extracted["entries"]}
        for expected_src in (
            "Noah & Ashley",
            "Max 35 characters",
            "Upload Your Photo",
            "Use a bright front-facing photo.",
            "Include Portrait",
            "Select Anniversary Date",
            "Pet Base Pose",
            "Cat Pose",
            "Orange Tabby",
        ):
            self.assertIn(expected_src, by_src, f"Missing extracted string: {expected_src}")
        self.assertIn("T0:Layer[401].base_text.text", by_src["Noah & Ashley"]["locations"])
        self.assertIn("T0:Layer[301].imageUpload.title", by_src["Upload Your Photo"]["locations"])
        # AI prompt with {当前上传图片} must NEVER be extracted
        self.assertNotIn("Transform {当前上传图片} into carved wood", by_src)

        mapping = {
            "Carved Wood Plaque": "Geschnitzte Holzplakette",
            "Enter Name": "Namen eingeben",
            "e.g. Noah & Ashley": "z. B. Lukas & Lena",
            "Noah & Ashley": "Lukas & Lena",
            "Max 35 characters": "Maximal 35 Zeichen",
            "Upload Photo": "Foto hochladen",
            "Include Portrait": "Porträt hinzufügen",
            "Upload Your Photo": "Paarfoto hochladen",
            "Use a bright front-facing photo.": "Bitte ein helles Frontalfoto verwenden.",
            "Choose Pet Pose": "Haustier-Pose wählen",
            "Pet Base Pose": "Haustier-Basispose",
            "Cat Pose": "Katzen-Pose",
            "Orange Tabby": "Oranger Tiger",
            "Anniversary Date": "Jahrestag",
            "Select Anniversary Date": "Jahrestag auswählen",
        }
        localized, _ = apply_translations_to_doc(doc, mapping)
        layers = {l["id"]: l for l in localized["templates"][0]["layers"]}
        self.assertEqual(layers[401]["property"]["base_text"]["text"], "Lukas & Lena")
        self.assertEqual(layers[401]["tools"]["text"], "Lukas & Lena")
        self.assertEqual(layers[401]["property"]["individuation_text"]["remark"], "Maximal 35 Zeichen")
        self.assertEqual(layers[301]["property"]["imageUpload"]["title"], "Paarfoto hochladen")
        self.assertEqual(layers[301]["property"]["imageUpload"]["uploadRemark"], "Bitte ein helles Frontalfoto verwenden.")
        self.assertEqual(layers[301]["property"]["individuation_image"]["toggleTitle"], "Porträt hinzufügen")
        self.assertEqual(
            layers[301]["property"]["imageUpload"]["aiProcessing"]["prompt"],
            "Transform {当前上传图片} into carved wood",
        )
        self.assertEqual(layers[501]["property"]["calendar"]["title"], "Jahrestag auswählen")
        self.assertEqual(localized["resource"][0][0]["category"]["name"], "Haustier-Basispose")
        self.assertEqual(localized["resource"][0][1]["category"]["name"], "Katzen-Pose")
        self.assertEqual(localized["resource"][0][1]["list"][0]["name"], "Oranger Tiger")

        # Validate that untranslated imageUpload.title is caught by --target-locale de
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            untrans_zip = t / "untrans.zip"
            with zipfile.ZipFile(untrans_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(doc))
            _, wu, _ = validate_zip(untrans_zip, target_locale="de")
            self.assertTrue(any("imageUpload.title='Upload Your Photo'" in w for w in wu), wu)
            clean_zip = t / "clean.zip"
            with zipfile.ZipFile(clean_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(localized))
            ec, wc, _ = validate_zip(clean_zip, target_locale="de")
            self.assertEqual(ec, [], ec)
            self.assertFalse(any("untranslated English" in w for w in wc), wc)

    def test_v262_ai_preview_canvas_image_validation_and_no_previewshow_fp(self):
        """Regression for v2.6.2 P1: real-engine aiPreview/canvasImage/textDepth checks and no previewShow=false FP on AI-variable text layers."""
        def _build_base_ai_canvas_doc():
            return {
                "name": "Irish Metal Sign AI",
                "width": 1600,
                "high": 1600,
                "dpi": 150,
                "preview_image": "/uploads/pixozy/metal/cover.png",
                "font": [],
                "plan_config": {
                    "imported_previews": {
                        "images": [
                            {
                                "id": 1,
                                "image_url": "/uploads/pixozy/metal/transparent-800x800.png",
                                "width": 800,
                                "height": 800,
                                "layers": [
                                    {"id": 1, "rect": {"left": 0, "top": 0, "width": 800, "height": 800, "angle": 0}}
                                ],
                            }
                        ]
                    }
                },
                "templates": [
                    {
                        "tid": 1,
                        "name": "Front",
                        "layers": [
                            {
                                "id": 601,
                                "layer_id": 601,
                                "index_layer": 5,
                                "visible": 1,
                                "title": "Generate AI Metal Sign Preview",
                                "type": "aiPreview",
                                "tools": {
                                    "type": "aiPreview",
                                    "left": 210,
                                    "top": 120,
                                    "width": 1180,
                                    "height": 1280,
                                },
                                "property": {
                                    "ai_preview": {
                                        "title": "Generate AI Metal Sign Preview",
                                        "remark": "Click to generate your welded sign.",
                                        "requiredOn": True,
                                        "baseImage": "/uploads/pixozy/metal/ref-sign.png",
                                        "prompt": "Using [底图], replace the name with \"{Enter Name}\" in welded gold metal.",
                                        "allowRegenerate": True,
                                        "allowPurchaseWithoutPreview": False,
                                        "canvasImage": {
                                            "fit": "contain",
                                            "alignment": 4,
                                            "trimTransparent": True,
                                            "previewShow": True,
                                            "renderToCanvas": True,
                                            "renderToMirrorCanvas": True,
                                            "hideLayerIds": ["201", "401"],
                                        },
                                    }
                                },
                            },
                            {
                                "id": 501,
                                "layer_id": 501,
                                "index_layer": 4,
                                "visible": 1,
                                "title": "Add-On Upgrade",
                                "type": "option",
                                "tools": {"type": "option"},
                                "property": {
                                    "base_option": {
                                        "text": "Add-On Upgrade",
                                        "priceOn": True,
                                        "price": {"value": [{"id": 1, "price": 2.99}]},
                                        "category": {"apidata": [{"id": 1, "name": "Priority Production"}]},
                                    }
                                },
                            },
                            {
                                "id": 401,
                                "layer_id": 401,
                                "index_layer": 3,
                                "visible": 1,
                                "title": "Enter Name",
                                "type": "text",
                                "tools": {
                                    "type": "text",
                                    "left": 800,
                                    "top": 1150,
                                    "width": 600,
                                    "height": 120,
                                    "text": "Graham",
                                },
                                "property": {
                                    "base_text": {
                                        "text": "Graham",
                                        "option": 1,
                                        "previewShow": False,
                                        "renderToCanvas": False,
                                        "renderToMirrorCanvas": False,
                                    },
                                    "individuation_text": {
                                        "option": 1,
                                        "inputType": 1,
                                        "inputParse": 1,
                                        "inputLimit": 15,
                                        "title": "Enter Name",
                                    },
                                },
                            },
                            {
                                "id": 201,
                                "layer_id": 201,
                                "index_layer": 2,
                                "visible": 1,
                                "title": "Sample Sign",
                                "type": "image",
                                "url": "/uploads/pixozy/metal/ref-sign.png",
                                "tools": {
                                    "type": "image",
                                    "src": "/uploads/pixozy/metal/ref-sign.png",
                                    "left": 210,
                                    "top": 120,
                                    "width": 1180,
                                    "height": 1280,
                                    "scaleX": 1,
                                    "scaleY": 1,
                                },
                                "property": {
                                    "individuation_image": {
                                        "option": 0,
                                        "previewShow": True,
                                        "renderToCanvas": True,
                                        "renderToMirrorCanvas": True,
                                    }
                                },
                            },
                            {
                                "id": 101,
                                "layer_id": 101,
                                "index_layer": 1,
                                "visible": 1,
                                "title": "Wall Backdrop",
                                "type": "image",
                                "url": "/uploads/pixozy/metal/bg-wall.png",
                                "tools": {
                                    "type": "image",
                                    "src": "/uploads/pixozy/metal/bg-wall.png",
                                    "left": 0,
                                    "top": 0,
                                    "width": 1600,
                                    "height": 1600,
                                    "scaleX": 1,
                                    "scaleY": 1,
                                },
                                "property": {
                                    "individuation_image": {
                                        "option": 0,
                                        "previewShow": True,
                                        "renderToCanvas": False,
                                        "renderToMirrorCanvas": False,
                                    }
                                },
                            },
                        ],
                    }
                ],
            }

        def _pack_doc(stage_root: Path, name: str, doc: dict) -> Path:
            stage = stage_root / name
            info_path = stage / "uploads/custom/export/info.txt"
            info_path.parent.mkdir(parents=True, exist_ok=True)
            info_path.write_text(json.dumps(doc), encoding="utf-8")
            write_transparent_png(stage / "uploads/pixozy/metal/cover.png", 800, 800)
            write_transparent_png(stage / "uploads/pixozy/metal/transparent-800x800.png", 800, 800)
            write_transparent_png(stage / "uploads/pixozy/metal/ref-sign.png", 1180, 1280)
            write_transparent_png(stage / "uploads/pixozy/metal/bg-wall.png", 1600, 1600)
            out_zip = stage_root / f"{name}.zip"
            pack_zip(stage, out_zip)
            return out_zip

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Valid aiPreview + canvasImage + AI-bound previewShow=false text passes with 0 errors, 0 warnings
            clean_doc = _build_base_ai_canvas_doc()
            errs, warns, _ = validate_zip(_pack_doc(t, "clean", clean_doc))
            self.assertEqual(errs, [], errs)
            self.assertEqual(warns, [], warns)

            # 2. Broken aiPreview + canvasImage mutations must all be rejected as [ERROR]
            bad_doc = _build_base_ai_canvas_doc()
            aip_layer = bad_doc["templates"][0]["layers"][0]
            aip_layer["tools"]["width"] = 0
            aip = aip_layer["property"]["ai_preview"]
            aip["baseImage"] = ""
            aip["prompt"] = "Render {Ghost Name} and {Hidden Field} onto sign"
            aip["outputLayerIds"] = ["401"]  # non-image target + mutual exclusion with canvasImage
            aip["canvasImage"]["fit"] = "stretch"
            aip["canvasImage"]["alignment"] = 9
            aip["canvasImage"]["previewShow"] = False
            aip["canvasImage"]["renderToCanvas"] = False
            aip["canvasImage"]["renderToMirrorCanvas"] = False
            aip["canvasImage"]["hideLayerIds"] = ["501", "999"]  # option layer + missing layer
            # Hidden layer referenced by prompt
            bad_doc["templates"][0]["layers"].append({
                "id": 402,
                "layer_id": 402,
                "index_layer": 0,
                "visible": 0,
                "title": "Hidden Field",
                "type": "text",
                "tools": {"type": "text", "left": 100, "top": 100, "width": 200, "height": 50, "text": "x"},
                "property": {"base_text": {"text": "x", "option": 1}, "individuation_text": {"option": 1, "inputType": 1, "title": "Hidden Field"}},
            })
            # Duplicate aiPreview layer
            bad_doc["templates"][0]["layers"].append({
                "id": 602,
                "layer_id": 602,
                "index_layer": 6,
                "visible": 1,
                "title": "Second AI",
                "type": "aiPreview",
                "tools": {"type": "aiPreview", "left": 0, "top": 0, "width": 800, "height": 800},
                "property": {"ai_preview": {"baseImage": "/uploads/pixozy/metal/ref-sign.png", "prompt": "Duplicate {Enter Name}"}},
            })
            b_errs, _, _ = validate_zip(_pack_doc(t, "bad", bad_doc))
            for expected_substr in (
                "ai_preview.baseImage is required",
                "token '{Ghost Name}' does not match",
                "token '{Hidden Field}' references a hidden/invisible layer",
                "outputLayerIds[0] '401' must reference an image layer",
                "cannot be combined with ai_preview.outputLayerIds",
                "requires exactly 1 aiPreview layer",
                "tools.width and tools.height in 1..32768",
                "canvasImage.fit must be 'contain' or 'cover'",
                "canvasImage.alignment must be an integer 0..8",
                "at least one of previewShow, renderToCanvas, or renderToMirrorCanvas",
                "hideLayerIds[0] '501' must reference a text, paragraph, or image layer",
                "hideLayerIds[1] '999' does not match any layer id",
            ):
                self.assertTrue(any(expected_substr in e for e in b_errs), f"Missing error {expected_substr!r} in {b_errs}")

            # 3. allowPurchaseWithoutPreview=true + canvasImage.renderToCanvas=true without printable fallback -> ERROR
            no_fb_doc = _build_base_ai_canvas_doc()
            no_fb_doc["templates"][0]["layers"][0]["property"]["ai_preview"]["allowPurchaseWithoutPreview"] = True
            no_fb_doc["templates"][0]["layers"][3]["property"]["individuation_image"]["renderToCanvas"] = False
            nf_errs, _, _ = validate_zip(_pack_doc(t, "nofb", no_fb_doc))
            self.assertTrue(any("allowPurchaseWithoutPreview=true" in e for e in nf_errs), nf_errs)

            # 4. base_text.textDepth valid vs invalid bounds & incompatibility
            td_ok_doc = _build_base_ai_canvas_doc()
            td_ok_doc["templates"][0]["layers"][2]["property"]["base_text"]["textDepth"] = {
                "material": "metal",
                "depth": 12,
                "bevel": 4,
                "angle": 125,
                "light": 315,
                "side": "#7a5210",
                "sideMode": "fixed",
                "production": False,
            }
            td_ok_errs, _, _ = validate_zip(_pack_doc(t, "td_ok", td_ok_doc))
            self.assertEqual(td_ok_errs, [], td_ok_errs)

            td_bad_doc = copy.deepcopy(td_ok_doc)
            td_bad_doc["templates"][0]["layers"][2]["tools"]["shadowEnabled"] = True
            td_bad_doc["templates"][0]["layers"][2]["property"]["base_text"]["textDepth"]["depth"] = 50
            td_bad_doc["templates"][0]["layers"][2]["property"]["base_text"]["textDepth"]["material"] = "chrome"
            td_bad_errs, _, _ = validate_zip(_pack_doc(t, "td_bad", td_bad_doc))
            self.assertTrue(any("textDepth.depth" in e for e in td_bad_errs), td_bad_errs)
            self.assertTrue(any("textDepth.material" in e for e in td_bad_errs), td_bad_errs)
            self.assertTrue(any("textDepth requires plain or curved text" in e for e in td_bad_errs), td_bad_errs)

    def test_v262_localize_ai_preview_title_remark_and_prompt_token_sync(self):
        """Regression for v2.6.2 P0/P2: localizing labels rewrites {OldLabel} -> {NewLabel} in aiPreview prompts while preserving English prose & numeric IDs."""
        from localize_pixozy_zip import apply_translations_to_doc, extract_translatable_strings_from_doc

        doc = {
            "name": "Irish Metal Sign",
            "width": 1600,
            "high": 1600,
            "dpi": 150,
            "font": [],
            "templates": [
                {
                    "tid": 1,
                    "name": "Front",
                    "layers": [
                        {
                            "id": 601,
                            "layer_id": 601,
                            "index_layer": 3,
                            "visible": 1,
                            "title": "Generate AI Metal Sign Preview",
                            "type": "aiPreview",
                            "tools": {"type": "aiPreview", "left": 210, "top": 120, "width": 1180, "height": 1280},
                            "property": {
                                "ai_preview": {
                                    "title": "Generate AI Metal Sign Preview",
                                    "remark": "Enter your name and click Preview.",
                                    "requiredOn": True,
                                    "baseImage": "/uploads/pixozy/metal/ref-sign.png",
                                    "prompt": "Using [底图], weld \"{Enter Name}\" in {401} gold letters matching {Enter Name} style.",
                                    "allowRegenerate": True,
                                    "allowPurchaseWithoutPreview": False,
                                    "canvasImage": {
                                        "fit": "contain",
                                        "alignment": 4,
                                        "trimTransparent": True,
                                        "previewShow": True,
                                        "renderToCanvas": True,
                                        "renderToMirrorCanvas": True,
                                        "hideLayerIds": ["201", "401"],
                                    },
                                },
                                "pixozy": {
                                    "label": "Generate AI Metal Sign Preview",
                                    "config": {
                                        "aiPreview": {
                                            "remark": "Enter your name and click Preview.",
                                            "prompt": "Using [底图], weld \"{Enter Name}\" in {401} gold letters.",
                                        }
                                    },
                                },
                            },
                        },
                        {
                            "id": 401,
                            "layer_id": 401,
                            "index_layer": 2,
                            "visible": 1,
                            "title": "Enter Name",
                            "type": "text",
                            "tools": {"type": "text", "left": 800, "top": 1150, "width": 600, "height": 120, "text": "Graham"},
                            "property": {
                                "base_text": {
                                    "text": "Graham",
                                    "option": 1,
                                    "previewShow": False,
                                    "renderToCanvas": False,
                                    "renderToMirrorCanvas": False,
                                },
                                "individuation_text": {
                                    "option": 1,
                                    "inputType": 1,
                                    "inputParse": 1,
                                    "inputLimit": 15,
                                    "title": "Enter Name",
                                },
                            },
                        },
                        {
                            "id": 201,
                            "layer_id": 201,
                            "index_layer": 1,
                            "visible": 1,
                            "title": "Sample Sign",
                            "type": "image",
                            "url": "/uploads/pixozy/metal/ref-sign.png",
                            "tools": {"type": "image", "src": "/uploads/pixozy/metal/ref-sign.png", "left": 210, "top": 120, "width": 1180, "height": 1280, "scaleX": 1, "scaleY": 1},
                            "property": {"individuation_image": {"option": 0, "previewShow": True, "renderToCanvas": True}},
                        },
                    ],
                }
            ],
            "pixozy": {
                "schema": {
                    "name": "Irish Metal Sign",
                    "layers": [
                        {
                            "id": "601",
                            "type": "aiPreview",
                            "label": "Generate AI Metal Sign Preview",
                            "config": {
                                "aiPreview": {
                                    "remark": "Enter your name and click Preview.",
                                    "prompt": "Using [底图], weld \"{Enter Name}\" in {401} gold letters.",
                                }
                            },
                        },
                        {
                            "id": "401",
                            "type": "text",
                            "label": "Enter Name",
                            "config": {"text": {"defaultValue": "Graham"}},
                        },
                    ],
                }
            },
        }

        extracted = extract_translatable_strings_from_doc(doc, "de")
        by_src = {e["source"]: e for e in extracted["entries"]}
        self.assertIn("Generate AI Metal Sign Preview", by_src)
        self.assertIn("Enter your name and click Preview.", by_src)
        self.assertIn("Enter Name", by_src)
        self.assertIn("T0:Layer[601].ai_preview.title", by_src["Generate AI Metal Sign Preview"]["locations"])
        self.assertIn("T0:Layer[601].ai_preview.remark", by_src["Enter your name and click Preview."]["locations"])
        # English AI prompt prose must NEVER be extracted for translation
        self.assertNotIn(
            'Using [底图], weld "{Enter Name}" in {401} gold letters matching {Enter Name} style.',
            by_src,
        )

        mapping = {
            "Irish Metal Sign": "Irisches Metallschild",
            "Generate AI Metal Sign Preview": "KI-Metallschild-Vorschau erstellen",
            "Enter your name and click Preview.": "Namen eingeben und auf Vorschau klicken.",
            "Enter Name": "Namen eingeben",
            "Graham": "Müller",
        }
        localized, stats = apply_translations_to_doc(doc, mapping)
        self.assertGreaterEqual(stats["ai_prompt_tokens_synced"], 4)

        aip_l = localized["templates"][0]["layers"][0]
        self.assertEqual(aip_l["title"], "KI-Metallschild-Vorschau erstellen")
        self.assertEqual(aip_l["property"]["ai_preview"]["title"], "KI-Metallschild-Vorschau erstellen")
        self.assertEqual(aip_l["property"]["ai_preview"]["remark"], "Namen eingeben und auf Vorschau klicken.")
        self.assertEqual(
            aip_l["property"]["ai_preview"]["prompt"],
            'Using [底图], weld "{Namen eingeben}" in {401} gold letters matching {Namen eingeben} style.',
        )
        self.assertEqual(
            aip_l["property"]["pixozy"]["config"]["aiPreview"]["prompt"],
            'Using [底图], weld "{Namen eingeben}" in {401} gold letters.',
        )
        self.assertEqual(
            localized["pixozy"]["schema"]["layers"][0]["config"]["aiPreview"]["prompt"],
            'Using [底图], weld "{Namen eingeben}" in {401} gold letters.',
        )

        # Standalone canonical_pixozy_schema format also syncs {OldLabel} -> {NewLabel}
        standalone_schema = copy.deepcopy(doc["pixozy"]["schema"])
        standalone_schema["version"] = 1
        loc_schema, schema_stats = apply_translations_to_doc(standalone_schema, mapping)
        self.assertEqual(schema_stats["ai_prompt_tokens_synced"], 1)
        self.assertEqual(
            loc_schema["layers"][0]["config"]["aiPreview"]["prompt"],
            'Using [底图], weld "{Namen eingeben}" in {401} gold letters.',
        )
        self.assertEqual(
            loc_schema["layers"][0]["config"]["aiPreview"]["remark"],
            "Namen eingeben und auf Vorschau klicken.",
        )

        # Untranslated ZIP catches ai_preview.title under --target-locale de; localized ZIP passes cleanly with 0 errors/warnings
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            ref_png = t / "ref.png"
            write_transparent_png(ref_png, 1180, 1280)
            ref_bytes = ref_png.read_bytes()

            untrans_zip = t / "untrans.zip"
            with zipfile.ZipFile(untrans_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(doc))
                zf.writestr("uploads/pixozy/metal/ref-sign.png", ref_bytes)
            eu, wu, _ = validate_zip(untrans_zip, target_locale="de")
            self.assertEqual(eu, [], eu)
            self.assertTrue(any("ai_preview.title='Generate AI Metal Sign Preview'" in w for w in wu), wu)

            clean_zip = t / "clean.zip"
            with zipfile.ZipFile(clean_zip, "w") as zf:
                zf.writestr("uploads/custom/export/info.txt", json.dumps(localized))
                zf.writestr("uploads/pixozy/metal/ref-sign.png", ref_bytes)
            ec, wc, _ = validate_zip(clean_zip, target_locale="de")
            self.assertEqual(ec, [], ec)
            self.assertFalse(any("untranslated English" in w for w in wc), wc)
            self.assertFalse(any("previewShow=false" in w for w in wc), wc)

    def test_v270_sqlite_launch_batch_ledger_backfill_locks_and_tabs(self):
        """Regression for v2.7.0: SQLite single-writer launch_batch.py 12->10 backfill, write-intent locks, 2-strike switch, stale reset, and Chrome 2+2 tab guard."""
        import sqlite3
        import subprocess
        import time

        script = Path(__file__).resolve().parents[1] / "skills/pixozy-storefront-launch-qa/scripts/launch_batch.py"
        self.assertTrue(script.is_file())

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            db = t / ".pixozy-launch.db"

            def run_cmd(*args, expect_err=None):
                proc = subprocess.run(
                    [sys.executable, str(script), "--db", str(db), *args],
                    cwd=t,
                    capture_output=True,
                    text=True,
                )
                if expect_err:
                    self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                    err_obj = json.loads(proc.stderr)
                    self.assertEqual(err_obj["error"], expect_err, err_obj)
                    return err_obj
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return json.loads(proc.stdout)

            # 1. Start with target=10 and 12 candidate URLs (with duplicate tracking params auto-deduped)
            urls = [f"https://www.duckbe.com/products/pod-sign-{i}?utm_source=fb&st=1" for i in range(1, 13)]
            urls.append("https://www.duckbe.com/products/pod-sign-1?fbclid=xyz")  # duplicate after tracking strip
            st = run_cmd("start", "--target", "10", "--store-admin-url", "https://shop.myshopline.com/admin", "--target-locale", "de", *urls)
            self.assertEqual(st["status"], "continue")
            self.assertEqual(st["queued_candidates"], 12)
            self.assertEqual(st["target"], 10)
            self.assertEqual(st["next"]["slug"], "pod-sign-1")

            # Cannot re-run start on existing ledger
            run_cmd("start", "--target", "5", urls[0], expect_err="ERR_LEDGER_EXISTS")

            # 2. Chrome tab ledger: baseline protection, URL dedup (tracking params stripped, business params kept), 2+2 slot caps
            run_cmd("tabs", "baseline", "tab-0", "--url", "https://docs.google.com/spreadsheets/d/1", "--title", "Tracker")
            run_cmd("tabs", "close", "tab-0", expect_err="ERR_BASELINE_TAB")
            run_cmd("tabs", "open", "tab-0", "--slot", "ref", "--url", "https://www.duckbe.com/products/pod-sign-1", expect_err="ERR_BASELINE_TAB")
            run_cmd("tabs", "open", "tab-1", "--slot", "store_admin", "--url", "https://shop.myshopline.com/admin")
            run_cmd("tabs", "open", "tab-2", "--slot", "pixozy_admin", "--url", "https://app.getpixozy.com/app/admin-ui?adminUiPath=artworks&platform=shopline")
            # Duplicate tracking-stripped URL rejected
            run_cmd("tabs", "open", "tab-3", "--slot", "ref", "--url", "https://www.duckbe.com/products/pod-sign-1?utm_medium=cpc", "--item", "pod-sign-1")
            run_cmd("tabs", "open", "tab-4", "--slot", "preview", "--url", "https://www.duckbe.com/products/pod-sign-1?gclid=99", "--item", "pod-sign-1", expect_err="ERR_DUPLICATE_TAB_URL")
            # Second ref tab blocked by 1-slot cap until tab-3 closes
            run_cmd("tabs", "open", "tab-4", "--slot", "ref", "--url", "https://www.duckbe.com/products/pod-sign-2", "--item", "pod-sign-2", expect_err="ERR_TAB_SLOT_FULL")
            # Distinct route params (adminUiPath) are NOT treated as duplicate
            run_cmd("tabs", "open", "tab-5", "--slot", "preview", "--url", "https://shop.example.com/products/pod-sign-1?variant=111", "--item", "pod-sign-1")

            # 3. Concurrent CSV upload write-intent lock (only 1 of 2 racing processes succeeds!)
            csv_cmd = [sys.executable, str(script), "--db", str(db), "csv", "intent", "--csv", "./batch-products-import.csv"]
            procs = [subprocess.Popen(csv_cmd, cwd=t, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(2)]
            for p in procs:
                p.communicate(timeout=10)
            self.assertCountEqual([p.returncode for p in procs], [0, 2])
            run_cmd("csv", "done")

            # 4. 2-strike retry/switch -> 3rd-strike auto-defer on pod-sign-1 (with stale timer reset for backfill!)
            from contextlib import closing
            with closing(sqlite3.connect(db)) as conn:
                raw_st = json.loads(conn.execute("SELECT data FROM ledger WHERE id=1").fetchone()[0])
                raw_st["progress"] = time.time() - 600
                conn.execute("UPDATE ledger SET data=? WHERE id=1", (json.dumps(raw_st),))
                conn.commit()
            s1 = run_cmd("mark", "pod-sign-1", "stuck", "--reason", "export_timeout")
            self.assertEqual(s1["next"]["action"], "retry")
            s2 = run_cmd("mark", "pod-sign-1", "stuck", "--reason", "export_timeout")
            self.assertEqual(s2["next"]["action"], "switch")
            s3 = run_cmd("mark", "pod-sign-1", "stuck", "--reason", "export_timeout")
            self.assertIn("pod-sign-1", s3["blocked"])
            self.assertEqual(s3["next"]["slug"], "pod-sign-2")
            self.assertFalse(s3["next"]["stale"])
            run_cmd("tabs", "close", "tab-3")
            run_cmd("tabs", "close", "tab-5")

            # 5. QA failure cap (2 repair rounds -> 3rd failure isolates pod-sign-2 into blocked and backfills!)
            run_cmd("mark", "pod-sign-2", "zip_ready", "--handle", "sign-2", "--ready-zip", "./s2.zip", "--product-id", "prod-2")
            run_cmd("mark", "pod-sign-2", "artwork_importing")
            # Resume sees lookup_artwork and refuses duplicate artwork_importing
            self.assertEqual(run_cmd("status")["next"]["action"], "lookup_artwork")
            run_cmd("mark", "pod-sign-2", "artwork_importing", expect_err="ERR_STAGE_MISMATCH")
            run_cmd("mark", "pod-sign-2", "artwork_saved", "--artwork-id", "art-2")
            run_cmd("mark", "pod-sign-2", "campaign_creating")
            self.assertEqual(run_cmd("status")["next"]["action"], "lookup_campaign")
            run_cmd("mark", "pod-sign-2", "campaign_bound", "--campaign-id", "cmp-2", "--preview-url", "https://shop.example.com/products/sign-2")
            self.assertEqual(run_cmd("mark", "pod-sign-2", "qa_failed", "--reason", "missing_border")["next"]["action"], "repair_qa")
            self.assertEqual(run_cmd("mark", "pod-sign-2", "qa_failed", "--reason", "missing_border")["next"]["action"], "repair_qa")
            s_qa3 = run_cmd("mark", "pod-sign-2", "qa_failed", "--reason", "missing_border")
            self.assertIn("pod-sign-2", s_qa3["blocked"])
            self.assertEqual(s_qa3["next"]["slug"], "pod-sign-3")

            # 6. Complete remaining 10 candidates (pod-sign-3 .. pod-sign-12) to hit target 10/10!
            for idx in range(3, 13):
                slug = f"pod-sign-{idx}"
                run_cmd("tabs", "open", f"ref-{idx}", "--slot", "ref", "--url", f"https://www.duckbe.com/products/{slug}", "--item", slug)
                run_cmd("mark", slug, "harvested", "--handle", f"handle-{idx}", "--raw-zip", f"./raw-{idx}.zip")
                run_cmd("mark", slug, "zip_ready", "--ready-zip", f"./ready-{idx}.zip", "--product-id", f"prod-{idx}")
                run_cmd("mark", slug, "artwork_importing")
                # Duplicate artwork ID from earlier item must be rejected
                if idx == 3:
                    run_cmd("mark", slug, "artwork_saved", "--artwork-id", "art-2", expect_err="ERR_DUPLICATE_ID")
                run_cmd("mark", slug, "artwork_saved", "--artwork-id", f"art-{idx}")
                run_cmd("mark", slug, "campaign_creating")
                run_cmd("mark", slug, "campaign_bound", "--campaign-id", f"cmp-{idx}", "--preview-url", f"https://shop.example.com/products/handle-{idx}")
                run_cmd("tabs", "open", f"prev-{idx}", "--slot", "preview", "--url", f"https://shop.example.com/products/handle-{idx}", "--item", slug)
                run_cmd("mark", slug, "qa_passed")
                # Hard cleanup gate: cannot mark completed while temp tabs are open!
                if idx == 3:
                    run_cmd("mark", slug, "completed", expect_err="ERR_TEMP_TABS_OPEN")
                run_cmd("tabs", "close", f"ref-{idx}")
                run_cmd("tabs", "close", f"prev-{idx}")
                st = run_cmd("mark", slug, "completed")

            self.assertEqual(st["status"], "completed")
            self.assertEqual(st["completed_count"], 10)
            self.assertEqual(len(st["blocked"]), 2)
            self.assertEqual(st["open_temp_tabs"], [])

            # 7. Report & finish auto-delete DB cleanly
            rep = run_cmd("report")
            self.assertIn("Chrome 标签清理：", rep["cleanup_receipt"])
            self.assertGreater(len(rep["recent_events"]), 10)
            fin = run_cmd("finish")
            self.assertTrue(fin["ledger_deleted"])
            self.assertFalse(db.exists())

    def test_v271_admin_image_url_perspective_and_multiimage_contracts(self):
        """Regression for v2.7.1: Pixozy Admin blank-canvas layer.url/scaleX/scaleY, imagePerspective convexity/crop parity, auto-fix, and multiImage caveat."""
        from diagnose_and_fix_pixozy_zip import fix_pixozy_zip

        def _base_doc() -> dict:
            return {
                "name": "Ferris Wheel 6-Photo Test",
                "width": 1600,
                "high": 1600,
                "style": "PNG-RGB",
                "status": "normal",
                "preview_image": "/uploads/pixozy/ferris/cover.png",
                "font": [],
                "resource": [],
                "additional_options": [],
                "clipart_categories": [],
                "resourceOther": [
                    "/uploads/pixozy/ferris/cover.png",
                    "/uploads/pixozy/ferris/transparent-800x800.png",
                    "/uploads/pixozy/ferris/bg.png",
                    "/uploads/pixozy/ferris/sample-1.png",
                ],
                "plan_config": {
                    "title": "Ferris",
                    "type": 1,
                    "imported_previews": {
                        "version": 1,
                        "images": [
                            {
                                "key": "main_preview",
                                "image_url": "/uploads/pixozy/ferris/transparent-800x800.png",
                                "width": 800,
                                "height": 800,
                                "layers": [
                                    {
                                        "type": "print",
                                        "artwork_ref": "self",
                                        "visible": True,
                                        "opacity": 1,
                                        "rect": {"left": 0, "top": 0, "width": 800, "height": 800, "angle": 0},
                                    }
                                ],
                            }
                        ],
                    },
                },
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Front",
                        "layers": [
                            {
                                "id": 201,
                                "layer_id": 201,
                                "pid": 0,
                                "type": "image",
                                "title": "Photo (1/6)",
                                "index_layer": 2,
                                "index_preview": 1,
                                "visible": 1,
                                "selectable": 1,
                                "open": 0,
                                "url": "/uploads/pixozy/ferris/sample-1.png",
                                "tools": {
                                    "type": "image",
                                    "left": 655.6,
                                    "top": 261.9,
                                    "width": 266.8,
                                    "height": 206.4,
                                    "angle": 0,
                                    "scaleX": 1,
                                    "scaleY": 1,
                                    "opacity": 1,
                                    "originX": "left",
                                    "originY": "top",
                                    "src": "/uploads/pixozy/ferris/sample-1.png",
                                    "strokeWidth": 0,
                                    "imagePerspective": {
                                        "sourceAspectRatio": 1.3333,
                                        "corners": {
                                            "tl": {"x": 0.0, "y": 0.03},
                                            "tr": {"x": 1.0, "y": 0.0},
                                            "br": {"x": 1.0, "y": 1.0},
                                            "bl": {"x": 0.0, "y": 1.0},
                                        },
                                    },
                                },
                                "property": {
                                    "individuation_image": {
                                        "option": 3,
                                        "renderToCanvas": True,
                                        "renderToMirrorCanvas": True,
                                        "previewShow": True,
                                    },
                                    "imageUpload": {
                                        "type": 2,
                                        "title": "Photo (1/6)",
                                        "requiredOn": True,
                                        "cropMode": "fixed",
                                        "cropAspectRatio": 1.3333,
                                        "initialFit": "cover",
                                    },
                                },
                            },
                            {
                                "id": 101,
                                "layer_id": 101,
                                "pid": 0,
                                "type": "image",
                                "title": "Ferris Background (Preview Only)",
                                "index_layer": 1,
                                "index_preview": 2,
                                "visible": 1,
                                "selectable": 0,
                                "open": 0,
                                "url": "/uploads/pixozy/ferris/bg.png",
                                "tools": {
                                    "type": "image",
                                    "left": 0,
                                    "top": 0,
                                    "width": 1600,
                                    "height": 1600,
                                    "angle": 0,
                                    "scaleX": 1,
                                    "scaleY": 1,
                                    "opacity": 1,
                                    "originX": "left",
                                    "originY": "top",
                                    "src": "/uploads/pixozy/ferris/bg.png",
                                    "strokeWidth": 0,
                                },
                                "property": {
                                    "individuation_image": {
                                        "option": 0,
                                        "renderToCanvas": False,
                                        "renderToMirrorCanvas": False,
                                        "previewShow": True,
                                    }
                                },
                            },
                        ],
                    }
                ],
            }

        def _pack(tmp_root: Path, slug: str, doc: dict) -> Path:
            stage = tmp_root / slug
            info_p = stage / "uploads/custom/export/info.txt"
            info_p.parent.mkdir(parents=True, exist_ok=True)
            info_p.write_text(json.dumps(doc), encoding="utf-8")
            write_transparent_png(stage / "uploads/pixozy/ferris/cover.png", 800, 800)
            write_transparent_png(stage / "uploads/pixozy/ferris/transparent-800x800.png", 800, 800)
            write_transparent_png(stage / "uploads/pixozy/ferris/bg.png", 1600, 1600)
            write_transparent_png(stage / "uploads/pixozy/ferris/sample-1.png", 800, 600)
            out_z = tmp_root / f"{slug}.zip"
            pack_zip(stage, out_z)
            return out_z

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)

            # 1. Clean 3D perspective live-upload model passes with 0 errors, 0 warnings, and detects imagePerspective
            clean_z = _pack(t, "clean", _base_doc())
            errs, warns, summary = validate_zip(clean_z)
            self.assertEqual(errs, [], errs)
            self.assertEqual(warns, [], warns)
            self.assertIn("imagePerspective", summary["compatibility"]["detected_components"])

            # 2. Missing top-level layer.url & scaleX/scaleY (blank Admin canvas bug) -> ERROR + WARN -> auto-fix repairs cleanly!
            blank_doc = _base_doc()
            for lyr in blank_doc["templates"][0]["layers"]:
                lyr.pop("url", None)
                lyr["tools"].pop("scaleX", None)
                lyr["tools"].pop("scaleY", None)
            blank_z = _pack(t, "blank", blank_doc)
            errs, warns, _ = validate_zip(blank_z)
            self.assertEqual(sum(1 for e in errs if "missing top-level layer.url" in e), 2, errs)
            self.assertEqual(sum(1 for w in warns if "missing explicit tools.scaleX/scaleY" in w), 2, warns)

            fixed_z = t / "blank-fixed.zip"
            fixes, _ = fix_pixozy_zip(blank_z, fixed_z)
            self.assertEqual(len(fixes), 2, fixes)
            post_errs, post_warns, _ = validate_zip(fixed_z)
            self.assertEqual(post_errs, [], post_errs)
            self.assertEqual(post_warns, [], post_warns)

            # 3. Invalid imagePerspective (bowtie/self-intersecting quad + bad sourceAspectRatio + contour conflict + crop mismatch)
            bad_p = _base_doc()
            l201 = bad_p["templates"][0]["layers"][0]
            l201["tools"]["scaleX"] = 0
            l201["tools"]["imagePerspective"] = {
                "sourceAspectRatio": -1,
                "corners": {
                    "tl": {"x": 0, "y": 0},
                    "tr": {"x": 1, "y": 1},
                    "br": {"x": 1, "y": 0},
                    "bl": {"x": 0, "y": 1},
                },
            }
            l201["tools"]["imageContourBorder"] = {
                "algorithm": "teeinblue-alpha-v1",
                "size": 10,
                "color": "#ffffff",
                "line": False,
                "fit": "contain",
            }
            errs, _, _ = validate_zip(_pack(t, "bad-persp", bad_p))
            self.assertTrue(any("tools.scaleX must be a non-zero finite number" in e for e in errs), errs)
            self.assertTrue(any("sourceAspectRatio" in e for e in errs), errs)
            self.assertTrue(any("non-degenerate convex quad" in e for e in errs), errs)
            self.assertTrue(any("cannot be combined with tools.imagePerspective" in e for e in errs), errs)

            # 4. Crop aspect ratio mismatch warning on valid perspective
            crop_mm = _base_doc()
            crop_mm["templates"][0]["layers"][0]["property"]["imageUpload"]["cropAspectRatio"] = 2.0
            errs, warns, _ = validate_zip(_pack(t, "crop-mm", crop_mm))
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("differs by >15%" in w for w in warns), warns)

            # 5. multiImage fixedTargetLayerIds validation + Admin preview caveat warning
            mi_doc = _base_doc()
            mi_doc["templates"][0]["layers"][0]["property"]["individuation_image"]["option"] = 0
            mi_doc["templates"][0]["layers"][0]["property"].pop("imageUpload", None)
            mi_doc["templates"][0]["layers"].insert(
                0,
                {
                    "id": 901,
                    "layer_id": 901,
                    "pid": 0,
                    "type": "multiImage",
                    "title": "Upload Photos",
                    "index_layer": 3,
                    "index_preview": 1,
                    "visible": 1,
                    "tools": {"type": "multiImage", "left": 0, "top": 0, "width": 1600, "height": 1600},
                    "property": {
                        "multi_image": {
                            "text": "Upload Photos",
                            "minCount": 1,
                            "maxCount": 1,
                            "fixedTargetLayerIds": ["201"],
                        }
                    },
                },
            )
            errs, warns, _ = validate_zip(_pack(t, "multi-ok", mi_doc))
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("Pixozy Admin right-side preview does NOT wire multiImage" in w for w in warns), warns)

            # Invalid multiImage bounds & unknown/duplicate targets
            mi_bad = copy.deepcopy(mi_doc)
            mi_bad["templates"][0]["layers"][0]["property"]["multi_image"] = {
                "text": "Upload Photos",
                "minCount": 4,
                "maxCount": 2,
                "fixedTargetLayerIds": ["201", "201", "9999"],
            }
            errs, _, _ = validate_zip(_pack(t, "multi-bad", mi_bad))
            self.assertTrue(any("cannot exceed maxCount" in e for e in errs), errs)
            self.assertTrue(any("duplicate layer ID '201'" in e for e in errs), errs)
            self.assertTrue(any("'9999' does not match any layer id" in e for e in errs), errs)

    def test_v272_adversarial_review_fixes(self):
        """Regression for v2.7.2: AI reference clipart exemption, empty static image error, url-only sync, cropAspectRatio <= 0, cross-multiImage target uniqueness, and index_preview form ordering."""
        from diagnose_and_fix_pixozy_zip import fix_pixozy_zip

        def _puzzle_doc() -> dict:
            return {
                "name": "Pieceify Multi-Style Puzzle",
                "width": 1600,
                "high": 1600,
                "style": "PNG-RGB",
                "status": "normal",
                "preview_image": "/uploads/pixozy/p/cover.png",
                "font": [],
                "resource": [
                    [
                        {
                            "type": "clipart",
                            "category": {"id": 700, "pid": 0, "name": "Art Styles", "category_type": "clipart_category", "children_type": 1},
                            "list": [
                                {"id": 7001, "relation_id": 700, "name": "Oil Painting", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/p/s1.png", "thumb_image": "/uploads/pixozy/p/s1.png"},
                                {"id": 7002, "relation_id": 700, "name": "Cartoon", "type": "image", "order": 2, "origin_image": "/uploads/pixozy/p/s2.png", "thumb_image": "/uploads/pixozy/p/s2.png"},
                            ],
                        }
                    ]
                ],
                "additional_options": [],
                "clipart_categories": [],
                "resourceOther": [
                    "/uploads/pixozy/p/cover.png",
                    "/uploads/pixozy/p/transparent-800x800.png",
                    "/uploads/pixozy/p/bg.png",
                    "/uploads/pixozy/p/s1.png",
                    "/uploads/pixozy/p/s2.png",
                    "/uploads/pixozy/p/up.png",
                ],
                "plan_config": {
                    "title": "Puzzle",
                    "type": 1,
                    "imported_previews": {
                        "version": 1,
                        "images": [
                            {
                                "key": "main",
                                "image_url": "/uploads/pixozy/p/transparent-800x800.png",
                                "width": 800,
                                "height": 800,
                                "layers": [{"type": "print", "artwork_ref": "self", "visible": True, "opacity": 1, "rect": {"left": 0, "top": 0, "width": 800, "height": 800, "angle": 0}}],
                            }
                        ],
                    },
                },
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Front",
                        "layers": [
                            {
                                "id": 201,
                                "layer_id": 201,
                                "type": "image",
                                "title": "Upload Your Photo",
                                "index_layer": 3,
                                "index_preview": 2,
                                "visible": 1,
                                "url": "/uploads/pixozy/p/up.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/p/up.png", "left": 160, "top": 160, "width": 1280, "height": 1280, "scaleX": 1, "scaleY": 1},
                                "property": {
                                    "individuation_image": {"option": 3, "previewShow": True, "renderToCanvas": True},
                                    "imageUpload": {
                                        "type": 2,
                                        "title": "Upload Your Photo",
                                        "requiredOn": True,
                                        "cropMode": "fixed",
                                        "cropAspectRatio": 1,
                                        "initialFit": "cover",
                                        "aiProcessing": {"enabled": True, "referenceLayerId": "301", "prompt": "Restyle ONLY {当前上传图片} into the reference art style.", "allowRegenerate": True},
                                    },
                                },
                            },
                            {
                                "id": 301,
                                "layer_id": 301,
                                "type": "image",
                                "title": "Choose Your Art Style",
                                "index_layer": 2,
                                "index_preview": 1,
                                "visible": 1,
                                "url": "/uploads/pixozy/p/s1.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/p/s1.png", "left": 160, "top": 160, "width": 1280, "height": 1280, "scaleX": 1, "scaleY": 1},
                                "property": {
                                    "individuation_image": {"option": 1, "previewShow": True, "renderToCanvas": False},
                                    "clipart": {"title": "Choose Your Art Style", "requiredOn": True, "category": {"valueCategoryId": 700, "valueDefault": 7001, "showType": 1}},
                                },
                            },
                            {
                                "id": 101,
                                "layer_id": 101,
                                "type": "image",
                                "title": "Tabletop Bg",
                                "index_layer": 1,
                                "index_preview": 3,
                                "visible": 1,
                                "url": "/uploads/pixozy/p/bg.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/p/bg.png", "left": 0, "top": 0, "width": 1600, "height": 1600, "scaleX": 1, "scaleY": 1},
                                "property": {"individuation_image": {"option": 0, "previewShow": True, "renderToCanvas": False}},
                            },
                        ],
                    }
                ],
            }

        def _pack(tmp_root: Path, slug: str, doc: dict) -> Path:
            stage = tmp_root / slug
            info_p = stage / "uploads/custom/export/info.txt"
            info_p.parent.mkdir(parents=True, exist_ok=True)
            info_p.write_text(json.dumps(doc), encoding="utf-8")
            for fn in ("cover.png", "transparent-800x800.png", "bg.png", "s1.png", "s2.png", "up.png"):
                write_transparent_png(stage / "uploads/pixozy/p" / fn, 800, 800)
            out_z = tmp_root / f"{slug}.zip"
            pack_zip(stage, out_z)
            return out_z

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)

            # 1. Clean AI reference clipart (previewShow=true, renderToCanvas=false) -> 0 errors, 0 warnings, READY + index_preview ordering!
            errs, warns, summary = validate_zip(_pack(t, "puzzle-clean", _puzzle_doc()))
            self.assertEqual(errs, [], errs)
            self.assertEqual(warns, [], warns)
            self.assertEqual(summary["compatibility"]["status"], "READY")
            labels = [f["label"] for f in summary["buyer_form"]["visible_always"]]
            self.assertEqual(labels, ["Choose Your Art Style", "Upload Your Photo"])

            # 2. Static image with neither url nor tools.src -> ERROR; url-only without tools.src -> WARN + autofix syncs tools.src & scaleX/scaleY!
            empty_static = _puzzle_doc()
            empty_static["templates"][0]["layers"][2].pop("url")
            empty_static["templates"][0]["layers"][2]["tools"].pop("src")
            errs, _, _ = validate_zip(_pack(t, "empty-static", empty_static))
            self.assertTrue(any("neither layer.url nor tools.src" in e for e in errs), errs)

            url_only = _puzzle_doc()
            url_only["templates"][0]["layers"][2]["tools"].pop("src")
            url_only["templates"][0]["layers"][2]["tools"].pop("scaleX")
            url_only_z = _pack(t, "url-only", url_only)
            errs, warns, _ = validate_zip(url_only_z)
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("without tools.src" in w for w in warns), warns)
            self.assertTrue(any("missing explicit tools.scaleX/scaleY" in w for w in warns), warns)
            fixed_z = t / "url-only-fixed.zip"
            fixes, _ = fix_pixozy_zip(url_only_z, fixed_z)
            self.assertEqual(len(fixes), 1, fixes)
            pe, pw, _ = validate_zip(fixed_z)
            self.assertEqual((pe, pw), ([], []))

            # 3. Invalid negative/zero cropAspectRatio -> ERROR
            bad_car = _puzzle_doc()
            bad_car["templates"][0]["layers"][0]["property"]["imageUpload"]["cropAspectRatio"] = -1.5
            errs, _, _ = validate_zip(_pack(t, "bad-car", bad_car))
            self.assertTrue(any("imageUpload.cropAspectRatio must be a positive finite number" in e for e in errs), errs)

            # 4. Cross-multiImage duplicate target -> ERROR; non-static option=3 target -> WARN
            mi_conflict = _puzzle_doc()
            mi_conflict["templates"][0]["layers"].insert(
                0,
                {
                    "id": 902, "layer_id": 902, "type": "multiImage", "title": "Multi B", "index_layer": 5, "index_preview": 4, "visible": 1,
                    "tools": {"type": "multiImage", "left": 0, "top": 0, "width": 1600, "height": 1600},
                    "property": {"multi_image": {"text": "Multi B", "minCount": 1, "maxCount": 1, "fixedTargetLayerIds": ["101"]}},
                },
            )
            mi_conflict["templates"][0]["layers"].insert(
                0,
                {
                    "id": 901, "layer_id": 901, "type": "multiImage", "title": "Multi A", "index_layer": 4, "index_preview": 5, "visible": 1,
                    "tools": {"type": "multiImage", "left": 0, "top": 0, "width": 1600, "height": 1600},
                    "property": {"multi_image": {"text": "Multi A", "minCount": 1, "maxCount": 2, "fixedTargetLayerIds": ["101", "201"]}},
                },
            )
            errs, warns, _ = validate_zip(_pack(t, "mi-conflict", mi_conflict))
            self.assertTrue(any("already claimed by multiImage" in e for e in errs), errs)
            self.assertTrue(any("targets a non-static image layer (option=3)" in w for w in warns), warns)

    def test_v273_tiered_photo_upsell_pricing_and_clear_on_hide(self):
        """Regression for v2.7.3: 6-vs-12 photo (+$4.99) paid option price sync & conditional imageUpload clearOnHide rules."""

        def _tiered_doc() -> dict:
            return {
                "name": "Ferris Wheel 6 vs 12 Photos (+$4.99)",
                "width": 1600,
                "high": 1600,
                "style": "PNG-RGB",
                "status": "normal",
                "preview_image": "/uploads/pixozy/f/cover.png",
                "font": [],
                "resource": [],
                "additional_options": [],
                "clipart_categories": [],
                "resourceOther": [
                    "/uploads/pixozy/f/cover.png",
                    "/uploads/pixozy/f/transparent-800x800.png",
                    "/uploads/pixozy/f/bg.png",
                    "/uploads/pixozy/f/s1.png",
                ],
                "plan_config": {
                    "title": "Ferris",
                    "type": 1,
                    "imported_previews": {
                        "version": 1,
                        "images": [
                            {
                                "key": "main",
                                "image_url": "/uploads/pixozy/f/transparent-800x800.png",
                                "width": 800,
                                "height": 800,
                                "layers": [{"type": "print", "artwork_ref": "self", "visible": True, "opacity": 1, "rect": {"left": 0, "top": 0, "width": 800, "height": 800, "angle": 0}}],
                            }
                        ],
                    },
                },
                "templates": [
                    {
                        "id": 1,
                        "tid": 1,
                        "name": "Front",
                        "layers": [
                            {
                                "id": 301,
                                "layer_id": 301,
                                "type": "option",
                                "title": "Photo Package",
                                "index_layer": 4,
                                "index_preview": 1,
                                "visible": 1,
                                "tools": {"type": "option", "left": 0, "top": 0, "width": 0, "height": 0},
                                "property": {
                                    "base_option": {
                                        "text": "Choose Photo Quantity",
                                        "requiredOn": True,
                                        "priceOn": True,
                                        "price": {"value": [{"id": 8001, "price": 0}, {"id": 8002, "price": 4.99}]},
                                        "category": {
                                            "value": 800,
                                            "valueDefault": 8001,
                                            "showType": 2,
                                            "apidata": [
                                                {"id": 8001, "relation_id": 800, "name": "6 Photos (Front Only)", "type": "addition", "price": 0, "order": 1},
                                                {"id": 8002, "relation_id": 800, "name": "12 Photos (Double-Sided +$4.99)", "type": "addition", "price": 4.99, "order": 2},
                                            ],
                                        },
                                    }
                                },
                            },
                            {
                                "id": 207,
                                "layer_id": 207,
                                "type": "image",
                                "title": "Back Photo (7/12)",
                                "index_layer": 3,
                                "index_preview": 3,
                                "visible": 1,
                                "url": "/uploads/pixozy/f/s1.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/f/s1.png", "left": 100, "top": 1200, "width": 200, "height": 150, "scaleX": 1, "scaleY": 1},
                                "property": {
                                    "individuation_image": {"option": 3, "previewShow": False, "renderToCanvas": True},
                                    "imageUpload": {"type": 2, "title": "Back Photo (7/12)", "requiredOn": True, "clearOnHide": True, "cropMode": "fixed", "cropAspectRatio": 1.3333, "initialFit": "cover"},
                                    "condition": {"type": 2, "loadOn": False, "layers": {"action": "show", "options": [{"watch_option": 301, "desired_value": [8002]}]}},
                                },
                            },
                            {
                                "id": 201,
                                "layer_id": 201,
                                "type": "image",
                                "title": "Front Photo (1/6)",
                                "index_layer": 2,
                                "index_preview": 2,
                                "visible": 1,
                                "url": "/uploads/pixozy/f/s1.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/f/s1.png", "left": 655, "top": 262, "width": 267, "height": 206, "scaleX": 1, "scaleY": 1},
                                "property": {
                                    "individuation_image": {"option": 3, "previewShow": True, "renderToCanvas": True},
                                    "imageUpload": {"type": 2, "title": "Front Photo (1/6)", "requiredOn": True, "cropMode": "fixed", "cropAspectRatio": 1.3333, "initialFit": "cover"},
                                },
                            },
                            {
                                "id": 101,
                                "layer_id": 101,
                                "type": "image",
                                "title": "Ferris Wheel Bg",
                                "index_layer": 1,
                                "index_preview": 4,
                                "visible": 1,
                                "url": "/uploads/pixozy/f/bg.png",
                                "tools": {"type": "image", "src": "/uploads/pixozy/f/bg.png", "left": 0, "top": 0, "width": 1600, "height": 1600, "scaleX": 1, "scaleY": 1},
                                "property": {"individuation_image": {"option": 0, "previewShow": True, "renderToCanvas": False}},
                            },
                        ],
                    }
                ],
            }

        def _pack(tmp_root: Path, slug: str, doc: dict) -> Path:
            stage = tmp_root / slug
            info_p = stage / "uploads/custom/export/info.txt"
            info_p.parent.mkdir(parents=True, exist_ok=True)
            info_p.write_text(json.dumps(doc), encoding="utf-8")
            for fn in ("cover.png", "transparent-800x800.png", "bg.png", "s1.png"):
                write_transparent_png(stage / "uploads/pixozy/f" / fn, 800, 800)
            out_z = tmp_root / f"{slug}.zip"
            pack_zip(stage, out_z)
            return out_z

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)

            # 1. Clean 6-vs-12 (+$4.99) model passes with 0 errors, 0 warnings, READY
            errs, warns, summary = validate_zip(_pack(t, "clean-6v12", _tiered_doc()))
            self.assertEqual(errs, [], errs)
            self.assertEqual(warns, [], warns)
            self.assertEqual(summary["compatibility"]["status"], "READY")
            self.assertIn("paidOptions", summary["compatibility"]["detected_components"])
            self.assertIn("conditions", summary["compatibility"]["detected_components"])

            # 2. Mismatched apidata[].price vs price.value + missing clearOnHide -> warnings
            mm = _tiered_doc()
            mm["templates"][0]["layers"][0]["property"]["base_option"]["category"]["apidata"][1]["price"] = 0
            mm["templates"][0]["layers"][1]["property"]["imageUpload"].pop("clearOnHide")
            errs, warns, _ = validate_zip(_pack(t, "mm-6v12", mm))
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("price mismatch between base_option.price.value" in w for w in warns), warns)
            self.assertTrue(any("omits imageUpload.clearOnHide=true" in w for w in warns), warns)

            # 3. Non-boolean clearOnHide -> ERROR
            bad_coh = _tiered_doc()
            bad_coh["templates"][0]["layers"][1]["property"]["imageUpload"]["clearOnHide"] = "true"
            errs, _, _ = validate_zip(_pack(t, "bad-coh", bad_coh))
            self.assertTrue(any("imageUpload.clearOnHide must be a boolean" in e for e in errs), errs)

            # 4. Production upload overlap: non-mutually-exclusive overlapping back/front uploads -> WARN;
            #    mutually-exclusive single-select alternatives in the same slot -> NO false positive
            ov = _tiered_doc()
            ov["templates"][0]["layers"][1]["tools"].update({"left": 660, "top": 270, "width": 250, "height": 190})
            errs, warns, _ = validate_zip(_pack(t, "ov-prod", ov))
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("Production upload overlap" in w for w in warns), warns)

            mutex = _tiered_doc()
            mutex["templates"][0]["layers"][1]["tools"].update({"left": 655, "top": 262, "width": 267, "height": 206})
            mutex["templates"][0]["layers"][2]["property"]["condition"] = {
                "type": 2, "loadOn": False,
                "layers": {"action": "show", "options": [{"watch_option": 301, "desired_value": [8001]}]},
            }
            mutex["templates"][0]["layers"][2]["property"]["imageUpload"]["clearOnHide"] = True
            errs, warns, _ = validate_zip(_pack(t, "mutex-prod", mutex))
            self.assertEqual(errs, [], errs)
            self.assertFalse(any("Production upload overlap" in w for w in warns), warns)

            # 5. priceOn=false with non-zero prices -> WARN (silent $0 checkout trap)
            po_off = _tiered_doc()
            po_off["templates"][0]["layers"][0]["property"]["base_option"]["priceOn"] = False
            errs, warns, _ = validate_zip(_pack(t, "po-off", po_off))
            self.assertEqual(errs, [], errs)
            self.assertTrue(any("while base_option.priceOn is not true" in w for w in warns), warns)

            # 6. Duplicate price.value[].id AND non-zero apidata[].price omitted from price.value -> ERRORS
            dup_pv = _tiered_doc()
            dup_pv["templates"][0]["layers"][0]["property"]["base_option"]["price"]["value"] = [
                {"id": 8001, "price": 0},
                {"id": 8001, "price": 0},
            ]
            errs, _, _ = validate_zip(_pack(t, "dup-pv", dup_pv))
            self.assertTrue(any("duplicate option id 8001" in e for e in errs), errs)
            self.assertTrue(any("missing from base_option.price.value" in e for e in errs), errs)

            # 7. condition.scope='control' without clearOnHide=true OR on non-imageUpload -> hard ERRORS
            ctrl_no_coh = _tiered_doc()
            ctrl_no_coh["templates"][0]["layers"][1]["property"]["condition"]["scope"] = "control"
            ctrl_no_coh["templates"][0]["layers"][1]["property"]["imageUpload"]["clearOnHide"] = False
            errs, _, _ = validate_zip(_pack(t, "ctrl-no-coh", ctrl_no_coh))
            self.assertTrue(any("condition.scope='control' requires imageUpload.clearOnHide=true" in e for e in errs), errs)

            ctrl_bad_type = _tiered_doc()
            ctrl_bad_type["templates"][0]["layers"][3]["property"]["condition"] = {
                "type": 2, "scope": "control", "loadOn": False,
                "layers": {"action": "show", "options": [{"watch_option": 301, "desired_value": [8002]}]},
            }
            errs, _, _ = validate_zip(_pack(t, "ctrl-bad-type", ctrl_bad_type))
            self.assertTrue(any("condition.scope='control' requires an imageUpload" in e for e in errs), errs)

            # 8. Invalid condition.layers.action, self-watch cycle, and empty desired_value []
            bad_cond = _tiered_doc()
            bad_cond["templates"][0]["layers"][1]["property"]["condition"]["layers"] = {
                "action": "reveal",
                "options": [
                    {"watch_option": 207, "desired_value": [8002]},
                    {"watch_option": 301, "desired_value": []},
                ],
            }
            errs, warns, _ = validate_zip(_pack(t, "bad-cond", bad_cond))
            self.assertTrue(any("condition.layers.action must be 'show' or 'hide'" in e for e in errs), errs)
            self.assertTrue(any("cannot reference itself" in e for e in errs), errs)
            self.assertTrue(any("empty desired_value []" in w for w in warns), warns)

            # 9. diagnose_and_fix_pixozy_zip --fix auto-repairs clearOnHide + exact dup/missing/mismatched price.value
            from diagnose_and_fix_pixozy_zip import fix_pixozy_zip

            fixable = _tiered_doc()
            fixable["templates"][0]["layers"][0]["property"]["base_option"]["price"]["value"] = [
                {"id": 8001, "price": 0},
                {"id": 8001, "price": 0},
            ]  # exact dup + missing 8002 (apidata price=4.99)
            fixable["templates"][0]["layers"][1]["property"]["imageUpload"].pop("clearOnHide")
            fixable_zip = _pack(t, "fixable-6v12", fixable)
            fixed_zip = t / "fixable-6v12-fixed.zip"
            fixes, _ = fix_pixozy_zip(fixable_zip, fixed_zip)
            self.assertGreaterEqual(len(fixes), 2, fixes)
            f_errs, f_warns, f_sum = validate_zip(fixed_zip)
            self.assertEqual(f_errs, [], f_errs)
            self.assertEqual(f_warns, [], f_warns)
            self.assertEqual(f_sum["compatibility"]["status"], "READY")

            # Conflicting duplicate price.value entries must NOT be guessed silently by --fix
            conflict = _tiered_doc()
            conflict["templates"][0]["layers"][0]["property"]["base_option"]["price"]["value"] = [
                {"id": 8002, "price": 4.99},
                {"id": 8002, "price": 9.99},
            ]
            conflict_fixed = t / "conflict-fixed.zip"
            fix_pixozy_zip(_pack(t, "conflict-6v12", conflict), conflict_fixed)
            c_errs, _, _ = validate_zip(conflict_fixed)
            self.assertTrue(any("duplicate option id 8002" in e for e in c_errs), c_errs)

    def test_v274_sales_channels_select_all_protocol_and_ledger(self):
        """Regression for v2.7.4: mandatory Phase 3 select-all sales channels (管理销售渠道 -> 全选) docs + launch_batch.py tracking."""
        import subprocess

        repo_root = Path(__file__).resolve().parents[1]
        launch_dir = repo_root / "skills/pixozy-storefront-launch-qa"
        skill_md = (launch_dir / "SKILL.md").read_text(encoding="utf-8")
        ref01 = (launch_dir / "references/01-universal-store-csv-contract.md").read_text(encoding="utf-8")
        ref02 = (launch_dir / "references/02-pixozy-tools-campaign-and-visual-qa.md").read_text(encoding="utf-8")
        ref06 = (launch_dir / "references/06-autonomous-completion-and-checkpoint.md").read_text(encoding="utf-8")

        for doc_label, text in (("SKILL.md", skill_md), ("01-csv", ref01), ("02-qa", ref02), ("06-batch", ref06)):
            for needle in ("管理销售渠道", "全选", "Facebook"):
                self.assertIn(needle, text, f"Missing '{needle}' in {doc_label}")
        self.assertIn("--sales-channels-all", skill_md)
        self.assertIn("--sales-channels-all", ref06)
        self.assertIn("Bulk Action", ref01)

        batch_script = str(launch_dir / "scripts/launch_batch.py")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / ".pixozy-launch.db"

            def _run(*args: str) -> dict:
                proc = subprocess.run(
                    [sys.executable, batch_script, "--db", str(db_path), *args],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, f"cmd={args} stderr={proc.stderr}")
                return json.loads(proc.stdout)

            st = _run(
                "start", "--target", "2",
                "--store-admin-url", "https://demo.myshopline.com/admin",
                "https://www.duckbe.com/products/item-1",
                "https://www.duckbe.com/products/item-2",
                "https://www.duckbe.com/products/backfill-1",
            )
            self.assertFalse(st["batch_sales_channels_all"])
            self.assertFalse(st["next"]["sales_channels_all"])

            # Harvest item-1 (in merged CSV), block item-2, leave backfill-1 pending (NOT in CSV)
            _run("mark", "item-1", "harvested", "--handle", "item-1")
            _run("mark", "item-2", "block", "--reason", "out_of_stock")
            _run("csv", "intent", "--csv", "./batch-products-import.csv")
            st_done = _run("csv", "done", "--sales-channels-all")
            self.assertTrue(st_done["batch_sales_channels_all"])
            self.assertTrue(st_done["next"]["sales_channels_all"])

            # Later backfill URL added after bulk action must also start False until checked individually
            _run("add", "https://www.duckbe.com/products/item-3")
            rep1 = _run("report")
            by_slug = {it["slug"]: it for it in rep1["items"]}
            self.assertTrue(by_slug["item-1"]["sales_channels_all"])
            self.assertFalse(by_slug["item-2"]["sales_channels_all"])
            self.assertFalse(by_slug["backfill-1"]["sales_channels_all"])
            self.assertFalse(by_slug["item-3"]["sales_channels_all"])

            # Individually marking backfill items with --sales-channels-all sets True
            _run("mark", "backfill-1", "zip_ready", "--ready-zip", "./bf-1.zip", "--product-id", "prod-bf1", "--sales-channels-all")
            rep2 = _run("report")
            by_slug2 = {it["slug"]: it for it in rep2["items"]}
            self.assertTrue(by_slug2["backfill-1"]["sales_channels_all"])
            self.assertEqual(rep2["sales_channels_unchecked_completed"], [])
            self.assertEqual(rep2["sales_channels_unchecked"], [])

            # Deep-review check: `csv done` first, THEN `csv channels-all` or idempotent `csv done --sales-channels-all` works cleanly;
            # and `sales_channels_unchecked` flags imported items with store_product_id missing sales_channels_all
            db_path2 = Path(tmp) / ".pixozy-launch-2.db"

            def _run2(*args: str) -> dict:
                proc = subprocess.run(
                    [sys.executable, batch_script, "--db", str(db_path2), *args],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, f"cmd={args} stderr={proc.stderr}")
                return json.loads(proc.stdout)

            _run2("start", "--target", "2", "https://www.duckbe.com/products/a", "https://www.duckbe.com/products/b")
            _run2("mark", "a", "zip_ready", "--ready-zip", "./a.zip", "--product-id", "pid-a")
            _run2("csv", "intent", "--csv", "./batch.csv")
            _run2("csv", "done")
            rep_pre = _run2("report")
            self.assertEqual(rep_pre["sales_channels_unchecked"], ["a"])
            # Now record bulk sales channels via `csv channels-all` AND idempotent `csv done --sales-channels-all`
            st_ch = _run2("csv", "channels-all")
            self.assertTrue(st_ch["batch_sales_channels_all"])
            self.assertTrue(st_ch["next"]["sales_channels_all"])
            st_idem = _run2("csv", "done", "--sales-channels-all")
            self.assertTrue(st_idem["batch_sales_channels_all"])
            rep_post = _run2("report")
            self.assertEqual(rep_post["sales_channels_unchecked"], [])

    def test_v274_cached_update_check_and_json_integrity(self):
        """Regression for v2.7.4: 24h-cached multi-transport check_skill_update.py, strict SemVer, quiet/opt-out & single-JSON CLI."""
        import os
        import subprocess
        from unittest import mock

        repo_root = Path(__file__).resolve().parents[1]
        builder_chk = repo_root / "skills/pixozy-pod-model-builder/scripts/check_skill_update.py"
        launch_chk = repo_root / "skills/pixozy-storefront-launch-qa/scripts/check_skill_update.py"
        self.assertTrue(builder_chk.is_file() and launch_chk.is_file())
        self.assertEqual(builder_chk.read_bytes(), launch_chk.read_bytes(), "Both skills must ship identical check_skill_update.py")

        # Both SKILL.md files document session-entry check_skill_update.py --quiet
        for sk in (
            repo_root / "skills/pixozy-pod-model-builder/SKILL.md",
            repo_root / "skills/pixozy-storefront-launch-qa/SKILL.md",
        ):
            txt = sk.read_text(encoding="utf-8")
            self.assertIn("check_skill_update.py --quiet", txt, sk)
            self.assertIn(".pixozy-update-check.json", txt, sk)

        import check_skill_update as csu

        self.assertIsNone(csu.parse_strict_semver("<html><body>2026</body></html>"))
        self.assertIsNone(csu.parse_strict_semver("2.7"))
        self.assertEqual(csu.parse_strict_semver("v2.8.0"), (2, 8, 0))
        self.assertTrue(csu.is_newer_version("2.8.0", "2.7.4"))
        self.assertFalse(csu.is_newer_version("2.7.4", "2.7.4"))
        self.assertFalse(csu.is_newer_version("<html>bad</html>", "2.7.4"))

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            cache = t / ".pixozy-update-check.json"

            # 1. Captive-portal HTML on raw VERSION rejected -> cleanly falls back to tags API & caches for 24h
            calls: List[str] = []

            def fake_getter(url: str, timeout: float, ua: str):
                calls.append(url)
                if "raw.githubusercontent.com" in url:
                    return "<html>Captive Portal 2099</html>", None
                return json.dumps([{"name": "v2.7.3"}, {"name": "v9.1.0"}, {"name": "not-a-tag"}]), None

            info1 = csu.check_for_skill_update(cache_path=cache, now_ts=1000.0, http_getter=fake_getter)
            self.assertEqual(info1["remote_version"], "9.1.0")
            self.assertTrue(info1["update_available"])
            self.assertFalse(info1["from_cache"])
            self.assertEqual(len(calls), 2)
            self.assertIn("发现新版 Pixozy Skills: v9.1.0", csu.format_update_notice(info1, quiet=True))

            # 2. Second call within 24h hits cache with ZERO network calls
            info2 = csu.check_for_skill_update(cache_path=cache, now_ts=1000.0 + 3600, http_getter=fake_getter)
            self.assertTrue(info2["from_cache"])
            self.assertEqual(info2["remote_version"], "9.1.0")
            self.assertTrue(info2["update_available"])
            self.assertEqual(len(calls), 2)

            # 3. --force bypasses cache; up-to-date --quiet produces empty output
            def upto_date_getter(url: str, timeout: float, ua: str):
                calls.append(url)
                return csu.read_skill_version() + "\n", None

            info3 = csu.check_for_skill_update(cache_path=cache, force=True, now_ts=1000.0 + 7200, http_getter=upto_date_getter)
            self.assertFalse(info3["from_cache"])
            self.assertFalse(info3["update_available"])
            self.assertEqual(csu.format_update_notice(info3, quiet=True), "")

            # 4. Offline error uses 30m negative cache and stays silent under --quiet
            err_cache = t / ".err-cache.json"
            err_calls: List[str] = []

            def offline_getter(url: str, timeout: float, ua: str):
                err_calls.append(url)
                return None, "network_disabled"

            e1 = csu.check_for_skill_update(cache_path=err_cache, now_ts=5000.0, http_getter=offline_getter)
            self.assertFalse(e1["update_available"])
            self.assertIsNotNone(e1["error"])
            self.assertEqual(csu.format_update_notice(e1, quiet=True), "")
            n_first = len(err_calls)
            e2 = csu.check_for_skill_update(cache_path=err_cache, now_ts=5000.0 + 600, http_getter=offline_getter)
            self.assertTrue(e2["from_cache"])
            self.assertEqual(len(err_calls), n_first)

            # 5. PIXOZY_SKILLS_NO_UPDATE_CHECK=1 skips cleanly without network
            with mock.patch.dict(os.environ, {"PIXOZY_SKILLS_NO_UPDATE_CHECK": "1"}):
                sk_info = csu.check_for_skill_update(cache_path=t / "unused.json", http_getter=fake_getter)
                self.assertTrue(sk_info["skipped"])
                self.assertFalse((t / "unused.json").exists())

            # 6. Symlink cache path is ignored safely (never written through)
            real_target = t / "real.txt"
            real_target.write_text("KEEP", encoding="utf-8")
            sym_cache = t / "sym.json"
            sym_cache.symlink_to(real_target)
            csu.check_for_skill_update(cache_path=sym_cache, now_ts=9000.0, http_getter=upto_date_getter)
            self.assertEqual(real_target.read_text(encoding="utf-8"), "KEEP")

            # 7. --check-update + --json combined with a CSV/ZIP file emits ONE valid JSON object (never 2 concatenated JSONs!)
            csv_p = t / "sample.csv"
            csv_p.write_text(
                "Handle,Title,Body (HTML),Vendor,Published,Option1 Name,Option1 Value,Variant Price,Image Src,Image Position\n"
                "mug-1,Custom Mug,<p>Nice</p>,MyBrand,FALSE,Size,11oz,19.99,https://cdn.example.com/hero.jpg,1\n",
                encoding="utf-8",
            )
            env_skip = {**os.environ, "PIXOZY_SKILLS_NO_UPDATE_CHECK": "1"}
            # Pass a tiny valid ZIP + --check-update --json (with PIXOZY_SKILLS_NO_UPDATE_CHECK=1 or cached offline; force=True uses fast env)
            p_csv = subprocess.run(
                [sys.executable, str(repo_root / "skills/pixozy-storefront-launch-qa/scripts/validate_store_csv.py"), str(csv_p), "--check-update", "--json"],
                cwd=t,
                capture_output=True,
                text=True,
                env=env_skip,
            )
            self.assertEqual(p_csv.returncode, 0, p_csv.stderr)
            parsed_csv = json.loads(p_csv.stdout)
            self.assertIn("update_check", parsed_csv)
            self.assertIn("results", parsed_csv)

            from pixozy_zip_io import write_pixozy_zip
            z_p = t / "mini.zip"
            write_pixozy_zip(
                [("uploads/custom/export/info.txt", json.dumps({"name": "Mug", "width": 800, "high": 800, "templates": [{"id": 1, "layers": []}]}).encode())],
                z_p,
            )
            p_diag = subprocess.run(
                [sys.executable, str(repo_root / "skills/pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py"), str(z_p), "--check-update", "--json"],
                cwd=t,
                capture_output=True,
                text=True,
                env=env_skip,
            )
            self.assertIn(p_diag.returncode, (0, 1), p_diag.stderr)
            parsed_diag = json.loads(p_diag.stdout)
            self.assertIn("update_check", parsed_diag)
            self.assertIn("summary", parsed_diag)


if __name__ == "__main__":
    unittest.main()
