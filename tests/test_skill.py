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
                                    "base_text": {"renderToCanvas": not prod_mismatch, "previewShow": True},
                                    "individuation_text": {"title": "Name", "option": 1, "requiredOn": True, "defaultValue": "ERIC & TINA"},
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

        self.assertEqual(launch_ver(), "2.0.0")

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


if __name__ == "__main__":
    unittest.main()
