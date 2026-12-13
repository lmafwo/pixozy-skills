#!/usr/bin/env python3
"""
Standalone Pixozy POD Model ZIP Contract Validator (zero external dependencies).

Validates a Pixozy customization model ZIP (`uploads/custom/export/info.txt` + assets)
before importing into Pixozy Admin (Shopify / Shopline / Shoplazza).

Usage:
    python3 validate_pixozy_zip.py path/to/model.zip [more.zip ...]
"""

import datetime
import json
import math
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX68_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WIN_DRIVE_RE = re.compile(r"^[a-zA-Z]:")

VALID_ACRYLIC_PRESETS = {"warmLed", "coolLed", "noLight", "mountedWarmLed"}
VALID_HIGHLIGHT_ICONS = {"heart", "circle", "rect", "custom", "customImage"}
VALID_CONTAIN_ALIGNS = {
    "center",
    "bottom-center",
    "bottom-left",
    "bottom-right",
    "left-center",
    "right-center",
}
VALID_CONTOUR_FITS = {"fill", "cover", "contain"}
VALID_ORDERED_STEPS = {
    ("generate",),
    ("crop", "generate"),
    ("generate", "crop"),
    ("generate", "remove-background"),
}
ALLOWED_ORDERED_KEYS = {
    "order",
    "prompt",
    "referenceImage",
    "removeSolidBlackBackdrop",
    "trimTransparentBounds",
}
FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}
VALID_SFNT_FLAVORS = {b"\x00\x01\x00\x00", b"OTTO", b"true", b"typ1"}


def is_finite_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _validate_sfnt_at(data: bytes, base_offset: int = 0) -> Optional[str]:
    """Validate TrueType / OpenType SFNT table directory and head.unitsPerEm."""
    if base_offset + 12 > len(data):
        return "truncated SFNT header"
    flavor = data[base_offset : base_offset + 4]
    if flavor not in VALID_SFNT_FLAVORS:
        return f"unsupported SFNT flavor {flavor!r}"
    num_tables = struct.unpack_from(">H", data, base_offset + 4)[0]
    if num_tables == 0 or num_tables > 512:
        return f"invalid SFNT numTables={num_tables}"
    dir_end = base_offset + 12 + num_tables * 16
    if dir_end > len(data):
        return "truncated SFNT table directory"

    tables: Dict[bytes, Tuple[int, int]] = {}
    for i in range(num_tables):
        rec_off = base_offset + 12 + i * 16
        tag, _chk, off, length = struct.unpack_from(">4sIII", data, rec_off)
        if length == 0 or off + length > len(data):
            return f"SFNT table {tag!r} has out-of-bounds offset/length ({off}+{length} > {len(data)})"
        tables[tag] = (off, length)

    for req_tag, min_len in ((b"head", 54), (b"hhea", 36), (b"maxp", 6), (b"name", 6), (b"cmap", 4)):
        if req_tag not in tables:
            return f"missing required SFNT table {req_tag.decode('ascii')}"
        if tables[req_tag][1] < min_len:
            return f"SFNT table {req_tag.decode('ascii')} too short ({tables[req_tag][1]} < {min_len})"

    if flavor == b"OTTO":
        if b"CFF " not in tables and b"CFF2" not in tables:
            return "OpenType CFF font missing CFF/CFF2 table"
    else:
        if b"glyf" not in tables and b"CFF " not in tables and b"CFF2" not in tables:
            return "TrueType font missing glyf/CFF table"

    head_off = tables[b"head"][0]
    magic = struct.unpack_from(">I", data, head_off + 12)[0]
    if magic != 0x5F0F3CF5:
        return f"invalid SFNT head.magicNumber (0x{magic:08x})"
    units_per_em = struct.unpack_from(">H", data, head_off + 18)[0]
    if units_per_em < 16 or units_per_em > 16384:
        return f"invalid SFNT head.unitsPerEm ({units_per_em})"
    return None


def validate_font_bytes(data: bytes) -> Optional[str]:
    """Validate TTF / OTF / TTC / WOFF / WOFF2 binary font structure (matches fontkit requirements)."""
    if len(data) < 12:
        return "file too short (< 12 bytes)"
    sig = data[:4]

    if sig in VALID_SFNT_FLAVORS:
        return _validate_sfnt_at(data, 0)

    if sig == b"ttcf":
        if len(data) < 16:
            return "truncated TTC header"
        num_fonts = struct.unpack_from(">I", data, 8)[0]
        if num_fonts == 0 or 12 + num_fonts * 4 > len(data):
            return f"invalid TTC numFonts={num_fonts}"
        first_off = struct.unpack_from(">I", data, 12)[0]
        return _validate_sfnt_at(data, first_off)

    if sig == b"wOFF":
        if len(data) < 44:
            return "truncated WOFF header"
        flavor = data[4:8]
        length, num_tables, _res, total_sfnt = struct.unpack_from(">IHHI", data, 8)
        if flavor not in VALID_SFNT_FLAVORS:
            return f"unsupported WOFF flavor {flavor!r}"
        if length > len(data) or num_tables == 0 or total_sfnt < 12:
            return "invalid WOFF header dimensions"
        if 44 + num_tables * 20 > len(data):
            return "truncated WOFF table directory"
        head_data = None
        tags: Set[bytes] = set()
        for i in range(num_tables):
            tag, off, comp_len, orig_len, _chk = struct.unpack_from(">4sIIII", data, 44 + i * 20)
            if comp_len == 0 or off + comp_len > len(data) or comp_len > orig_len:
                return f"WOFF table {tag!r} out of bounds"
            tags.add(tag)
            if tag == b"head":
                raw = data[off : off + comp_len]
                try:
                    head_data = zlib.decompress(raw) if comp_len < orig_len else raw
                except zlib.error:
                    return "corrupt zlib stream in WOFF head table"
        for req in (b"head", b"hhea", b"maxp", b"name", b"cmap"):
            if req not in tags:
                return f"WOFF missing required table {req.decode('ascii')}"
        if not head_data or len(head_data) < 54:
            return "WOFF head table too short"
        magic = struct.unpack_from(">I", head_data, 12)[0]
        units_per_em = struct.unpack_from(">H", head_data, 18)[0]
        if magic != 0x5F0F3CF5 or units_per_em < 16 or units_per_em > 16384:
            return "invalid WOFF head magicNumber or unitsPerEm"
        return None

    if sig == b"wOF2":
        if len(data) < 48:
            return "truncated WOFF2 header"
        flavor = data[4:8]
        length, num_tables, _res, total_sfnt, total_comp = struct.unpack_from(">IHHII", data, 8)
        if flavor not in VALID_SFNT_FLAVORS:
            return f"unsupported WOFF2 flavor {flavor!r}"
        if length != len(data) or num_tables == 0 or total_sfnt < 12 or total_comp == 0 or 48 + total_comp > len(data):
            return "invalid WOFF2 header sizes"
        return None

    return f"unrecognized font signature {sig!r}"


def read_image_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    """Read PNG, JPEG, GIF, or WebP pixel dimensions using Python stdlib only."""
    # PNG
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])

    # GIF
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", data[6:10])

    # WebP (RIFF....WEBP)
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return (w, h)
        if chunk == b"VP8 " and len(data) >= 30:
            w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return (w, h)
        if chunk == b"VP8L" and len(data) >= 25:
            bits = struct.unpack("<I", data[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return (w, h)

    # JPEG
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i + 9 < n:
            if data[i] != 0xFF:
                i += 1
                continue
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if seg_len < 2:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                    return (w, h)
                break
            i += seg_len
    return None


def collect_upload_refs(obj: Any, refs: Set[str]):
    if isinstance(obj, str):
        if obj.startswith("/uploads/") or obj.startswith("uploads/"):
            refs.add(obj.lstrip("/").lower())
    elif isinstance(obj, list):
        for item in obj:
            collect_upload_refs(item, refs)
    elif isinstance(obj, dict):
        for v in obj.values():
            collect_upload_refs(v, refs)


def check_range(val: Any, lo: float, hi: float, label: str, errors: List[str]):
    if val is None:
        return
    if not is_finite_num(val) or val < lo or val > hi:
        errors.append(f"{label} must be a number in [{lo}, {hi}] (got {val!r})")


def validate_template(
    tpl: Any,
    t_idx: int,
    total_templates: int,
    errors: List[str],
    warnings: List[str],
) -> Tuple[List[str], List[str], int]:
    prefix = f"Template[{t_idx}] " if total_templates > 1 else ""
    if not isinstance(tpl, dict):
        errors.append(f"{prefix}must be an object")
        return [], [], 0

    layers = tpl.get("layers")
    if not isinstance(layers, list) or not layers:
        errors.append(f"{prefix}layers must be a non-empty array")
        return [], [], 0

    # Build lookup maps & verify unique layer IDs within this template
    option_items_by_layer: Dict[int, Set[int]] = {}
    layer_ids: Set[int] = set()
    layer_id_strs: Set[str] = set()
    for l in layers:
        lid = l.get("id")
        if not isinstance(lid, int):
            errors.append(f"{prefix}Layer missing integer id: {l.get('title', '<untitled>')}")
        else:
            if lid in layer_ids:
                errors.append(f"{prefix}Duplicate layer id: {lid}")
            layer_ids.add(lid)
            layer_id_strs.add(str(lid))
            if "layer_id" in l and l["layer_id"] != lid:
                warnings.append(f"{prefix}Layer {lid} ({l.get('title', '')}): layer_id ({l['layer_id']}) differs from id ({lid})")
        if l.get("type") == "option":
            bo = (l.get("property") or {}).get("base_option") or {}
            apidata = (bo.get("category") or {}).get("apidata") or []
            seen_opt_ids: Set[int] = set()
            for item in apidata:
                oid = item.get("id")
                if isinstance(oid, int):
                    if oid in seen_opt_ids:
                        errors.append(f"{prefix}Layer {lid}: duplicate option item id {oid} in category.apidata")
                    seen_opt_ids.add(oid)
            option_items_by_layer[lid] = seen_opt_ids

    # Check index_layer z-order consistency
    idx_layers = [l.get("index_layer") for l in layers if isinstance(l.get("index_layer"), int)]
    if len(idx_layers) == len(layers):
        if idx_layers != sorted(idx_layers, reverse=True):
            warnings.append(
                f"{prefix}layers index_layer values {idx_layers} are not strictly descending "
                "(Pixozy convention: array index 0 = topmost highest index_layer, last = bottommost index_layer 1)"
            )

    preview_only_layers: List[str] = []
    production_layers: List[str] = []

    for l in layers:
        lid = l.get("id")
        ltype = l.get("type")
        title = l.get("title", "")
        loc = f"{prefix}Layer {lid} ({title})"
        tools = l.get("tools") or {}
        prop = l.get("property") or {}

        # Track preview vs production isolation
        if ltype == "image":
            inv = prop.get("individuation_image") or {}
            if inv.get("renderToCanvas", True) is False:
                preview_only_layers.append(f"{lid}:{title}")
            else:
                production_layers.append(f"{lid}:{title}")
        elif ltype in ("text", "paragraph"):
            bt = prop.get("base_text") or prop.get("base_paragraph") or {}
            if bt.get("renderToCanvas", True) is False:
                preview_only_layers.append(f"{lid}:{title}")
            else:
                production_layers.append(f"{lid}:{title}")
        elif ltype not in ("option", "product"):
            production_layers.append(f"{lid}:{title}")

        # a. Curved text (ellipseArc) checks
        if "ellipseArc" in tools:
            arc = tools["ellipseArc"]
            if tools.get("curveEnable") is not True:
                errors.append(f"{loc}: tools.ellipseArc requires tools.curveEnable = true")
            if not isinstance(arc, dict):
                errors.append(f"{loc}: ellipseArc must be an object")
            else:
                rx, ry, sw = arc.get("radiusX", 0), arc.get("radiusY", 0), arc.get("sweepAngle", 0)
                if not (is_finite_num(rx) and is_finite_num(ry) and is_finite_num(sw)) or rx <= 0 or ry <= 0 or sw == 0 or abs(sw) > 360:
                    errors.append(f"{loc}: ellipseArc needs positive radii and 0 < |sweepAngle| <= 360")
            if tools.get("effects"):
                errors.append(f"{loc}: ellipseArc cannot be combined with tools.effects")

        # b. fillGradient checks
        if "fillGradient" in tools and tools["fillGradient"] is not None:
            fg = tools["fillGradient"]
            if not isinstance(fg, dict) or fg.get("type") != "linear" or fg.get("units") != "percentage":
                errors.append(f"{loc}: fillGradient requires type='linear' and units='percentage'")
            else:
                for k in ("x1", "y1", "x2", "y2"):
                    check_range(fg.get(k), 0, 1, f"{loc} fillGradient.{k}", errors)
                if fg.get("x1") == fg.get("x2") and fg.get("y1") == fg.get("y2"):
                    errors.append(f"{loc}: fillGradient start and end coordinates cannot be identical")
                stops = fg.get("stops")
                if not isinstance(stops, list) or len(stops) < 2:
                    errors.append(f"{loc}: fillGradient.stops requires at least 2 stops")
                else:
                    for si, st in enumerate(stops):
                        if not isinstance(st, dict) or not isinstance(st.get("color"), str) or not HEX6_RE.match(st["color"]):
                            errors.append(f"{loc} fillGradient.stops[{si}].color must be #rrggbb")
                        check_range(st.get("offset") if isinstance(st, dict) else None, 0, 1, f"{loc} fillGradient.stops[{si}].offset", errors)
                        check_range(st.get("alpha") if isinstance(st, dict) else None, 0, 1, f"{loc} fillGradient.stops[{si}].alpha", errors)
            if ltype != "text" or tools.get("curveEnable") or "ellipseArc" in tools or tools.get("effects") or (prop.get("base_text") or {}).get("backgroundEnabled"):
                errors.append(f"{loc}: fillGradient requires ordinary single-line text without curve/effects/background")

        # c. Acrylic preset checks
        bt = prop.get("base_text") or {}
        if isinstance(bt.get("acrylicPreset"), dict):
            ac = bt["acrylicPreset"]
            if not isinstance(ac.get("enabled"), bool):
                errors.append(f"{loc}: acrylicPreset.enabled must be boolean")
            preset = ac.get("preset")
            if preset is not None and preset not in VALID_ACRYLIC_PRESETS:
                errors.append(f"{loc}: invalid acrylicPreset.preset '{preset}'")
            if ac.get("enabled"):
                if tools.get("curveEnable") or "ellipseArc" in tools:
                    errors.append(f"{loc}: acrylicPreset applies to straight text only (cannot combine with curveEnable/ellipseArc)")
                if not bt.get("backgroundEnabled"):
                    warnings.append(f"{loc}: acrylicPreset works best with base_text.backgroundEnabled = true + pattern/image fill")
            check_range(ac.get("edgeWidth"), 0.2, 8, f"{loc} acrylicPreset.edgeWidth", errors)
            check_range(ac.get("edgeOpacity"), 0, 1, f"{loc} acrylicPreset.edgeOpacity", errors)
            check_range(ac.get("glowOpacity"), 0, 1, f"{loc} acrylicPreset.glowOpacity", errors)
            check_range(ac.get("glowBlur"), 0, 32, f"{loc} acrylicPreset.glowBlur", errors)
            for col_key in ("edgeColor", "glowColor"):
                if col_key in ac and (not isinstance(ac[col_key], str) or not HEX6_RE.match(ac[col_key])):
                    errors.append(f"{loc}: acrylicPreset.{col_key} must be #rrggbb")

        # d. Fixed imageMask checks
        if "imageMask" in tools and tools["imageMask"] is not None:
            im = tools["imageMask"]
            if not isinstance(im, dict):
                errors.append(f"{loc}: tools.imageMask must be an object")
            else:
                if not isinstance(im.get("url"), str) or not im["url"].strip():
                    errors.append(f"{loc}: tools.imageMask.url must be a non-empty string")
                for k in ("x", "y", "width", "height"):
                    if not is_finite_num(im.get(k)):
                        errors.append(f"{loc}: tools.imageMask.{k} must be a finite number")
                if is_finite_num(im.get("width")) and im["width"] <= 0:
                    errors.append(f"{loc}: tools.imageMask.width must be > 0")
                if is_finite_num(im.get("height")) and im["height"] <= 0:
                    errors.append(f"{loc}: tools.imageMask.height must be > 0")

        # e. Image contour border checks
        if "imageContourBorder" in tools and tools["imageContourBorder"] is not None:
            cb = tools["imageContourBorder"]
            if not isinstance(cb, dict) or cb.get("algorithm") != "teeinblue-alpha-v1":
                errors.append(f"{loc}: imageContourBorder.algorithm must be 'teeinblue-alpha-v1'")
            else:
                if not is_finite_num(cb.get("size")) or cb["size"] <= 0:
                    errors.append(f"{loc}: imageContourBorder.size must be > 0")
                if not isinstance(cb.get("color"), str) or not HEX68_RE.match(cb["color"]):
                    errors.append(f"{loc}: imageContourBorder.color must be #rrggbb or #rrggbbaa")
                if not isinstance(cb.get("line"), bool):
                    errors.append(f"{loc}: imageContourBorder.line must be boolean")
                if cb.get("fit") not in VALID_CONTOUR_FITS:
                    errors.append(f"{loc}: imageContourBorder.fit must be one of {sorted(VALID_CONTOUR_FITS)}")
            if (prop.get("individuation_image") or {}).get("option") == 3:
                errors.append(f"{loc}: imageContourBorder cannot be placed directly on an upload layer (option: 3)")

        # f. ImageUpload containAlign & orderedProcessing checks
        iu = prop.get("imageUpload") or {}
        if "initialFit" in iu and iu["initialFit"] not in ("cover", "contain"):
            errors.append(f"{loc}: imageUpload.initialFit must be 'cover' or 'contain'")
        if iu.get("containAlign") is not None and iu.get("containAlign") != "":
            if iu["containAlign"] not in VALID_CONTAIN_ALIGNS:
                errors.append(
                    f"{loc}: unsupported imageUpload.containAlign '{iu['containAlign']}' "
                    f"(valid: {sorted(VALID_CONTAIN_ALIGNS)})"
                )
            if iu.get("initialFit") != "contain":
                errors.append(f"{loc}: imageUpload.containAlign requires initialFit='contain'")

        if "orderedProcessing" in iu and iu["orderedProcessing"] is not None:
            op = iu["orderedProcessing"]
            if not isinstance(op, dict):
                errors.append(f"{loc}: orderedProcessing must be an object")
            else:
                unknown_keys = sorted(set(op.keys()) - ALLOWED_ORDERED_KEYS)
                if unknown_keys:
                    errors.append(f"{loc}: orderedProcessing contains unsupported keys: {unknown_keys}")
                order = tuple(op.get("order") or [])
                if order not in VALID_ORDERED_STEPS:
                    errors.append(f"{loc}: orderedProcessing.order {list(order)} is invalid")
                if not isinstance(op.get("prompt"), str) or not op["prompt"].strip():
                    errors.append(f"{loc}: orderedProcessing.prompt must be non-empty")
                if "referenceImage" in op and op["referenceImage"] is not None and not isinstance(op["referenceImage"], str):
                    errors.append(f"{loc}: orderedProcessing.referenceImage must be a string")

                upload_type = iu.get("type")
                has_crop_step = "crop" in order
                if upload_type == 3:
                    errors.append(f"{loc}: orderedProcessing cannot combine with imageUpload.type=3 (reposition); use type=2 for crop steps or type=1 otherwise")
                elif has_crop_step and upload_type != 2:
                    errors.append(f"{loc}: orderedProcessing with 'crop' step requires imageUpload.type=2 (got {upload_type!r})")
                elif not has_crop_step and upload_type == 2:
                    errors.append(f"{loc}: orderedProcessing without 'crop' step must use imageUpload.type=1 (not type=2)")

                if isinstance(iu.get("aiProcessing"), dict) and iu["aiProcessing"].get("enabled") is True:
                    errors.append(f"{loc}: orderedProcessing cannot combine with aiProcessing.enabled=true")

                # Reject orderedProcessing + non-empty imageEffectSet / effectSet imageEffects
                for eff_key in ("imageEffectSet", "effectSet"):
                    eff_obj = iu.get(eff_key)
                    if isinstance(eff_obj, dict) and isinstance(eff_obj.get("imageEffects"), list) and len(eff_obj["imageEffects"]) > 0:
                        errors.append(f"{loc}: orderedProcessing cannot combine with {eff_key}.imageEffects")

                # Strict boolean-true rules (matching Pixozy readOrderedImageProcessing)
                if "removeSolidBlackBackdrop" in op:
                    if op["removeSolidBlackBackdrop"] is not True:
                        errors.append(f"{loc}: orderedProcessing.removeSolidBlackBackdrop must be omitted or strictly true (got {op['removeSolidBlackBackdrop']!r})")
                    elif not order or order[0] != "crop":
                        errors.append(f"{loc}: removeSolidBlackBackdrop requires order ['crop', 'generate']")

                if "trimTransparentBounds" in op:
                    if op["trimTransparentBounds"] is not True:
                        errors.append(f"{loc}: orderedProcessing.trimTransparentBounds must be omitted or strictly true (got {op['trimTransparentBounds']!r})")
                    elif op.get("removeSolidBlackBackdrop") is not True or iu.get("initialFit") != "contain" or iu.get("containAlign") not in VALID_CONTAIN_ALIGNS:
                        errors.append(
                            f"{loc}: trimTransparentBounds requires removeSolidBlackBackdrop=true, "
                            f"initialFit='contain', and valid containAlign"
                        )

        # g. Shared layer (anotherLayer) & ai_preview reference checks
        al = prop.get("anotherLayer")
        if isinstance(al, dict) and al.get("layer") is not None:
            ref_id = str(al["layer"])
            if ref_id not in layer_id_strs:
                errors.append(f"{loc}: anotherLayer.layer '{ref_id}' does not match any layer id")

        aip = prop.get("ai_preview")
        if isinstance(aip, dict) and isinstance(aip.get("referenceInputs"), list):
            for ri, ref in enumerate(aip["referenceInputs"]):
                ref_id = str(ref.get("layerId", "")) if isinstance(ref, dict) else ""
                if ref_id not in layer_id_strs:
                    errors.append(f"{loc}: ai_preview.referenceInputs[{ri}].layerId '{ref_id}' does not match any layer id")

        # h. Option, additional fees & multi-select quantity checks
        if ltype == "option":
            bo = prop.get("base_option") or {}
            apidata = (bo.get("category") or {}).get("apidata") or []
            valid_ids = {item["id"] for item in apidata if isinstance(item.get("id"), int)}
            if bo.get("priceOn") is True:
                pval = (bo.get("price") or {}).get("value")
                if not isinstance(pval, list) or not pval:
                    errors.append(f"{loc}: priceOn=true requires base_option.price.value array")
                else:
                    for entry in pval:
                        oid = entry.get("id")
                        price = entry.get("price")
                        if oid not in valid_ids:
                            errors.append(f"{loc}: price.value references unknown option id {oid}")
                        if not is_finite_num(price) or price < 0:
                            errors.append(f"{loc}: invalid fee price {price!r} for option id {oid}")
            if bo.get("multiple") is True:
                if (bo.get("category") or {}).get("valueDefault") is not None:
                    warnings.append(f"{loc}: multiple=true should use category.valueDefaultIds (array) instead of valueDefault")
                mn, mx = bo.get("minSelections"), bo.get("maxSelections")
                if is_finite_num(mn) and is_finite_num(mx) and mn > mx:
                    errors.append(f"{loc}: minSelections ({mn}) > maxSelections ({mx})")
            qty = bo.get("quantity")
            if isinstance(qty, dict):
                qids = qty.get("optionIds") or []
                for qid in qids:
                    if qid not in valid_ids:
                        errors.append(f"{loc}: quantity.optionIds references unknown option id {qid}")
                qmn, qmx = qty.get("minTotal"), qty.get("maxTotal")
                if is_finite_num(qmn) and is_finite_num(qmx) and qmn > qmx:
                    errors.append(f"{loc}: quantity.minTotal ({qmn}) > maxTotal ({qmx})")

        # i. Calendar checks
        if ltype == "calendar":
            cal = prop.get("calendar") or {}
            icon = cal.get("highlightIcon")
            if icon is not None and icon not in VALID_HIGHLIGHT_ICONS:
                errors.append(f"{loc}: invalid calendar.highlightIcon '{icon}'")
            sdate = cal.get("selectedDate")
            if isinstance(sdate, str) and sdate:
                if not ISO_DATE_RE.match(sdate):
                    errors.append(f"{loc}: calendar.selectedDate '{sdate}' must be YYYY-MM-DD")
                else:
                    try:
                        datetime.date.fromisoformat(sdate)
                    except ValueError:
                        errors.append(f"{loc}: calendar.selectedDate '{sdate}' is not a valid calendar date")

        # j. Condition references
        cond = prop.get("condition")
        if isinstance(cond, dict):
            cond_opts = (cond.get("layers") or {}).get("options") or []
            for c in cond_opts:
                watch = c.get("watch_option")
                desired = c.get("desired_value") or []
                if watch not in layer_ids:
                    errors.append(f"{loc}: condition watch_option {watch} does not match any layer id")
                elif watch in option_items_by_layer:
                    for dv in desired:
                        if dv not in option_items_by_layer[watch]:
                            errors.append(f"{loc}: condition desired_value {dv} not found in option layer {watch}")

    if not production_layers:
        errors.append(f"{prefix}No printable production layers found (all layers have renderToCanvas=false)!")

    return preview_only_layers, production_layers, len(layers)


def validate_zip(zip_path: Path) -> Tuple[List[str], List[str], Dict[str, Any]]:
    errors: List[str] = []
    warnings: List[str] = []
    summary: Dict[str, Any] = {}

    if not zip_path.is_file():
        return [f"File not found: {zip_path}"], warnings, summary

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as e:
        return [f"Invalid ZIP archive: {e}"], warnings, summary

    with zf:
        infos = zf.infolist()
        entries_lower: Dict[str, zipfile.ZipInfo] = {}
        seen_all_paths: Dict[str, str] = {}

        for info in infos:
            raw_name = info.filename
            if "\\" in raw_name:
                errors.append(f"ZIP entry uses Windows backslash path: {raw_name}")
            norm_with_slash = raw_name.replace("\\", "/")
            if norm_with_slash.startswith("/") or WIN_DRIVE_RE.match(norm_with_slash) or ".." in norm_with_slash.split("/"):
                errors.append(f"Unsafe ZIP entry path (absolute, drive, or traversal): {raw_name}")

            norm_key = norm_with_slash.lower()
            if norm_key in seen_all_paths:
                errors.append(
                    f"Duplicate ZIP entry path (case-insensitive collision): '{raw_name}' conflicts with '{seen_all_paths[norm_key]}'"
                )
            else:
                seen_all_paths[norm_key] = raw_name

            norm = norm_with_slash.lstrip("/")
            if norm.endswith("/"):
                continue
            if info.flag_bits & 0x1:
                warnings.append(f"ZIP entry is encrypted: {norm} (standard unencrypted ZIP is recommended)")
            entries_lower[norm.lower()] = info

        info_key = None
        if "uploads/custom/export/info.txt" in entries_lower:
            info_key = "uploads/custom/export/info.txt"
        else:
            for k in entries_lower:
                if k.endswith("/info.txt") or k.endswith(".json"):
                    info_key = k
                    break

        if not info_key:
            return errors + ["Missing required manifest: uploads/custom/export/info.txt"], warnings, summary

        try:
            raw_bytes = zf.read(entries_lower[info_key])
            data = json.loads(raw_bytes.decode("utf-8-sig"))
        except Exception as e:
            return errors + [f"Failed to parse {info_key} as JSON: {e}"], warnings, summary

        summary["name"] = data.get("name", "<unnamed>")
        summary["canvas"] = f"{data.get('width')}x{data.get('high')}"
        summary["files_in_zip"] = len(entries_lower)

        # 1. Check canvas dimensions
        for dim in ("width", "high"):
            val = data.get(dim)
            if not is_finite_num(val) or val <= 0:
                errors.append(f"Top-level '{dim}' must be a positive number (got {val!r})")

        # 2. Check all /uploads/... references exist in ZIP + validate font structures + warn on orphans
        refs: Set[str] = set()
        collect_upload_refs(data, refs)
        missing_refs = sorted(r for r in refs if r not in entries_lower)
        for m in missing_refs:
            errors.append(f"Referenced asset missing from ZIP: /{m}")
        summary["referenced_assets"] = len(refs)

        for entry_key, zinfo in entries_lower.items():
            ext = Path(entry_key).suffix.lower()
            if ext in FONT_EXTENSIONS:
                fbytes = zf.read(zinfo)
                font_err = validate_font_bytes(fbytes)
                if font_err:
                    errors.append(f"Invalid or corrupt font file /{entry_key}: {font_err}")
            if entry_key != info_key and entry_key not in refs:
                warnings.append(f"Unreferenced file in ZIP (unused bloat): /{entry_key}")

        # 3. Validate imported_previews 1:1 natural pixel dimension rule
        plan_cfg = data.get("plan_config") or {}
        imp = plan_cfg.get("imported_previews")
        if isinstance(imp, dict) and isinstance(imp.get("images"), list):
            for idx, img in enumerate(imp["images"]):
                url = str(img.get("image_url", "")).lstrip("/").lower()
                decl_w = img.get("width")
                decl_h = img.get("height")
                if url in entries_lower:
                    dims = read_image_dimensions(zf.read(entries_lower[url]))
                    if dims:
                        nat_w, nat_h = dims
                        if decl_w != nat_w or decl_h != nat_h:
                            errors.append(
                                f"imported_previews.images[{idx}] declared {decl_w}x{decl_h} != natural image size {nat_w}x{nat_h} "
                                f"(/{url}). This causes zoomed/cropped previews in Pixozy Admin!"
                            )
                        for li, pl in enumerate(img.get("layers") or []):
                            if pl.get("type") == "print" and isinstance(pl.get("rect"), dict):
                                rw = pl["rect"].get("width")
                                rh = pl["rect"].get("height")
                                if is_finite_num(rw) and is_finite_num(rh):
                                    if rw <= 0 or rh <= 0:
                                        errors.append(f"imported_previews.images[{idx}].layers[{li}].rect width/height must be > 0")
                                    elif rw > nat_w * 1.01 or rh > nat_h * 1.01:
                                        errors.append(
                                            f"imported_previews.images[{idx}].layers[{li}].rect ({rw}x{rh}) exceeds "
                                            f"natural image size ({nat_w}x{nat_h}) — will cause zoom clipping!"
                                        )
                else:
                    if url.startswith("uploads/"):
                        errors.append(f"imported_previews.images[{idx}].image_url not in ZIP: /{url}")
        else:
            warnings.append("No plan_config.imported_previews defined; Pixozy Admin will show production-only preview")

        # 4. Validate ALL templates independently
        templates = data.get("templates")
        if not isinstance(templates, list) or not templates:
            errors.append("templates must be a non-empty array")
            return errors, warnings, summary

        summary["template_count"] = len(templates)
        all_preview_only: List[str] = []
        all_production: List[str] = []
        total_layers = 0

        for t_idx, tpl in enumerate(templates):
            prev_only, prod_only, lcount = validate_template(tpl, t_idx, len(templates), errors, warnings)
            all_preview_only.extend(prev_only)
            all_production.extend(prod_only)
            total_layers += lcount

        summary["layer_count"] = total_layers
        summary["preview_only_layers"] = all_preview_only
        summary["production_layers"] = all_production

    return errors, warnings, summary


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 validate_pixozy_zip.py <model.zip> [more.zip ...]")
        sys.exit(2)

    exit_code = 0
    for arg in sys.argv[1:]:
        zp = Path(arg)
        errors, warnings, summary = validate_zip(zp)
        print(f"\n=== Pixozy ZIP Validation: {zp.name} ===")
        if summary:
            print(f"  Name:       {summary.get('name')}")
            print(
                f"  Canvas:     {summary.get('canvas')} | Templates: {summary.get('template_count', 0)} | "
                f"ZIP entries: {summary.get('files_in_zip')} | Referenced assets: {summary.get('referenced_assets')}"
            )
            print(
                f"  Layers:     {summary.get('layer_count')} total "
                f"({len(summary.get('preview_only_layers', []))} preview-only, {len(summary.get('production_layers', []))} production)"
            )
            if summary.get("preview_only_layers"):
                print(f"  PreviewOnly: {', '.join(summary['preview_only_layers'])}")
        for w in warnings:
            print(f"  [WARN]  {w}")
        for e in errors:
            print(f"  [ERROR] {e}")
        if errors:
            print(f"  RESULT: FAIL ({len(errors)} error(s))")
            exit_code = 1
        else:
            print(f"  RESULT: PASS (0 errors, {len(warnings)} warning(s))")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
