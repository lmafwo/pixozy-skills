#!/usr/bin/env python3
"""
Standalone Pixozy POD Model ZIP Contract Validator (zero external dependencies).

Validates a Pixozy customization model ZIP (`uploads/custom/export/info.txt` + assets)
before importing into Pixozy Admin (Shopify / Shopline / Shoplazza).

Usage:
    python3 validate_pixozy_zip.py path/to/model.zip
"""

import json
import re
import struct
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX68_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")
VALID_ACRYLIC_PRESETS = {"warmLed", "coolLed", "noLight", "mountedWarmLed"}
VALID_HIGHLIGHT_ICONS = {"heart", "circle", "rect", "custom", "customImage"}
VALID_ORDERED_STEPS = {
    ("generate",),
    ("crop", "generate"),
    ("generate", "crop"),
    ("generate", "remove-background"),
}


def read_image_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    """Read PNG or JPEG pixel dimensions using Python stdlib only."""
    # PNG
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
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
            norm = info.filename.replace("\\", "/").lstrip("/")
            if norm.endswith("/"):
                continue
            if info.flag_bits & 0x1:
                warnings.append(f"ZIP entry is encrypted: {norm} (standard unencrypted ZIP is recommended for portability)")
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
            return ["Missing required manifest: uploads/custom/export/info.txt"], warnings, summary

        try:
            raw_bytes = zf.read(entries_lower[info_key])
            data = json.loads(raw_bytes.decode("utf-8-sig"))
        except Exception as e:
            return [f"Failed to parse {info_key} as JSON: {e}"], warnings, summary

        summary["name"] = data.get("name", "<unnamed>")
        summary["canvas"] = f"{data.get('width')}x{data.get('high')}"
        summary["files_in_zip"] = len(entries_lower)

        # 1. Check canvas dimensions
        for dim in ("width", "high"):
            val = data.get(dim)
            if not isinstance(val, (int, float)) or val <= 0:
                errors.append(f"Top-level '{dim}' must be a positive number (got {val!r})")

        # 2. Check all /uploads/... references exist in ZIP
        refs: Set[str] = set()
        collect_upload_refs(data, refs)
        missing_refs = sorted(r for r in refs if r not in entries_lower)
        for m in missing_refs:
            errors.append(f"Referenced asset missing from ZIP: /{m}")
        summary["referenced_assets"] = len(refs)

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
                                f"({url}). This causes zoomed/cropped previews in Pixozy Admin!"
                            )
                        for li, pl in enumerate(img.get("layers") or []):
                            if pl.get("type") == "print" and isinstance(pl.get("rect"), dict):
                                rw = pl["rect"].get("width")
                                rh = pl["rect"].get("height")
                                if rw and rh and (rw > nat_w * 1.01 or rh > nat_h * 1.01):
                                    errors.append(
                                        f"imported_previews.images[{idx}].layers[{li}].rect ({rw}x{rh}) exceeds "
                                        f"natural image size ({nat_w}x{nat_h}) — will cause 2x zoom clipping!"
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

        # Build lookup maps for cross-layer checks
        option_items_by_layer: Dict[int, Set[int]] = {}
        layer_ids: Set[int] = set()
        for l in layers:
            lid = l.get("id")
            if isinstance(lid, int):
                layer_ids.add(lid)
            if l.get("type") == "option":
                bo = (l.get("property") or {}).get("base_option") or {}
                apidata = (bo.get("category") or {}).get("apidata") or []
                option_items_by_layer[lid] = {item["id"] for item in apidata if isinstance(item.get("id"), int)}

        # Check index_layer z-order consistency
        idx_layers = [l.get("index_layer") for l in layers if isinstance(l.get("index_layer"), int)]
        if len(idx_layers) == len(layers):
            if idx_layers != sorted(idx_layers, reverse=True):
                warnings.append(
                    f"templates[0].layers index_layer values {idx_layers} are not strictly descending "
                    "(Shoppaas/Pixozy convention: array index 0 = topmost highest index_layer, last = bottommost index_layer 1)"
                )

        preview_only_layers = []
        production_layers = []

        for l in layers:
            lid = l.get("id")
            ltype = l.get("type")
            title = l.get("title", "")
            tools = l.get("tools") or {}
            prop = l.get("property") or {}

            # Track preview vs production isolation
            if ltype == "image":
                inv = prop.get("individuation_image") or {}
                rtc = inv.get("renderToCanvas", True)
                if rtc is False:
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
                    if rx <= 0 or ry <= 0 or sw == 0 or abs(sw) > 360:
                        errors.append(f"Layer {lid} ({title}): ellipseArc needs positive radii and 0 < |sweepAngle| <= 360")
                if tools.get("effects"):
                    errors.append(f"Layer {lid} ({title}): ellipseArc cannot be combined with tools.effects")

            # 4b. Acrylic preset checks
            bt = prop.get("base_text") or {}
            if isinstance(bt.get("acrylicPreset"), dict):
                ac = bt["acrylicPreset"]
                if not isinstance(ac.get("enabled"), bool):
                    errors.append(f"Layer {lid} ({title}): acrylicPreset.enabled must be boolean")
                preset = ac.get("preset")
                if preset is not None and preset not in VALID_ACRYLIC_PRESETS:
                    errors.append(f"Layer {lid} ({title}): invalid acrylicPreset.preset '{preset}'")
                if ac.get("enabled") and not bt.get("backgroundEnabled"):
                    warnings.append(f"Layer {lid} ({title}): acrylicPreset works best with base_text.backgroundEnabled = true + pattern/image fill")
                for col_key in ("edgeColor", "glowColor"):
                    if col_key in ac and (not isinstance(ac[col_key], str) or not HEX6_RE.match(ac[col_key])):
                        errors.append(f"Layer {lid} ({title}): acrylicPreset.{col_key} must be #rrggbb")

            # 4c. Image contour border checks
            if "imageContourBorder" in tools:
                cb = tools["imageContourBorder"]
                if not isinstance(cb, dict) or cb.get("algorithm") != "teeinblue-alpha-v1":
                    errors.append(f"Layer {lid} ({title}): imageContourBorder.algorithm must be 'teeinblue-alpha-v1'")
                elif not isinstance(cb.get("size"), (int, float)) or cb["size"] <= 0:
                    errors.append(f"Layer {lid} ({title}): imageContourBorder.size must be > 0")
                elif not isinstance(cb.get("color"), str) or not HEX68_RE.match(cb["color"]):
                    errors.append(f"Layer {lid} ({title}): imageContourBorder.color must be #rrggbb or #rrggbbaa")
                if (prop.get("individuation_image") or {}).get("option") == 3:
                    errors.append(f"Layer {lid} ({title}): imageContourBorder cannot be placed directly on an upload layer (option: 3)")

            # 4d. Ordered AI processing checks
            iu = prop.get("imageUpload") or {}
            if isinstance(iu.get("orderedProcessing"), dict):
                op = iu["orderedProcessing"]
                order = tuple(op.get("order") or [])
                if order not in VALID_ORDERED_STEPS:
                    errors.append(f"Layer {lid} ({title}): orderedProcessing.order {list(order)} is invalid")
                if not isinstance(op.get("prompt"), str) or not op["prompt"].strip():
                    errors.append(f"Layer {lid} ({title}): orderedProcessing.prompt must be non-empty")
                if op.get("removeSolidBlackBackdrop") is True and (not order or order[0] != "crop"):
                    errors.append(f"Layer {lid} ({title}): removeSolidBlackBackdrop requires order ['crop', 'generate']")
                if op.get("trimTransparentBounds") is True:
                    if op.get("removeSolidBlackBackdrop") is not True or iu.get("initialFit") != "contain" or not iu.get("containAlign"):
                        errors.append(f"Layer {lid} ({title}): trimTransparentBounds requires removeSolidBlackBackdrop=true, initialFit='contain', and containAlign")

            # 4e. Option & additional fee checks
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
                            if not isinstance(price, (int, float)) or price < 0:
                                errors.append(f"Layer {lid} ({title}): invalid fee price {price!r} for option id {oid}")
                if bo.get("multiple") is True and (bo.get("category") or {}).get("valueDefault") is not None:
                    warnings.append(f"Layer {lid} ({title}): multiple=true should use category.valueDefaultIds (array) instead of valueDefault")

            # 4f. Calendar checks
            if ltype == "calendar":
                cal = prop.get("calendar") or {}
                icon = cal.get("highlightIcon")
                if icon is not None and icon not in VALID_HIGHLIGHT_ICONS:
                    errors.append(f"Layer {lid} ({title}): invalid calendar.highlightIcon '{icon}'")

            # 4g. Condition references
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
