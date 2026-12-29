#!/usr/bin/env python3
"""Pixozy Model ZIP Smart Diagnostics, Buyer-View Simulator, Auto-Fix & Update Checker.

Zero external dependencies (Python 3 stdlib only).
Supports BOTH Pixozy Admin exports (`artwork.json` / `pixozy_artwork_template_export`)
and Shoppaas / AI-generated ZIPs (`uploads/custom/export/info.txt`).

Examples:
    # Diagnose a ZIP and simulate what buyers see on storefront
    python3 diagnose_and_fix_pixozy_zip.py model.zip

    # Non-destructively repair hidden-control mismatches and emit a clean import-ready ZIP
    python3 diagnose_and_fix_pixozy_zip.py model.zip --fix --out model-fixed.zip

    # Also hide redundant visible single-option layers (that have a valid defaultOptionId)
    python3 diagnose_and_fix_pixozy_zip.py model.zip --fix --hide-single-option --out model-fixed.zip

    # Check if a newer version of pixozy-skills is available on GitHub
    python3 diagnose_and_fix_pixozy_zip.py --check-update
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pixozy_zip_io import DEFAULT_PIXOZY_ZIP_PASSWORD, is_zip_winzip_aes, read_zip_entry_bytes, write_pixozy_zip
from validate_pixozy_zip import (
    PRIMARY_SLOT_BY_LAYER_TYPE,
    SKILL_REPO_URL,
    VALID_CONTROL_SLOTS_BY_LAYER_TYPE,
    _as_dict,
    _extract_layer_hidden_control_info,
    _is_pos_int,
    is_finite_num,
    read_skill_version,
    unwrap_pixozy_manifest,
    validate_zip,
)

REMOTE_VERSION_URL = (
    "https://raw.githubusercontent.com/lmafwo/pixozy-skills/main/"
    "skills/pixozy-pod-model-builder/VERSION"
)


def _parse_semver(v: str) -> Tuple[int, ...]:
    nums: List[int] = []
    for part in v.strip().lstrip("v").split("."):
        try:
            nums.append(int(part))
        except ValueError:
            nums.append(0)
    return tuple(nums)


def check_for_skill_update(timeout: float = 3.0) -> Dict[str, Any]:
    local_ver = read_skill_version()
    result: Dict[str, Any] = {
        "local_version": local_ver,
        "remote_version": None,
        "update_available": False,
        "repo_url": SKILL_REPO_URL,
        "error": None,
    }
    try:
        req = urllib.request.Request(
            REMOTE_VERSION_URL,
            headers={"User-Agent": f"PixozySkills/{local_ver}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            remote_ver = resp.read().decode("utf-8").strip()
            result["remote_version"] = remote_ver
            if remote_ver and _parse_semver(remote_ver) > _parse_semver(local_ver):
                result["update_available"] = True
    except Exception as e:
        result["error"] = str(e)
    return result


def _fix_slot_list(slots: List[Any], expected_slot: str, allowed_slots: set[str]) -> Tuple[List[Any], bool]:
    changed = False
    new_slots: List[Any] = []
    for s in slots:
        if isinstance(s, str) and s not in allowed_slots:
            if expected_slot not in new_slots:
                new_slots.append(expected_slot)
            changed = True
        else:
            if s not in new_slots:
                new_slots.append(s)
    return new_slots, changed


def _fix_control_groups(cgs: List[Any], expected_slot: str, allowed_slots: set[str]) -> Tuple[List[Any], bool]:
    changed = False
    new_cgs: List[Any] = []
    seen_slots: set[str] = set()
    for cg in cgs:
        if isinstance(cg, dict) and isinstance(cg.get("slot"), str) and cg["slot"] not in allowed_slots:
            fixed_cg = dict(cg)
            fixed_cg["slot"] = expected_slot
            changed = True
            if expected_slot not in seen_slots:
                new_cgs.append(fixed_cg)
                seen_slots.add(expected_slot)
        else:
            slot_key = cg.get("slot") if isinstance(cg, dict) else None
            if isinstance(slot_key, str):
                if slot_key in seen_slots:
                    changed = True
                    continue
                seen_slots.add(slot_key)
            new_cgs.append(cg)
    return new_cgs, changed


def apply_autofixes_to_doc(
    raw_doc: Dict[str, Any],
    hide_single_option: bool = False,
) -> Tuple[Dict[str, Any], List[str]]:
    """Apply safe, non-destructive auto-fixes to a parsed manifest dict.

    Preserves defaultOptionId, all conditions, and all production settings.
    Returns (fixed_doc, list_of_fix_descriptions).
    """
    doc = copy.deepcopy(raw_doc)
    fmt, artwork, canonical_schema = unwrap_pixozy_manifest(doc)
    fixes: List[str] = []

    schema_layers_by_id: Dict[str, Dict[str, Any]] = {}
    if isinstance(canonical_schema, dict) and isinstance(canonical_schema.get("layers"), list):
        for sl in canonical_schema["layers"]:
            if isinstance(sl, dict) and sl.get("id") is not None:
                schema_layers_by_id[str(sl["id"])] = sl

    if fmt == "canonical_pixozy_schema" and isinstance(canonical_schema, dict):
        for sl in canonical_schema.get("layers") or []:
            if not isinstance(sl, dict):
                continue
            ltype = str(sl.get("type") or "")
            expected = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
            allowed = VALID_CONTROL_SLOTS_BY_LAYER_TYPE.get(ltype)
            if not expected or not allowed:
                continue
            if isinstance(sl.get("hiddenControls"), list):
                new_hc, ch = _fix_slot_list(sl["hiddenControls"], expected, allowed)
                if ch:
                    sl["hiddenControls"] = new_hc
                    fixes.append(f"Layer {sl.get('id')} ({sl.get('label', '')}): fixed hiddenControls -> {new_hc}")
            if isinstance(sl.get("controlGroups"), list):
                new_cg, ch = _fix_control_groups(sl["controlGroups"], expected, allowed)
                if ch:
                    sl["controlGroups"] = new_cg
                    fixes.append(f"Layer {sl.get('id')} ({sl.get('label', '')}): fixed controlGroups slot -> '{expected}'")
        return doc, fixes

    if not isinstance(artwork, dict) or not isinstance(artwork.get("templates"), list):
        return doc, fixes

    for t_idx, tpl in enumerate(artwork["templates"]):
        if not isinstance(tpl, dict) or not isinstance(tpl.get("layers"), list):
            continue
        for layer in tpl["layers"]:
            if not isinstance(layer, dict):
                continue
            lid = str(layer.get("id", ""))
            ltype = str(layer.get("type") or "")
            title = str(layer.get("title") or f"Layer {lid}")
            expected = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
            allowed = VALID_CONTROL_SLOTS_BY_LAYER_TYPE.get(ltype)
            if not expected or not allowed:
                continue

            sl = schema_layers_by_id.get(lid) if t_idx == 0 else None
            eff_hidden, mm_hidden, mm_groups = _extract_layer_hidden_control_info(layer, sl)
            layer_fixed_reasons: List[str] = []

            # Fix 1: Hidden control / controlGroup slot mismatch (e.g. option layer hiding 'image' -> 'option')
            if mm_hidden or mm_groups:
                mc = layer.get("multiple_control")
                if isinstance(mc, list):
                    for item in mc:
                        if isinstance(item, dict) and isinstance(item.get("type"), str) and item["type"] not in allowed:
                            old_t = item["type"]
                            item["type"] = expected
                            layer_fixed_reasons.append(f"multiple_control.type '{old_t}' -> '{expected}'")

                prop = _as_dict(layer.get("property"))
                pixozy_meta = prop.get("pixozy")
                if isinstance(pixozy_meta, dict):
                    if isinstance(pixozy_meta.get("hiddenControls"), list):
                        new_hc, ch = _fix_slot_list(pixozy_meta["hiddenControls"], expected, allowed)
                        if ch:
                            pixozy_meta["hiddenControls"] = new_hc
                            layer_fixed_reasons.append(f"property.pixozy.hiddenControls -> {new_hc}")
                    elif mm_hidden:
                        pixozy_meta["hiddenControls"] = [expected]
                        layer_fixed_reasons.append(f"property.pixozy.hiddenControls -> ['{expected}']")
                    if isinstance(pixozy_meta.get("controlGroups"), list):
                        new_cg, ch = _fix_control_groups(pixozy_meta["controlGroups"], expected, allowed)
                        if ch:
                            pixozy_meta["controlGroups"] = new_cg
                            layer_fixed_reasons.append(f"property.pixozy.controlGroups slot -> '{expected}'")

                if isinstance(sl, dict):
                    if isinstance(sl.get("hiddenControls"), list):
                        new_hc, ch = _fix_slot_list(sl["hiddenControls"], expected, allowed)
                        if ch:
                            sl["hiddenControls"] = new_hc
                            layer_fixed_reasons.append(f"pixozy.schema.hiddenControls -> {new_hc}")
                    elif mm_hidden:
                        sl["hiddenControls"] = [expected]
                        layer_fixed_reasons.append(f"pixozy.schema.hiddenControls -> ['{expected}']")
                    if isinstance(sl.get("controlGroups"), list):
                        new_cg, ch = _fix_control_groups(sl["controlGroups"], expected, allowed)
                        if ch:
                            sl["controlGroups"] = new_cg
                            layer_fixed_reasons.append(f"pixozy.schema.controlGroups slot -> '{expected}'")

                if layer_fixed_reasons:
                    fixes.append(
                        f"Layer {lid} ({title}): 修正隐藏控件类型错配 ({'; '.join(layer_fixed_reasons)})，"
                        f"已保留默认选项值与全部条件/生产配置"
                    )

            # Fix 2 (opt-in --hide-single-option): Hide redundant visible single-option layer with valid default
            elif hide_single_option and ltype == "option" and "option" not in eff_hidden:
                prop = _as_dict(layer.get("property"))
                bo = _as_dict(prop.get("base_option"))
                bo_cat = _as_dict(bo.get("category"))
                apidata = bo_cat.get("apidata") if isinstance(bo_cat.get("apidata"), list) else []
                def_id = bo_cat.get("valueDefault")
                has_fee = bo.get("priceOn") is True and any(
                    is_finite_num(p.get("price")) and p.get("price") > 0
                    for p in (_as_dict(bo.get("price")).get("value") or [])
                    if isinstance(p, dict)
                )
                has_toggle = bo.get("toggle") is not None
                if len(apidata) == 1 and _is_pos_int(def_id) and not has_fee and not has_toggle:
                    mc = layer.get("multiple_control")
                    if not isinstance(mc, list):
                        mc = []
                        layer["multiple_control"] = mc
                    if not any(isinstance(x, dict) and x.get("type") == "option" and x.get("visible") is False for x in mc):
                        mc.append({"group_id": int(f"900{lid}") if lid.isdigit() else 900001, "type": "option", "visible": False})
                    pixozy_meta = prop.get("pixozy")
                    if isinstance(pixozy_meta, dict):
                        hc = list(pixozy_meta.get("hiddenControls") or [])
                        if "option" not in hc:
                            hc.append("option")
                        pixozy_meta["hiddenControls"] = hc
                    if isinstance(sl, dict):
                        hc = list(sl.get("hiddenControls") or [])
                        if "option" not in hc:
                            hc.append("option")
                        sl["hiddenControls"] = hc
                    only_name = apidata[0].get("name") if isinstance(apidata[0], dict) else ""
                    fixes.append(
                        f"Layer {lid} ({title}): 隐藏多余单选项 ({only_name!r})，保留默认选项 valueDefault={def_id}"
                    )

            # Fix 3: Editable text / paragraph Pixozy real-engine contract alignment
            # (missing inputType -> Admin renders NO input box; maxLen/maxLength/minLength -> inputLimit/inputMinLength;
            #  base_text.defaultText -> base_text.text; stroke + strokeWidth > 0 -> strokeEnable: true)
            if ltype in ("text", "paragraph") and layer.get("visible") is not False and "text" not in eff_hidden:
                prop = layer.setdefault("property", {}) if isinstance(layer.get("property"), dict) else None
                tools = layer.get("tools") if isinstance(layer.get("tools"), dict) else None
                if isinstance(prop, dict):
                    bt_key = "base_text" if ltype == "text" else "base_paragraph"
                    ind_key = "individuation_text" if ltype == "text" else "individuation_paragraph"
                    bt = prop.get(bt_key)
                    ind = prop.get(ind_key)
                    is_shared_text = (
                        _as_dict(prop.get("anotherLayer")).get("layer") is not None
                        or (_as_dict(bt).get("option") == 2)
                        or (isinstance(sl, dict) and bool(sl.get("sharedSourceLayerId")))
                    )
                    is_editable = _as_dict(ind).get("option", 1) not in (0, "0")
                    text_fix_notes: List[str] = []

                    if is_editable and not is_shared_text:
                        if ltype == "text" and isinstance(ind, dict):
                            it_val = ind.get("inputType")
                            if not (isinstance(it_val, int) and not isinstance(it_val, bool) and it_val in (1, 2, 3, 4, 5)):
                                ind["inputType"] = 1
                                ind.setdefault("inputParse", 1)
                                text_fix_notes.append("individuation_text.inputType -> 1")

                        if isinstance(bt, dict) and bt.get("defaultText") is not None and bt.get("text") is None:
                            bt["text"] = bt["defaultText"]
                            bt.setdefault("option", 1)
                            text_fix_notes.append(f"{bt_key}.text synced from defaultText")

                        # Migrate maxLen / maxLength -> individuation_text.inputLimit & minLength -> inputMinLength
                        max_alias = None
                        for src_dict in (ind, bt):
                            if isinstance(src_dict, dict):
                                for k in ("maxLen", "maxLength"):
                                    if _is_pos_int(src_dict.get(k)) and max_alias is None:
                                        max_alias = src_dict[k]
                        min_alias = None
                        for src_dict in (ind, bt):
                            if isinstance(src_dict, dict) and _is_pos_int(src_dict.get("minLength")) and min_alias is None:
                                min_alias = src_dict["minLength"]

                        if max_alias is not None and (_as_dict(ind).get("inputLimit") is None):
                            if not isinstance(ind, dict):
                                ind = {"option": 1, "title": title}
                                if ltype == "text":
                                    ind["inputType"] = 1
                                    ind["inputParse"] = 1
                                prop[ind_key] = ind
                            ind["inputLimit"] = max_alias
                            for src_dict in (ind, bt):
                                if isinstance(src_dict, dict):
                                    src_dict.pop("maxLen", None)
                                    src_dict.pop("maxLength", None)
                            text_fix_notes.append(f"{ind_key}.inputLimit={max_alias}")

                        if min_alias is not None and (_as_dict(ind).get("inputMinLength") is None):
                            if not isinstance(ind, dict):
                                ind = {"option": 1, "title": title}
                                if ltype == "text":
                                    ind["inputType"] = 1
                                    ind["inputParse"] = 1
                                prop[ind_key] = ind
                            ind["inputMinLength"] = min_alias
                            for src_dict in (ind, bt):
                                if isinstance(src_dict, dict):
                                    src_dict.pop("minLength", None)
                            text_fix_notes.append(f"{ind_key}.inputMinLength={min_alias}")

                    if isinstance(tools, dict):
                        sc = tools.get("stroke")
                        sw = tools.get("strokeWidth")
                        if isinstance(sc, str) and sc.strip() and is_finite_num(sw) and sw > 0 and tools.get("strokeEnable") is None:
                            tools["strokeEnable"] = True
                            text_fix_notes.append("tools.strokeEnable -> true")

                    if text_fix_notes:
                        fixes.append(f"Layer {lid} ({title}): 补齐真实引擎文本字段 ({'; '.join(text_fix_notes)})")

            # Fix 4: Pixozy Admin image layer parity (missing top-level layer.url causes blank canvas in Admin!)
            if ltype == "image":
                prop = _as_dict(layer.get("property"))
                tools = layer.get("tools") if isinstance(layer.get("tools"), dict) else None
                img_opt = _as_dict(prop.get("individuation_image")).get("option")
                if isinstance(tools, dict) and img_opt in (0, None, 3):
                    raw_src = tools.get("src")
                    raw_url = layer.get("url")
                    has_src = (
                        (isinstance(raw_src, str) and bool(raw_src.strip()))
                        or (isinstance(raw_src, int) and not isinstance(raw_src, bool) and raw_src >= 0)
                    )
                    has_url = (
                        (isinstance(raw_url, str) and bool(raw_url.strip()))
                        or (isinstance(raw_url, int) and not isinstance(raw_url, bool) and raw_url >= 0)
                    )
                    img_fix_notes: List[str] = []
                    if has_src and not has_url:
                        layer["url"] = raw_src
                        img_fix_notes.append(f"layer.url synced from tools.src ({raw_src!r})")
                    elif has_url and not has_src:
                        tools["src"] = raw_url
                        img_fix_notes.append(f"tools.src synced from layer.url ({raw_url!r})")
                    if has_src or has_url:
                        if tools.get("scaleX") is None:
                            tools["scaleX"] = 1
                            img_fix_notes.append("tools.scaleX -> 1")
                        if tools.get("scaleY") is None:
                            tools["scaleY"] = 1
                            img_fix_notes.append("tools.scaleY -> 1")
                    if img_fix_notes:
                        fixes.append(f"Layer {lid} ({title}): 修复后台画布图片图层字段 ({'; '.join(img_fix_notes)})")

            # Fix 5: Conditional imageUpload missing clearOnHide: true (including condition.scope='control' hard rule)
            if ltype == "image" and isinstance(layer.get("property"), dict):
                prop = layer["property"]
                inv = _as_dict(prop.get("individuation_image"))
                cond_obj = _as_dict(prop.get("condition"))
                scond_obj = _as_dict(sl.get("condition")) if isinstance(sl, dict) else {}
                has_cond = bool(_as_dict(cond_obj.get("layers")).get("options")) or bool(
                    scond_obj.get("rules") or scond_obj.get("dependsOnLayerId") is not None
                )
                is_control_scope = (cond_obj.get("scope") == "control") or (scond_obj.get("scope") == "control")
                if inv.get("option") == 3 and (has_cond or is_control_scope):
                    iu_raw = prop.get("imageUpload")
                    if isinstance(iu_raw, dict):
                        cur_coh = iu_raw.get("clearOnHide")
                        if cur_coh is None or (is_control_scope and cur_coh is not True):
                            iu_raw["clearOnHide"] = True
                            if isinstance(sl, dict):
                                sl_img = _as_dict(_as_dict(sl.get("config")).get("image"))
                                if isinstance(sl_img.get("upload"), dict):
                                    sl_img["upload"]["clearOnHide"] = True
                            fixes.append(
                                f"Layer {lid} ({title}): 为条件图片上传图层补齐 imageUpload.clearOnHide=true（防止降级切换档位时残留旧图）"
                            )

            # Fix 6: Paid option (priceOn=true) price.value <-> category.apidata[].price synchronization
            if ltype == "option" and isinstance(layer.get("property"), dict):
                bo = layer["property"].get("base_option")
                if isinstance(bo, dict) and bo.get("priceOn") is True:
                    apidata = _as_dict(bo.get("category")).get("apidata")
                    if isinstance(apidata, list) and apidata:
                        api_by_id: Dict[int, Dict[str, Any]] = {
                            item["id"]: item
                            for item in apidata
                            if isinstance(item, dict) and isinstance(item.get("id"), int) and not isinstance(item.get("id"), bool)
                        }
                        price_obj = bo.get("price")
                        if not isinstance(price_obj, dict):
                            price_obj = {}
                            bo["price"] = price_obj
                        raw_pval = price_obj.get("value")
                        price_fix_notes: List[str] = []

                        if not isinstance(raw_pval, list) or not raw_pval:
                            # Populate price.value from apidata when apidata has valid non-negative prices (at least one > 0)
                            derived = [
                                {"id": oid, "price": item["price"]}
                                for oid, item in api_by_id.items()
                                if is_finite_num(item.get("price")) and float(item["price"]) >= 0
                            ]
                            if derived and any(float(d["price"]) > 0 for d in derived):
                                price_obj["value"] = derived
                                price_fix_notes.append(f"populated base_option.price.value ({len(derived)} items) from apidata")
                        else:
                            # 1) Remove exact (id, price) duplicates; never guess conflicting duplicate prices
                            deduped: List[Any] = []
                            seen_exact: set[Tuple[Any, float]] = set()
                            id_counts: Dict[Any, int] = {}
                            for e in raw_pval:
                                if isinstance(e, dict) and isinstance(e.get("id"), int) and not isinstance(e.get("id"), bool) and is_finite_num(e.get("price")):
                                    key = (e["id"], round(float(e["price"]), 6))
                                    if key in seen_exact:
                                        price_fix_notes.append(f"removed exact duplicate price.value entry id={e['id']}")
                                        continue
                                    seen_exact.add(key)
                                    id_counts[e["id"]] = id_counts.get(e["id"], 0) + 1
                                deduped.append(e)
                            if len(deduped) != len(raw_pval):
                                price_obj["value"] = deduped
                                raw_pval = deduped

                            # 2) Sync authoritative price.value -> mismatched apidata[].price (only for unambiguous IDs)
                            seen_pv_ids: set[int] = set()
                            for e in raw_pval:
                                if isinstance(e, dict) and isinstance(e.get("id"), int) and not isinstance(e.get("id"), bool) and is_finite_num(e.get("price")):
                                    oid = e["id"]
                                    seen_pv_ids.add(oid)
                                    if id_counts.get(oid, 0) == 1 and oid in api_by_id:
                                        api_p = api_by_id[oid].get("price")
                                        if not is_finite_num(api_p) or abs(float(api_p) - float(e["price"])) > 1e-6:
                                            api_by_id[oid]["price"] = e["price"]
                                            price_fix_notes.append(f"synced apidata[{oid}].price -> {e['price']}")

                            # 3) Append priced apidata items missing from price.value so checkout doesn't charge $0
                            for oid, item in api_by_id.items():
                                api_p = item.get("price")
                                if oid not in seen_pv_ids and is_finite_num(api_p) and float(api_p) > 0:
                                    raw_pval.append({"id": oid, "price": api_p})
                                    seen_pv_ids.add(oid)
                                    price_fix_notes.append(f"added missing price.value entry id={oid} price={api_p}")

                        if price_fix_notes:
                            fixes.append(f"Layer {lid} ({title}): 同步加价选项价格 ({'; '.join(price_fix_notes)})")

    return doc, fixes


def fix_pixozy_zip(
    input_zip: Path,
    output_zip: Path,
    hide_single_option: bool = False,
    password: str = DEFAULT_PIXOZY_ZIP_PASSWORD,
    encrypt_password: Optional[str] = "auto",
) -> Tuple[List[str], Path]:
    """Non-destructively read input_zip (plain or 123456 WinZip AES), apply safe fixes, and re-pack output_zip."""
    if input_zip.resolve() == output_zip.resolve():
        raise ValueError("Refusing to overwrite original ZIP in place; specify a different --out path")

    with zipfile.ZipFile(input_zip, "r") as zin:
        infos = zin.infolist()
        was_aes = is_zip_winzip_aes(infos)
        manifest_info: Optional[zipfile.ZipInfo] = None
        for info in infos:
            low = info.filename.replace("\\", "/").lstrip("/").lower()
            if low == "uploads/custom/export/info.txt" or low == "artwork.json":
                manifest_info = info
                break
        if manifest_info is None:
            for info in infos:
                low = info.filename.replace("\\", "/").lstrip("/").lower()
                if low.endswith("/info.txt") or low.endswith(".json"):
                    manifest_info = info
                    break
        if manifest_info is None:
            raise ValueError("No Pixozy manifest (artwork.json or info.txt) found in ZIP")

        raw_doc = json.loads(read_zip_entry_bytes(zin, input_zip, manifest_info, password=password).decode("utf-8-sig"))
        fixed_doc, fixes = apply_autofixes_to_doc(raw_doc, hide_single_option=hide_single_option)

        out_entries: List[Tuple[str, bytes]] = []
        for info in infos:
            if info.filename.endswith("/"):
                continue
            if info.filename == manifest_info.filename:
                out_entries.append((info.filename, json.dumps(fixed_doc, ensure_ascii=False, indent=2).encode("utf-8")))
            else:
                out_entries.append((info.filename, read_zip_entry_bytes(zin, input_zip, info, password=password)))

    resolved_enc: Optional[str]
    if encrypt_password is None or encrypt_password.lower() == "none" or encrypt_password == "":
        resolved_enc = None
    elif encrypt_password.lower() == "auto":
        resolved_enc = password if was_aes else None
    else:
        resolved_enc = encrypt_password

    write_pixozy_zip(out_entries, output_zip, encrypt_password=resolved_enc)
    return fixes, output_zip


def _print_report(
    zip_path: Path,
    errors: List[str],
    warnings: List[str],
    summary: Dict[str, Any],
    fixes: Optional[List[str]] = None,
    fixed_out: Optional[Path] = None,
    post_errors: Optional[List[str]] = None,
    post_warnings: Optional[List[str]] = None,
    post_summary: Optional[Dict[str, Any]] = None,
) -> None:
    ver = read_skill_version()
    print(f"=== Pixozy 模型智能诊断与修复报告 (Skills v{ver}) ===")
    print(f"文件: {zip_path.name}")
    print(
        f"✅ 模型解析成功 | 格式: {summary.get('format')} ({summary.get('manifest')}) | "
        f"画布: {summary.get('canvas')}"
    )
    print(
        f"✅ 识别 {summary.get('template_count', 0)} 个模板、{summary.get('layer_count', 0)} 个图层 "
        f"(预览专用: {len(summary.get('preview_only_layers', []))}, 生产输出: {len(summary.get('production_layers', []))})"
    )

    if errors or warnings:
        print("\n发现问题:")
        for e in errors:
            print(f"  ❌ {e}")
        for w in warnings:
            print(f"  ⚠️  {w}")
    else:
        print("\n✅ 未发现错误或告警")

    bf = (post_summary or summary).get("buyer_form")
    if isinstance(bf, dict):
        label_prefix = "修复后买家视角模拟" if post_summary else "买家视角模拟"
        print(f"\n👤 {label_prefix} (前台实际可见定制字段):")
        always = bf.get("visible_always") or []
        conds = bf.get("visible_conditional") or []
        hidden = bf.get("hidden_properly") or []
        leaked = bf.get("leaked_by_mismatch") or []
        if leaked:
            print("  ⚠️  因隐藏控件类型错配而意外暴露的字段:")
            for f in leaked:
                print(f"     - [{f['id']}] {f['label']} ({f['type']}, 选项数={f['option_count']}, 错配={f.get('mismatch')})")
        print(f"  • 常驻显示字段 ({len(always)} 个):")
        for f in always:
            req = " *" if f.get("required") else ""
            extra = f", {f['option_count']} 项" if f.get("option_count") else ""
            print(f"     - {f['label']}{req} ({f['type']}{extra})")
        if conds:
            print(f"  • 条件联动字段 ({len(conds)} 组):")
            for f in conds:
                deps = ", ".join(f.get("depends_on") or [])
                extra = f", {f['option_count']} 项" if f.get("option_count") else ""
                print(f"     - {f['label']} ({f['type']}{extra}) ← 依赖 [{deps}]")
        if hidden:
            print(f"  • 已正确隐藏的内部图层 ({len(hidden)} 个): " + ", ".join(f"{h['label']}({h['type']})" for h in hidden))

    if fixes is not None:
        print("\n修复结果:")
        if fixes:
            for fx in fixes:
                print(f"  ✅ {fx}")
            if fixed_out:
                print(f"  📦 已保留原始 ZIP，并生成修复后的可导入 ZIP: {fixed_out}")
            if post_errors is not None:
                status = "PASS" if not post_errors else f"FAIL ({len(post_errors)} error(s))"
                print(f"  🔍 修复后复检: {status} (剩余 {len(post_errors)} 个错误, {len(post_warnings or [])} 个告警)")
        else:
            print("  ℹ️  未发现需要自动修复的结构问题")

    compat = (post_summary or summary).get("compatibility")
    if isinstance(compat, dict):
        status_val = compat.get("status", "UNKNOWN")
        status_icon = "✅" if status_val == "READY" else ("⚠️" if status_val == "NEEDS_REVIEW" else "❌")
        prod_ready = "是" if compat.get("production_ready") else "否 (需先解决阻断错误或补充生产层)"
        comps = compat.get("detected_components") or []
        risks = compat.get("risk_counts") or {}
        active_risks = [(k, v) for k, v in risks.items() if isinstance(v, int) and v > 0]
        print("\n📋 导出兼容性与风险评估:")
        print(f"  • 状态: {status_icon} {status_val} | 生产稿就绪: {prod_ready}")
        print(f"  • 已识别组件: {', '.join(comps) if comps else '基础静态/文字/图片图层'}")
        if active_risks:
            risk_labels = {
                "hidden_control_mismatches": "隐藏控件类型错配",
                "internal_control_leaks": "内部控制字段/重复输入泄露",
                "unwired_visual_options": "颜色/视觉选项未联动或条件失效",
                "text_ghosting_conflicts": "文字重影/同位重叠冲突",
                "lost_stroke_or_invisible_text": "文字描边丢失/隐藏/出界",
                "size_default_mismatches": "多规格 Size 默认值冲突",
                "preview_occlusion_or_pip": "预览遮挡或画中画缩放异常",
                "external_fonts": "第三方外部字体风险",
                "missing_locale_glyphs": "目标语种字体缺字(□□风险)",
                "untranslated_buyer_labels": "前台买家标签/选项未翻译",
            }
            risk_str = "、".join(f"{risk_labels.get(k, k)}={v}" for k, v in active_risks)
            print(f"  • 风险项汇总: {risk_str}")
        else:
            print("  • 风险项汇总: 无已知静态结构风险 (仍建议做前台 Size×Color×姓名长度 矩阵回归)")

    if errors or warnings:
        print(
            "\n📮 遇到导出/导入/规则误报或漏报？无需 GitHub 账号，运行以下命令即可生成脱敏反馈并一键上报 Pixozy 官方（自动通知飞书团队）:\n"
            f"   python3 {Path(__file__).resolve().parent / 'collect_pixozy_feedback.py'} --zip <model.zip> --summary \"简要描述现象\" --submit-pixozy"
        )

    print(f"\n💡 Skills 版本: v{ver} ({SKILL_REPO_URL})")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Diagnose, simulate buyer form, and non-destructively auto-fix Pixozy model ZIPs."
    )
    parser.add_argument("zip_path", nargs="?", help="Path to Pixozy model ZIP (artwork.json or info.txt)")
    parser.add_argument("--fix", action="store_true", help="Apply safe auto-fixes and emit a new ZIP")
    parser.add_argument("--out", help="Output path for fixed ZIP (default: ./<name>-fixed.zip in current working directory)")
    parser.add_argument(
        "--hide-single-option",
        action="store_true",
        help="With --fix, also hide visible single-option layers that have a valid defaultOptionId and no fee/toggle",
    )
    parser.add_argument("--check-remote-fonts", action="store_true", help="Send HTTP HEAD requests to verify external font URLs")
    parser.add_argument(
        "--target-locale",
        default="",
        help="Target store language (e.g. de, fr, es, it, pt, nl, pl, ja, ko, zh-CN, ar, he) to audit bundled font glyph coverage and untranslated buyer labels",
    )
    parser.add_argument(
        "--password",
        default=DEFAULT_PIXOZY_ZIP_PASSWORD,
        help="Password for encrypted Pixozy Tools ZIPs (default: 123456)",
    )
    parser.add_argument(
        "--encrypt-password",
        default="auto",
        help="With --fix, output ZIP encryption: 'auto' (preserve 123456 WinZip AES if input was encrypted), 'none' (unencrypted), or explicit password",
    )
    parser.add_argument("--json", action="store_true", help="Output structured JSON report")
    parser.add_argument("--version", action="store_true", help="Show current Pixozy Skills version")
    parser.add_argument("--check-update", action="store_true", help="Check GitHub for newer Pixozy Skills releases")

    args = parser.parse_args(argv)
    if args.version:
        print(f"pixozy-pod-model-builder v{read_skill_version()} ({SKILL_REPO_URL})")
        return 0

    if args.check_update:
        info = check_for_skill_update()
        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        elif info["error"]:
            print(f"当前版本: v{info['local_version']} (检查远端失败: {info['error']}；仓库: {SKILL_REPO_URL})")
        elif info["update_available"]:
            print(
                f"⬆️  发现新版 Pixozy Skills: v{info['remote_version']} (当前 v{info['local_version']})\n"
                f"更新命令: npx skills add lmafwo/pixozy-skills 或在本地仓库执行 git pull ({SKILL_REPO_URL})"
            )
        else:
            print(f"✅ 当前已是最新版 Pixozy Skills: v{info['local_version']} ({SKILL_REPO_URL})")
        if not args.zip_path:
            return 0

    if not args.zip_path:
        parser.print_help()
        return 2

    zp = Path(args.zip_path)
    target_loc = args.target_locale or None
    errors, warnings, summary = validate_zip(
        zp, check_remote_fonts=args.check_remote_fonts, target_locale=target_loc, password=args.password
    )

    fixes: Optional[List[str]] = None
    fixed_out: Optional[Path] = None
    post_errors: Optional[List[str]] = None
    post_warnings: Optional[List[str]] = None
    post_summary: Optional[Dict[str, Any]] = None

    if args.fix:
        out_path = Path(args.out) if args.out else (Path.cwd() / f"{zp.stem}-fixed.zip")
        try:
            fixes, fixed_out = fix_pixozy_zip(
                zp,
                out_path,
                hide_single_option=args.hide_single_option,
                password=args.password,
                encrypt_password=args.encrypt_password,
            )
        except (OSError, zipfile.BadZipFile, ValueError, json.JSONDecodeError) as exc:
            if args.json:
                print(json.dumps({
                    "skill_version": read_skill_version(),
                    "input": str(zp),
                    "errors": errors,
                    "warnings": warnings,
                    "summary": summary,
                    "fix_error": str(exc),
                }, ensure_ascii=False, indent=2))
            else:
                print(f"Error: --fix failed for {zp}: {exc}", file=sys.stderr)
            return 2
        post_pwd = (
            args.password
            if args.encrypt_password.lower() in ("auto", "none", "")
            else args.encrypt_password
        )
        post_errors, post_warnings, post_summary = validate_zip(
            fixed_out, check_remote_fonts=args.check_remote_fonts, target_locale=target_loc, password=post_pwd
        )

    if args.json:
        payload = {
            "skill_version": read_skill_version(),
            "input": str(zp),
            "errors": errors,
            "warnings": warnings,
            "summary": summary,
            **({"fixes": fixes, "fixed_zip": str(fixed_out), "post_errors": post_errors, "post_warnings": post_warnings, "post_summary": post_summary} if args.fix else {}),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_report(zp, errors, warnings, summary, fixes, fixed_out, post_errors, post_warnings, post_summary)

    final_errors = post_errors if post_errors is not None else errors
    return 1 if final_errors else 0


if __name__ == "__main__":
    sys.exit(main())
