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
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX68_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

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
FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}


def is_finite_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_valid_font_bytes(data: bytes) -> bool:
    """Validate TTF / OTF / WOFF / WOFF2 magic header (matches Pixozy assertArtworkImportFont)."""
    if len(data) < 12:
        return False
    sig = data[:4]
    return sig in (
        b"\x00\x01\x00\x00",  # TrueType
        b"OTTO",              # OpenType CFF
        b"true",              # Apple TrueType
        b"typ1",              # PostScript Type 1 sfnt
        b"ttcf",              # TrueType Collection
        b"wOFF",              # WOFF
        b"wOF2",              # WOFF2
    )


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
        for info in infos:
            raw_name = info.filename
            if "\\" in raw_name:
                errors.append(f"ZIP entry uses Windows backslash path: {raw_name}")
            if raw_name.startswith("/") or ".." in raw_name.replace("\\", "/").split("/"):
                errors.append(f"Unsafe ZIP entry path (absolute or traversal): {raw_name}")
            norm = raw_name.replace("\\", "/").lstrip("/")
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

        # 2. Check all /uploads/... references exist in ZIP + validate font headers + warn on orphans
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
                if not is_valid_font_bytes(fbytes):
                    errors.append(f"Invalid or corrupt font file header: /{entry_key}")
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

        # 4. Validate templates & layers
        templates = data.get("templates")
        if not isinstance(templates, list) or not templates:
            errors.append("templates must be a non-empty array")
            return errors, warnings, summary

        layers = templates[0].get("layers")
        if not isinstance(layers, list) or not layers:
            errors.append("templates[0].layers must be a non-empty array")
            return errors, warnings, summary

        summary["layer_count"] = len(layers)

        # Build lookup maps & verify unique layer IDs
        option_items_by_layer: Dict[int, Set[int]] = {}
        layer_ids: Set[int] = set()
        layer_id_strs: Set[str] = set()
        for l in layers:
            lid = l.get("id")
            if not isinstance(lid, int):
                errors.append(f"Layer missing integer id: {l.get('title', '<untitled>')}")
            else:
                if lid in layer_ids:
                    errors.append(f"Duplicate layer id: {lid}")
                layer_ids.add(lid)
                layer_id_strs.add(str(lid))
                if "layer_id" in l and l["layer_id"] != lid:
                    warnings.append(f"Layer {lid} ({l.get('title', '')}): layer_id ({l['layer_id']}) differs from id ({lid})")
            if l.get("type") == "option":
                bo = (l.get("property") or {}).get("base_option") or {}
                apidata = (bo.get("category") or {}).get("apidata") or []
                seen_opt_ids: Set[int] = set()
                for item in apidata:
                    oid = item.get("id")
                    if isinstance(oid, int):
                        if oid in seen_opt_ids:
                            errors.append(f"Layer {lid}: duplicate option item id {oid} in category.apidata")
                        seen_opt_ids.add(oid)
                option_items_by_layer[lid] = seen_opt_ids

        # Check index_layer z-order consistency
        idx_layers = [l.get("index_layer") for l in layers if isinstance(l.get("index_layer"), int)]
        if len(idx_layers) == len(layers):
            if idx_layers != sorted(idx_layers, reverse=True):
                warnings.append(
                    f"templates[0].layers index_layer values {idx_layers} are not strictly descending "
                    "(Pixozy convention: array index 0 = topmost highest index_layer, last = bottommost index_layer 1)"
                )

        preview_only_layers: List[str] = []
        production_layers: List[str] = []

        for l in layers:
            lid = l.get("id")
            ltype = l.get("type")
            title = l.get("title", "")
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

            # 4a. Curved text (ellipseArc) checks
            if "ellipseArc" in tools:
                arc = tools["ellipseArc"]
                if tools.get("curveEnable") is not True:
                    errors.append(f"Layer {lid} ({title}): tools.ellipseArc requires tools.curveEnable = true")
                if not isinstance(arc, dict):
                    errors.append(f"Layer {lid} ({title}): ellipseArc must be an object")
                else:
                    rx, ry, sw = arc.get("radiusX", 0), arc.get("radiusY", 0), arc.get("sweepAngle", 0)
                    if not (is_finite_num(rx) and is_finite_num(ry) and is_finite_num(sw)) or rx <= 0 or ry <= 0 or sw == 0 or abs(sw) > 360:
                        errors.append(f"Layer {lid} ({title}): ellipseArc needs positive radii and 0 < |sweepAngle| <= 360")
                if tools.get("effects"):
                    errors.append(f"Layer {lid} ({title}): ellipseArc cannot be combined with tools.effects")

            # 4b. fillGradient checks
            if "fillGradient" in tools and tools["fillGradient"] is not None:
                fg = tools["fillGradient"]
                if not isinstance(fg, dict) or fg.get("type") != "linear" or fg.get("units") != "percentage":
                    errors.append(f"Layer {lid} ({title}): fillGradient requires type='linear' and units='percentage'")
                else:
                    for k in ("x1", "y1", "x2", "y2"):
                        check_range(fg.get(k), 0, 1, f"Layer {lid} fillGradient.{k}", errors)
                    if fg.get("x1") == fg.get("x2") and fg.get("y1") == fg.get("y2"):
                        errors.append(f"Layer {lid} ({title}): fillGradient start and end coordinates cannot be identical")
                    stops = fg.get("stops")
                    if not isinstance(stops, list) or len(stops) < 2:
                        errors.append(f"Layer {lid} ({title}): fillGradient.stops requires at least 2 stops")
                    else:
                        for si, st in enumerate(stops):
                            if not isinstance(st, dict) or not isinstance(st.get("color"), str) or not HEX6_RE.match(st["color"]):
                                errors.append(f"Layer {lid} fillGradient.stops[{si}].color must be #rrggbb")
                            check_range(st.get("offset") if isinstance(st, dict) else None, 0, 1, f"Layer {lid} fillGradient.stops[{si}].offset", errors)
                            check_range(st.get("alpha") if isinstance(st, dict) else None, 0, 1, f"Layer {lid} fillGradient.stops[{si}].alpha", errors)
                if ltype != "text" or tools.get("curveEnable") or "ellipseArc" in tools or tools.get("effects") or (prop.get("base_text") or {}).get("backgroundEnabled"):
                    errors.append(f"Layer {lid} ({title}): fillGradient requires ordinary single-line text without curve/effects/background")

            # 4c. Acrylic preset checks
            bt = prop.get("base_text") or {}
            if isinstance(bt.get("acrylicPreset"), dict):
                ac = bt["acrylicPreset"]
                if not isinstance(ac.get("enabled"), bool):
                    errors.append(f"Layer {lid} ({title}): acrylicPreset.enabled must be boolean")
                preset = ac.get("preset")
                if preset is not None and preset not in VALID_ACRYLIC_PRESETS:
                    errors.append(f"Layer {lid} ({title}): invalid acrylicPreset.preset '{preset}'")
                if ac.get("enabled"):
                    if tools.get("curveEnable") or "ellipseArc" in tools:
                        errors.append(f"Layer {lid} ({title}): acrylicPreset applies to straight text only (cannot combine with curveEnable/ellipseArc)")
                    if not bt.get("backgroundEnabled"):
                        warnings.append(f"Layer {lid} ({title}): acrylicPreset works best with base_text.backgroundEnabled = true + pattern/image fill")
                check_range(ac.get("edgeWidth"), 0.2, 8, f"Layer {lid} acrylicPreset.edgeWidth", errors)
                check_range(ac.get("edgeOpacity"), 0, 1, f"Layer {lid} acrylicPreset.edgeOpacity", errors)
                check_range(ac.get("glowOpacity"), 0, 1, f"Layer {lid} acrylicPreset.glowOpacity", errors)
                check_range(ac.get("glowBlur"), 0, 32, f"Layer {lid} acrylicPreset.glowBlur", errors)
                for col_key in ("edgeColor", "glowColor"):
                    if col_key in ac and (not isinstance(ac[col_key], str) or not HEX6_RE.match(ac[col_key])):
                        errors.append(f"Layer {lid} ({title}): acrylicPreset.{col_key} must be #rrggbb")

            # 4d. Fixed imageMask checks
            if "imageMask" in tools and tools["imageMask"] is not None:
                im = tools["imageMask"]
                if not isinstance(im, dict):
                    errors.append(f"Layer {lid} ({title}): tools.imageMask must be an object")
                else:
                    if not isinstance(im.get("url"), str) or not im["url"].strip():
                        errors.append(f"Layer {lid} ({title}): tools.imageMask.url must be a non-empty string")
                    for k in ("x", "y", "width", "height"):
                        if not is_finite_num(im.get(k)):
                            errors.append(f"Layer {lid} ({title}): tools.imageMask.{k} must be a finite number")
                    if is_finite_num(im.get("width")) and im["width"] <= 0:
                        errors.append(f"Layer {lid} ({title}): tools.imageMask.width must be > 0")
                    if is_finite_num(im.get("height")) and im["height"] <= 0:
                        errors.append(f"Layer {lid} ({title}): tools.imageMask.height must be > 0")

            # 4e. Image contour border checks
            if "imageContourBorder" in tools and tools["imageContourBorder"] is not None:
                cb = tools["imageContourBorder"]
                if not isinstance(cb, dict) or cb.get("algorithm") != "teeinblue-alpha-v1":
                    errors.append(f"Layer {lid} ({title}): imageContourBorder.algorithm must be 'teeinblue-alpha-v1'")
                else:
                    if not is_finite_num(cb.get("size")) or cb["size"] <= 0:
                        errors.append(f"Layer {lid} ({title}): imageContourBorder.size must be > 0")
                    if not isinstance(cb.get("color"), str) or not HEX68_RE.match(cb["color"]):
                        errors.append(f"Layer {lid} ({title}): imageContourBorder.color must be #rrggbb or #rrggbbaa")
                    if not isinstance(cb.get("line"), bool):
                        errors.append(f"Layer {lid} ({title}): imageContourBorder.line must be boolean")
                    if cb.get("fit") not in VALID_CONTOUR_FITS:
                        errors.append(f"Layer {lid} ({title}): imageContourBorder.fit must be one of {sorted(VALID_CONTOUR_FITS)}")
                if (prop.get("individuation_image") or {}).get("option") == 3:
                    errors.append(f"Layer {lid} ({title}): imageContourBorder cannot be placed directly on an upload layer (option: 3)")

            # 4f. ImageUpload containAlign & orderedProcessing checks
            iu = prop.get("imageUpload") or {}
            if "initialFit" in iu and iu["initialFit"] not in ("cover", "contain"):
                errors.append(f"Layer {lid} ({title}): imageUpload.initialFit must be 'cover' or 'contain'")
            if iu.get("containAlign") is not None and iu.get("containAlign") != "":
                if iu["containAlign"] not in VALID_CONTAIN_ALIGNS:
                    errors.append(
                        f"Layer {lid} ({title}): unsupported imageUpload.containAlign '{iu['containAlign']}' "
                        f"(valid: {sorted(VALID_CONTAIN_ALIGNS)})"
                    )
                if iu.get("initialFit") != "contain":
                    errors.append(f"Layer {lid} ({title}): imageUpload.containAlign requires initialFit='contain'")

            if isinstance(iu.get("orderedProcessing"), dict):
                op = iu["orderedProcessing"]
                order = tuple(op.get("order") or [])
                if order not in VALID_ORDERED_STEPS:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing.order {list(order)} is invalid")
                if not isinstance(op.get("prompt"), str) or not op["prompt"].strip():
                    errors.append(f"Layer {lid} ({title}): orderedProcessing.prompt must be non-empty")
                upload_type = iu.get("type")
                has_crop_step = "crop" in order
                if upload_type == 3:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing cannot combine with imageUpload.type=3 (reposition); use type=2 for crop steps or type=1 otherwise")
                elif has_crop_step and upload_type != 2:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing with 'crop' step requires imageUpload.type=2 (got {upload_type!r})")
                elif not has_crop_step and upload_type == 2:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing without 'crop' step must use imageUpload.type=1 (not type=2)")
                if isinstance(iu.get("aiProcessing"), dict) and iu["aiProcessing"].get("enabled") is True:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing cannot combine with aiProcessing.enabled=true")
                if op.get("removeSolidBlackBackdrop") is True and (not order or order[0] != "crop"):
                    errors.append(f"Layer {lid} ({title}): removeSolidBlackBackdrop requires order ['crop', 'generate']")
                if op.get("trimTransparentBounds") is True:
                    if op.get("removeSolidBlackBackdrop") is not True or iu.get("initialFit") != "contain" or iu.get("containAlign") not in VALID_CONTAIN_ALIGNS:
                        errors.append(
                            f"Layer {lid} ({title}): trimTransparentBounds requires removeSolidBlackBackdrop=true, "
                            f"initialFit='contain', and valid containAlign"
                        )

            # 4g. Shared layer (anotherLayer) & ai_preview reference checks
            al = prop.get("anotherLayer")
            if isinstance(al, dict) and al.get("layer") is not None:
                ref_id = str(al["layer"])
                if ref_id not in layer_id_strs:
                    errors.append(f"Layer {lid} ({title}): anotherLayer.layer '{ref_id}' does not match any layer id")

            aip = prop.get("ai_preview")
            if isinstance(aip, dict) and isinstance(aip.get("referenceInputs"), list):
                for ri, ref in enumerate(aip["referenceInputs"]):
                    ref_id = str(ref.get("layerId", "")) if isinstance(ref, dict) else ""
                    if ref_id not in layer_id_strs:
                        errors.append(f"Layer {lid} ({title}): ai_preview.referenceInputs[{ri}].layerId '{ref_id}' does not match any layer id")

            # 4h. Option, additional fees & multi-select quantity checks
            if ltype == "option":
                bo = prop.get("base_option") or {}
                apidata = (bo.get("category") or {}).get("apidata") or []
                valid_ids = {item["id"] for item in apidata if isinstance(item.get("id"), int)}
                if bo.get("priceOn") is True:
                    pval = (bo.get("price") or {}).get("value")
                    if not isinstance(pval, list) or not pval:
                        errors.append(f"Layer {lid} ({title}): priceOn=true requires base_option.price.value array")
                    else:
                        for entry in pval:
                            oid = entry.get("id")
                            price = entry.get("price")
                            if oid not in valid_ids:
                                errors.append(f"Layer {lid} ({title}): price.value references unknown option id {oid}")
                            if not is_finite_num(price) or price < 0:
                                errors.append(f"Layer {lid} ({title}): invalid fee price {price!r} for option id {oid}")
                if bo.get("multiple") is True:
                    if (bo.get("category") or {}).get("valueDefault") is not None:
                        warnings.append(f"Layer {lid} ({title}): multiple=true should use category.valueDefaultIds (array) instead of valueDefault")
                    mn, mx = bo.get("minSelections"), bo.get("maxSelections")
                    if is_finite_num(mn) and is_finite_num(mx) and mn > mx:
                        errors.append(f"Layer {lid} ({title}): minSelections ({mn}) > maxSelections ({mx})")
                qty = bo.get("quantity")
                if isinstance(qty, dict):
                    qids = qty.get("optionIds") or []
                    for qid in qids:
                        if qid not in valid_ids:
                            errors.append(f"Layer {lid} ({title}): quantity.optionIds references unknown option id {qid}")
                    qmn, qmx = qty.get("minTotal"), qty.get("maxTotal")
                    if is_finite_num(qmn) and is_finite_num(qmx) and qmn > qmx:
                        errors.append(f"Layer {lid} ({title}): quantity.minTotal ({qmn}) > maxTotal ({qmx})")

            # 4i. Calendar checks
            if ltype == "calendar":
                cal = prop.get("calendar") or {}
                icon = cal.get("highlightIcon")
                if icon is not None and icon not in VALID_HIGHLIGHT_ICONS:
                    errors.append(f"Layer {lid} ({title}): invalid calendar.highlightIcon '{icon}'")
                sdate = cal.get("selectedDate")
                if isinstance(sdate, str) and sdate:
                    if not ISO_DATE_RE.match(sdate):
                        errors.append(f"Layer {lid} ({title}): calendar.selectedDate '{sdate}' must be YYYY-MM-DD")
                    else:
                        try:
                            datetime.date.fromisoformat(sdate)
                        except ValueError:
                            errors.append(f"Layer {lid} ({title}): calendar.selectedDate '{sdate}' is not a valid calendar date")

            # 4j. Condition references
            cond = prop.get("condition")
            if isinstance(cond, dict):
                cond_opts = (cond.get("layers") or {}).get("options") or []
                for c in cond_opts:
                    watch = c.get("watch_option")
                    desired = c.get("desired_value") or []
                    if watch not in layer_ids:
                        errors.append(f"Layer {lid} ({title}): condition watch_option {watch} does not match any layer id")
                    elif watch in option_items_by_layer:
                        for dv in desired:
                            if dv not in option_items_by_layer[watch]:
                                errors.append(f"Layer {lid} ({title}): condition desired_value {dv} not found in option layer {watch}")

        summary["preview_only_layers"] = preview_only_layers
        summary["production_layers"] = production_layers

        if not production_layers:
            errors.append("No printable production layers found (all layers have renderToCanvas=false)!")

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
            print(f"  Canvas:     {summary.get('canvas')} | ZIP entries: {summary.get('files_in_zip')} | Referenced assets: {summary.get('referenced_assets')}")
            print(f"  Layers:     {summary.get('layer_count')} total ({len(summary.get('preview_only_layers', []))} preview-only, {len(summary.get('production_layers', []))} production)")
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
