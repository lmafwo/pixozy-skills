#!/usr/bin/env python3
"""Pixozy Tools / Admin Model ZIP Safe Localization Tool (Extract & Apply).

Zero external dependencies (Python 3 stdlib only).
Safely translates buyer-facing labels, visible option/clipart display names,
and editable sample canvas text inside ANY Pixozy model ZIP (`info.txt` OR
Admin-exported `artwork.json` OR standalone canonical schema) for minor-language
stores (de, fr, es, it, pt, nl, pl, ja, ko, zh-CN, zh-TW, ar, he) — while
STRICTLY preserving layer/option IDs, engine enums, hidden internal variant-map
layers, AI prompts & `{当前上传图片}` tokens, and ZIP asset paths.

Workflow:
    # 1. Extract only safe-to-translate buyer strings into a compact JSON table
    python3 localize_pixozy_zip.py extract ./tools-export.zip \\
        --target-locale de \\
        --prefill-builtin \\
        --out ./translations-de.json

    # 2. Agent/translator fills remaining empty translations in translations-de.json

    # 3. Non-destructively apply translations (+ optional font swap) & auto-validate
    python3 localize_pixozy_zip.py apply ./tools-export.zip \\
        --translations ./translations-de.json \\
        --target-locale de \\
        --out ./tools-export-de.zip
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pixozy_zip_io import DEFAULT_PIXOZY_ZIP_PASSWORD, is_zip_winzip_aes, read_zip_entry_bytes, write_pixozy_zip
from validate_pixozy_zip import (
    AI_PREVIEW_PLACEHOLDER_RE,
    INTERNAL_CONTROL_TITLE_RE,
    PRIMARY_SLOT_BY_LAYER_TYPE,
    SKILL_REPO_URL,
    SUPPORTED_STOREFRONT_LOCALES,
    _as_dict,
    _extract_layer_hidden_control_info,
    _is_pos_int,
    _resolve_ai_preview_layer_prompt_label,
    normalize_locale,
    read_skill_version,
    unwrap_pixozy_manifest,
    validate_font_bytes,
    validate_zip,
)

BRACE_TOKEN_RE = re.compile(r"\{[^{}]+\}")
MACHINE_SLUG_RE = re.compile(
    r"^(?:ver[-_]\d+.*|layer[-_]\d+.*|from_selection.*|skin[-_]tone[-_]\d+.*|"
    r"opt(?:ion)?[-_]\d+.*|item[-_]\d+.*|img[-_]\d+.*|clipart[-_]\d+.*|"
    r"[a-z0-9]+(?:_[a-z0-9]+)+(?:-\d+)?)$",
    re.IGNORECASE,
)
NUMERIC_OR_SYMBOL_ONLY_RE = re.compile(r"^[\d\s\W_]+$")

# Compact built-in starter glossary for high-frequency POD buyer labels & options
BUILTIN_POD_GLOSSARY: Dict[str, Dict[str, str]] = {
    "de": {
        "size": "Größe",
        "color": "Farbe",
        "colour": "Farbe",
        "print color": "Druckfarbe",
        "thread color": "Garnfarbe",
        "blanket color": "Deckenfarbe",
        "sock color": "Sockenfarbe",
        "font": "Schriftart",
        "choose font": "Schriftart wählen",
        "choose style": "Stil wählen",
        "design style": "Design-Stil",
        "custom name": "Wunschname",
        "front name": "Wunschname (Vorderseite)",
        "back name": "Wunschname (Rückseite)",
        "your name": "Dein Name",
        "enter name": "Name eingeben",
        "enter your name": "Deinen Namen eingeben",
        "name": "Name",
        "couple names": "Namen des Paares",
        "custom text": "Wunschtext",
        "top text": "Oberer Text",
        "bottom text": "Unterer Text",
        "date": "Datum",
        "anniversary date": "Jahrestag",
        "upload photo": "Foto hochladen",
        "upload your photo": "Dein Foto hochladen",
        "upload face photo": "Gesichtsfoto hochladen",
        "upload your face photo": "Dein Gesichtsfoto hochladen",
        "small": "Klein",
        "medium": "Mittel",
        "large": "Groß",
        "extra small": "Extra Klein",
        "extra large": "Extra Groß",
        "red": "Rot",
        "blue": "Blau",
        "pink": "Rosa",
        "white": "Weiß",
        "black": "Schwarz",
        "green": "Grün",
        "yellow": "Gelb",
        "purple": "Lila",
        "silver": "Silber",
        "gold": "Gold",
        "beige": "Beige",
        "orange": "Orange",
    },
    "fr": {
        "size": "Taille",
        "color": "Couleur",
        "colour": "Couleur",
        "print color": "Couleur d'impression",
        "thread color": "Couleur du fil",
        "blanket color": "Couleur de la couverture",
        "sock color": "Couleur des chaussettes",
        "font": "Police",
        "choose font": "Choisir la police",
        "choose style": "Choisir le style",
        "custom name": "Prénom personnalisé",
        "front name": "Prénom (recto)",
        "back name": "Prénom (verso)",
        "your name": "Votre prénom",
        "name": "Prénom",
        "couple names": "Prénoms du couple",
        "custom text": "Texte personnalisé",
        "date": "Date",
        "upload photo": "Télécharger une photo",
        "upload your photo": "Télécharger votre photo",
        "upload face photo": "Télécharger une photo de visage",
        "small": "Petit",
        "medium": "Moyen",
        "large": "Grand",
        "red": "Rouge",
        "blue": "Bleu",
        "pink": "Rose",
        "white": "Blanc",
        "black": "Noir",
        "green": "Vert",
        "yellow": "Jaune",
        "purple": "Violet",
        "silver": "Argent",
        "gold": "Or",
    },
    "es": {
        "size": "Talla",
        "color": "Color",
        "colour": "Color",
        "print color": "Color de impresión",
        "thread color": "Color del hilo",
        "font": "Fuente",
        "choose font": "Elegir fuente",
        "choose style": "Elegir estilo",
        "custom name": "Nombre personalizado",
        "front name": "Nombre frontal",
        "your name": "Tu nombre",
        "name": "Nombre",
        "couple names": "Nombres de la pareja",
        "custom text": "Texto personalizado",
        "date": "Fecha",
        "upload photo": "Subir foto",
        "upload your photo": "Sube tu foto",
        "small": "Pequeño",
        "medium": "Mediano",
        "large": "Grande",
        "red": "Rojo",
        "blue": "Azul",
        "pink": "Rosa",
        "white": "Blanco",
        "black": "Negro",
        "green": "Verde",
        "yellow": "Amarillo",
        "purple": "Morado",
        "silver": "Plata",
        "gold": "Oro",
    },
    "it": {
        "size": "Taglia",
        "color": "Colore",
        "colour": "Colore",
        "print color": "Colore di stampa",
        "font": "Carattere",
        "choose style": "Scegli stile",
        "custom name": "Nome personalizzato",
        "front name": "Nome anteriore",
        "name": "Nome",
        "date": "Data",
        "upload photo": "Carica foto",
        "small": "Piccolo",
        "medium": "Medio",
        "large": "Grande",
        "red": "Rosso",
        "blue": "Blu",
        "pink": "Rosa",
        "white": "Bianco",
        "black": "Nero",
        "green": "Verde",
        "yellow": "Giallo",
        "purple": "Viola",
        "silver": "Argento",
        "gold": "Oro",
    },
    "pt": {
        "size": "Tamanho",
        "color": "Cor",
        "colour": "Cor",
        "print color": "Cor da impressão",
        "font": "Fonte",
        "choose style": "Escolher estilo",
        "custom name": "Nome personalizado",
        "front name": "Nome frontal",
        "name": "Nome",
        "date": "Data",
        "upload photo": "Enviar foto",
        "small": "Pequeno",
        "medium": "Médio",
        "large": "Grande",
        "red": "Vermelho",
        "blue": "Azul",
        "pink": "Rosa",
        "white": "Branco",
        "black": "Preto",
        "green": "Verde",
        "yellow": "Amarelo",
        "purple": "Roxo",
        "silver": "Prata",
        "gold": "Dourado",
    },
    "nl": {
        "size": "Maat",
        "color": "Kleur",
        "colour": "Kleur",
        "print color": "Drukkleur",
        "font": "Lettertype",
        "choose style": "Kies stijl",
        "custom name": "Eigen naam",
        "front name": "Naam (voorkant)",
        "name": "Naam",
        "date": "Datum",
        "upload photo": "Foto uploaden",
        "small": "Klein",
        "medium": "Middel",
        "large": "Groot",
        "red": "Rood",
        "blue": "Blauw",
        "pink": "Roze",
        "white": "Wit",
        "black": "Zwart",
        "green": "Groen",
        "yellow": "Geel",
        "purple": "Paars",
        "silver": "Zilver",
        "gold": "Goud",
    },
    "pl": {
        "size": "Rozmiar",
        "color": "Kolor",
        "colour": "Kolor",
        "print color": "Kolor nadruku",
        "font": "Czcionka",
        "choose style": "Wybierz styl",
        "custom name": "Własne imię",
        "front name": "Imię (przód)",
        "name": "Imię",
        "date": "Data",
        "upload photo": "Prześlij zdjęcie",
        "small": "Mały",
        "medium": "Średni",
        "large": "Duży",
        "red": "Czerwony",
        "blue": "Niebieski",
        "pink": "Różowy",
        "white": "Biały",
        "black": "Czarny",
        "green": "Zielony",
        "yellow": "Żółty",
        "purple": "Fioletowy",
        "silver": "Srebrny",
        "gold": "Złoty",
    },
    "ja": {
        "size": "サイズ",
        "color": "カラー",
        "colour": "カラー",
        "print color": "プリントカラー",
        "font": "フォント",
        "choose style": "スタイルを選択",
        "custom name": "お名前",
        "front name": "お名前（表面）",
        "name": "お名前",
        "date": "日付",
        "upload photo": "写真をアップロード",
        "small": "S（小）",
        "medium": "M（中）",
        "large": "L（大）",
        "red": "レッド",
        "blue": "ブルー",
        "pink": "ピンク",
        "white": "ホワイト",
        "black": "ブラック",
        "green": "グリーン",
        "yellow": "イエロー",
        "purple": "パープル",
        "silver": "シルバー",
        "gold": "ゴールド",
    },
    "ko": {
        "size": "사이즈",
        "color": "색상",
        "colour": "색상",
        "font": "글꼴",
        "choose style": "스타일 선택",
        "custom name": "맞춤 이름",
        "front name": "이름 (앞면)",
        "name": "이름",
        "date": "날짜",
        "upload photo": "사진 업로드",
        "small": "소 (S)",
        "medium": "중 (M)",
        "large": "대 (L)",
        "red": "레드",
        "blue": "블루",
        "pink": "핑크",
        "white": "화이트",
        "black": "블랙",
        "green": "그린",
        "yellow": "옐로우",
        "purple": "퍼플",
        "silver": "실버",
        "gold": "골드",
    },
    "zh-CN": {
        "size": "尺寸",
        "color": "颜色",
        "colour": "颜色",
        "print color": "印刷颜色",
        "font": "字体",
        "choose style": "选择款式",
        "custom name": "定制姓名",
        "front name": "正面姓名",
        "name": "姓名",
        "date": "日期",
        "upload photo": "上传照片",
        "small": "小号",
        "medium": "中号",
        "large": "大号",
        "red": "红色",
        "blue": "蓝色",
        "pink": "粉色",
        "white": "白色",
        "black": "黑色",
        "green": "绿色",
        "yellow": "黄色",
        "purple": "紫色",
        "silver": "银色",
        "gold": "金色",
    },
    "zh-TW": {
        "size": "尺寸",
        "color": "顏色",
        "colour": "顏色",
        "print color": "印刷顏色",
        "font": "字體",
        "choose style": "選擇款式",
        "custom name": "客製姓名",
        "front name": "正面姓名",
        "name": "姓名",
        "date": "日期",
        "upload photo": "上傳照片",
        "small": "小號",
        "medium": "中號",
        "large": "大號",
        "red": "紅色",
        "blue": "藍色",
        "pink": "粉色",
        "white": "白色",
        "black": "黑色",
        "green": "綠色",
        "yellow": "黃色",
        "purple": "紫色",
        "silver": "銀色",
        "gold": "金色",
    },
}


def _iter_resource_category_entries(artwork: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any], List[Any]]]:
    """Flatten flat, nested-children, or 2D-wrapped clipart_categories / resource entries.

    Returns mutable (top_key, cat_dict, items_list) tuples supporting BOTH:
      - Flat category dict: {"id": 101, "pid": 100, "name": "Cat Pose", "list": [...]}
      - Shoppaas 2D resource wrapper: [[{"type": "clipart", "category": {"id": 101, "pid": 100, "name": "..."}, "list": [...]}]]
    """
    out: List[Tuple[str, Dict[str, Any], List[Any]]] = []

    def _walk(top_key: str, node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _walk(top_key, item)
        elif isinstance(node, dict):
            cat_dict = node.get("category") if isinstance(node.get("category"), dict) else node
            items = (
                node.get("list")
                if isinstance(node.get("list"), list)
                else (cat_dict.get("list") if isinstance(cat_dict.get("list"), list) else [])
            )
            if _is_pos_int(cat_dict.get("id")):
                out.append((top_key, cat_dict, items))
            if isinstance(node.get("children"), list):
                _walk(top_key, node["children"])

    for top_key in ("clipart_categories", "resource"):
        raw_val = artwork.get(top_key)
        if raw_val is not None:
            _walk(top_key, raw_val)
    return out


def _expand_clipart_category_ids(all_cats: Sequence[Dict[str, Any]], root_ids: Set[int]) -> Set[int]:
    """Iteratively expand nested clipart_categories / resource trees to arbitrary depth (cycle-safe)."""
    expanded: Set[int] = set(root_ids)
    changed = True
    while changed:
        changed = False
        for c in all_cats:
            pid = c.get("pid")
            cid = c.get("id")
            if _is_pos_int(pid) and pid in expanded and _is_pos_int(cid) and cid not in expanded:
                expanded.add(cid)
                changed = True
    return expanded


def _find_manifest_info(infos: List[zipfile.ZipInfo]) -> Optional[zipfile.ZipInfo]:
    for info in infos:
        low = info.filename.replace("\\", "/").lstrip("/").lower()
        if low == "uploads/custom/export/info.txt" or low == "artwork.json":
            return info
    for info in infos:
        low = info.filename.replace("\\", "/").lstrip("/").lower()
        if low.endswith("/info.txt") or low.endswith(".json"):
            return info
    return None


def _is_layer_internal_or_hidden(layer: Dict[str, Any], schema_layer: Optional[Dict[str, Any]]) -> bool:
    if layer.get("visible") is False:
        return True
    ltype = str(layer.get("type") or "")
    title = str(layer.get("title") or (schema_layer.get("label") if isinstance(schema_layer, dict) else "") or "")
    if INTERNAL_CONTROL_TITLE_RE.search(title):
        return True
    eff_hidden, _, _ = _extract_layer_hidden_control_info(layer, schema_layer)
    prim = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
    if prim and prim in eff_hidden:
        return True
    return False


def _is_machine_slug_or_non_text(src: str, kind: str) -> bool:
    if NUMERIC_OR_SYMBOL_ONLY_RE.match(src):
        return True
    if kind in ("option_choice", "clipart_choice", "clipart_category") and MACHINE_SLUG_RE.match(src):
        return True
    return False


def _record_entry(
    entries: Dict[str, Dict[str, Any]],
    skipped_machine_slugs: List[str],
    source_text: Any,
    kind: str,
    location: str,
    glossary: Dict[str, str],
    prefill_builtin: bool,
) -> None:
    if not isinstance(source_text, str):
        return
    src = source_text.strip()
    if not src:
        return
    if _is_machine_slug_or_non_text(src, kind):
        if src not in skipped_machine_slugs:
            skipped_machine_slugs.append(src)
        return
    if src not in entries:
        suggested = glossary.get(src.lower(), "") if prefill_builtin else ""
        entries[src] = {
            "source": src,
            "translation": suggested,
            "kind": kind,
            "locations": [location],
            "status": "prefilled" if suggested else "todo",
        }
    else:
        if location not in entries[src]["locations"]:
            entries[src]["locations"].append(location)


def extract_translatable_strings_from_doc(
    raw_doc: Dict[str, Any],
    target_locale: str,
    prefill_builtin: bool = False,
) -> Dict[str, Any]:
    """Extract strictly safe buyer-facing strings from a parsed Pixozy manifest."""
    norm_loc = normalize_locale(target_locale) or target_locale
    glossary = BUILTIN_POD_GLOSSARY.get(norm_loc, {})
    fmt, artwork, canonical_schema = unwrap_pixozy_manifest(raw_doc)

    entries: Dict[str, Dict[str, Any]] = {}
    skipped_internal: List[str] = []
    skipped_machine_slugs: List[str] = []

    def rec(source_text: Any, kind: str, location: str) -> None:
        _record_entry(entries, skipped_machine_slugs, source_text, kind, location, glossary, prefill_builtin)

    # 1. Model display names
    if isinstance(artwork, dict) and artwork.get("name"):
        rec(artwork.get("name"), "model_name", "artwork.name")
    if isinstance(raw_doc.get("pixozy"), dict) and raw_doc["pixozy"].get("name"):
        rec(raw_doc["pixozy"].get("name"), "model_name", "pixozy.name")
    if isinstance(canonical_schema, dict) and canonical_schema.get("name"):
        rec(canonical_schema.get("name"), "model_name", "pixozy.schema.name")

    schema_layers_by_id: Dict[str, Dict[str, Any]] = {}
    if isinstance(canonical_schema, dict) and isinstance(canonical_schema.get("layers"), list):
        for sl in canonical_schema["layers"]:
            if isinstance(sl, dict) and sl.get("id") is not None:
                schema_layers_by_id[str(sl["id"])] = sl

    if fmt == "canonical_pixozy_schema" and isinstance(canonical_schema, dict):
        for sl in canonical_schema.get("layers") or []:
            if not isinstance(sl, dict):
                continue
            lid = str(sl.get("id", ""))
            ltype = str(sl.get("type") or "")
            label = str(sl.get("label") or "")
            hc = {s for s in (sl.get("hiddenControls") or []) if isinstance(s, str)}
            prim = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
            cfg = _as_dict(sl.get("config"))
            if sl.get("visible") is False or INTERNAL_CONTROL_TITLE_RE.search(label):
                skipped_internal.append(f"Layer {lid} ({label})")
                continue
            if prim and prim in hc:
                if ltype in ("text", "paragraph"):
                    rec(_as_dict(cfg.get("text")).get("defaultValue"), "canvas_static_text", f"schema.layer[{lid}].defaultValue")
                else:
                    skipped_internal.append(f"Layer {lid} ({label})")
                continue
            rec(label, "buyer_label", f"schema.layer[{lid}].label")
            rec(sl.get("placeholder"), "buyer_hint", f"schema.layer[{lid}].placeholder")
            rec(sl.get("helpText"), "buyer_hint", f"schema.layer[{lid}].helpText")
            if ltype == "option":
                for opt in (_as_dict(cfg.get("option")).get("options") or []):
                    if isinstance(opt, dict):
                        rec(opt.get("name"), "option_choice", f"schema.layer[{lid}].option[{opt.get('id')}]")
            elif ltype in ("text", "paragraph"):
                rec(_as_dict(cfg.get("text")).get("defaultValue"), "sample_text", f"schema.layer[{lid}].defaultValue")
            elif ltype == "aiPreview":
                rec(_as_dict(cfg.get("aiPreview")).get("remark"), "buyer_hint", f"schema.layer[{lid}].config.aiPreview.remark")
            elif ltype == "multiImage":
                rec(_as_dict(cfg.get("multiImage")).get("remark"), "buyer_hint", f"schema.layer[{lid}].config.multiImage.remark")
    elif isinstance(artwork, dict):
        visible_clipart_cat_ids: Set[int] = set()
        templates = artwork.get("templates") if isinstance(artwork.get("templates"), list) else []
        for t_idx, tpl in enumerate(templates):
            if not isinstance(tpl, dict) or not isinstance(tpl.get("layers"), list):
                continue
            for layer in tpl["layers"]:
                if not isinstance(layer, dict):
                    continue
                lid = str(layer.get("id", ""))
                ltype = str(layer.get("type") or "")
                title = str(layer.get("title") or "")
                prop = _as_dict(layer.get("property"))
                tools = _as_dict(layer.get("tools"))
                sl = schema_layers_by_id.get(lid) if t_idx == 0 else None

                # Static rendered canvas text (option=0, visible on preview/production): translate ONLY canvas text, not internal title
                is_static_canvas_text = (
                    ltype in ("text", "paragraph")
                    and layer.get("visible") is not False
                    and not INTERNAL_CONTROL_TITLE_RE.search(title)
                    and _as_dict(
                        prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph")
                    ).get("option", 1) in (0, "0")
                    and (
                        _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph")).get("previewShow", True) is not False
                        or _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph")).get("renderToCanvas", True) is not False
                    )
                )
                if is_static_canvas_text:
                    bt_key = "base_" + ltype
                    ind_key = "individuation_" + ltype
                    rec(_as_dict(prop.get(bt_key)).get("text"), "canvas_static_text", f"T{t_idx}:Layer[{lid}].{bt_key}.text")
                    rec(_as_dict(prop.get(ind_key)).get("defaultValue"), "canvas_static_text", f"T{t_idx}:Layer[{lid}].{ind_key}.defaultValue")
                    rec(tools.get("text"), "canvas_static_text", f"T{t_idx}:Layer[{lid}].tools.text")
                    rec(_as_dict(_as_dict(_as_dict(prop.get("pixozy")).get("config")).get("text")).get("defaultValue"), "canvas_static_text", f"T{t_idx}:Layer[{lid}].property.pixozy.config.text.defaultValue")
                    if isinstance(sl, dict):
                        rec(_as_dict(_as_dict(sl.get("config")).get("text")).get("defaultValue"), "canvas_static_text", f"schema.layer[{lid}].config.text.defaultValue")
                    continue

                if _is_layer_internal_or_hidden(layer, sl):
                    skipped_internal.append(f"T{t_idx}:Layer {lid} ({title})")
                    continue

                is_shared = _as_dict(prop.get("anotherLayer")).get("layer") is not None or (
                    isinstance(sl, dict) and bool(sl.get("sharedSourceLayerId"))
                )
                is_editable_text = ltype in ("text", "paragraph") and _as_dict(
                    prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph")
                ).get("option", 1) not in (0, "0")
                img_opt = _as_dict(prop.get("individuation_image")).get("option") if ltype == "image" else None
                is_buyer_field = (
                    (ltype == "option")
                    or is_editable_text
                    or (ltype == "image" and img_opt in (1, 2, 3))
                    or (ltype == "calendar")
                    or (ltype == "aiPreview")
                    or (ltype == "multiImage")
                )

                if is_buyer_field and not is_shared:
                    rec(title, "buyer_label", f"T{t_idx}:Layer[{lid}].title")
                    p_meta = _as_dict(prop.get("pixozy"))
                    rec(p_meta.get("label"), "buyer_label", f"T{t_idx}:Layer[{lid}].property.pixozy.label")
                    rec(p_meta.get("placeholder"), "buyer_hint", f"T{t_idx}:Layer[{lid}].property.pixozy.placeholder")
                    rec(p_meta.get("helpText"), "buyer_hint", f"T{t_idx}:Layer[{lid}].property.pixozy.helpText")
                    if isinstance(sl, dict):
                        rec(sl.get("label"), "buyer_label", f"schema.layer[{lid}].label")
                        rec(sl.get("placeholder"), "buyer_hint", f"schema.layer[{lid}].placeholder")
                        rec(sl.get("helpText"), "buyer_hint", f"schema.layer[{lid}].helpText")

                if ltype in ("text", "paragraph") and is_editable_text:
                    bt_key = "base_text" if ltype == "text" else "base_paragraph"
                    ind_key = "individuation_text" if ltype == "text" else "individuation_paragraph"
                    bt = _as_dict(prop.get(bt_key))
                    ind = _as_dict(prop.get(ind_key))
                    if not is_shared:
                        rec(ind.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].{ind_key}.title")
                        rec(ind.get("toggleTitle"), "buyer_label", f"T{t_idx}:Layer[{lid}].{ind_key}.toggleTitle")
                        rec(ind.get("placeholder"), "buyer_hint", f"T{t_idx}:Layer[{lid}].{ind_key}.placeholder")
                        rec(ind.get("helpText"), "buyer_hint", f"T{t_idx}:Layer[{lid}].{ind_key}.helpText")
                        rec(ind.get("remark"), "buyer_hint", f"T{t_idx}:Layer[{lid}].{ind_key}.remark")
                    rec(bt.get("text"), "sample_text", f"T{t_idx}:Layer[{lid}].{bt_key}.text")
                    rec(tools.get("text"), "sample_text", f"T{t_idx}:Layer[{lid}].tools.text")
                    rec(ind.get("defaultValue"), "sample_text", f"T{t_idx}:Layer[{lid}].{ind_key}.defaultValue")
                    rec(_as_dict(_as_dict(_as_dict(prop.get("pixozy")).get("config")).get("text")).get("defaultValue"), "sample_text", f"T{t_idx}:Layer[{lid}].property.pixozy.config.text.defaultValue")
                    if isinstance(sl, dict):
                        rec(_as_dict(_as_dict(sl.get("config")).get("text")).get("defaultValue"), "sample_text", f"schema.layer[{lid}].config.text.defaultValue")
                elif ltype == "option":
                    bo = _as_dict(prop.get("base_option"))
                    rec(bo.get("text"), "buyer_label", f"T{t_idx}:Layer[{lid}].base_option.text")
                    apidata = _as_dict(bo.get("category")).get("apidata")
                    if isinstance(apidata, list):
                        for item in apidata:
                            if isinstance(item, dict):
                                rec(item.get("name"), "option_choice", f"T{t_idx}:Layer[{lid}].option[{item.get('id')}]")
                    config = _as_dict(_as_dict(prop.get("pixozy")).get("config"))
                    for opt in _as_dict(config.get("option")).get("options") or []:
                        if isinstance(opt, dict):
                            rec(opt.get("name"), "option_choice", f"T{t_idx}:Layer[{lid}].property.pixozy.option[{opt.get('id')}]")
                    if isinstance(sl, dict):
                        for opt in (_as_dict(_as_dict(sl.get("config")).get("option")).get("options") or []):
                            if isinstance(opt, dict):
                                rec(opt.get("name"), "option_choice", f"schema.layer[{lid}].option[{opt.get('id')}]")
                elif ltype == "image" and img_opt in (1, 2, 3):
                    inv = _as_dict(prop.get("individuation_image"))
                    rec(inv.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].individuation_image.title")
                    rec(inv.get("toggleTitle"), "buyer_label", f"T{t_idx}:Layer[{lid}].individuation_image.toggleTitle")
                    if img_opt == 1:
                        cl = _as_dict(prop.get("clipart"))
                        rec(cl.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].clipart.title")
                        rec(cl.get("placeholder"), "buyer_hint", f"T{t_idx}:Layer[{lid}].clipart.placeholder")
                        cat = _as_dict(cl.get("category"))
                        if _is_pos_int(cat.get("valueCategoryId")):
                            visible_clipart_cat_ids.add(cat["valueCategoryId"])
                        for item in (cat.get("apidata") if isinstance(cat.get("apidata"), list) else []):
                            if isinstance(item, dict):
                                rec(item.get("name"), "clipart_choice", f"T{t_idx}:Layer[{lid}].clipart[{item.get('id')}]")
                    elif img_opt == 2:
                        cg = _as_dict(prop.get("clipartGroup"))
                        rec(cg.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].clipartGroup.title")
                        rec(cg.get("placeholder"), "buyer_hint", f"T{t_idx}:Layer[{lid}].clipartGroup.placeholder")
                        root_cid = _as_dict(cg.get("group")).get("valueCategoryId")
                        if _is_pos_int(root_cid):
                            visible_clipart_cat_ids.add(root_cid)
                    elif img_opt == 3:
                        iu = _as_dict(prop.get("imageUpload"))
                        rec(iu.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].imageUpload.title")
                        rec(iu.get("uploadRemark"), "buyer_hint", f"T{t_idx}:Layer[{lid}].imageUpload.uploadRemark")
                elif ltype == "calendar":
                    cal = _as_dict(prop.get("calendar"))
                    rec(cal.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].calendar.title")
                    rec(cal.get("toggleTitle"), "buyer_label", f"T{t_idx}:Layer[{lid}].calendar.toggleTitle")
                elif ltype == "aiPreview":
                    aip = _as_dict(prop.get("ai_preview"))
                    rec(aip.get("title"), "buyer_label", f"T{t_idx}:Layer[{lid}].ai_preview.title")
                    rec(aip.get("remark"), "buyer_hint", f"T{t_idx}:Layer[{lid}].ai_preview.remark")
                    p_aip = _as_dict(_as_dict(_as_dict(prop.get("pixozy")).get("config")).get("aiPreview"))
                    rec(p_aip.get("remark"), "buyer_hint", f"T{t_idx}:Layer[{lid}].property.pixozy.config.aiPreview.remark")
                    if isinstance(sl, dict):
                        sl_aip = _as_dict(_as_dict(sl.get("config")).get("aiPreview"))
                        rec(sl_aip.get("remark"), "buyer_hint", f"schema.layer[{lid}].config.aiPreview.remark")
                elif ltype == "multiImage":
                    mi = _as_dict(prop.get("multi_image"))
                    rec(mi.get("text"), "buyer_label", f"T{t_idx}:Layer[{lid}].multi_image.text")
                    rec(mi.get("remark"), "buyer_hint", f"T{t_idx}:Layer[{lid}].multi_image.remark")

        # Also extract visible clipart_categories / resource category & choice names (supports flat + 2D wrappers)
        cat_entries = _iter_resource_category_entries(artwork)
        expanded_cat_ids = _expand_clipart_category_ids([c for _tk, c, _items in cat_entries], visible_clipart_cat_ids)
        for tk, c, items in cat_entries:
            cid = c.get("id")
            if not _is_pos_int(cid) or cid not in expanded_cat_ids:
                continue
            rec(c.get("name"), "clipart_category", f"{tk}[{cid}].name")
            for item in items:
                if isinstance(item, dict):
                    rec(item.get("name"), "clipart_choice", f"{tk}[{cid}].list[{item.get('id')}].name")

    entries_list = list(entries.values())
    prefilled_count = sum(1 for e in entries_list if e["translation"])
    return {
        "schema_version": "1.0",
        "skill_version": read_skill_version(),
        "format": fmt,
        "target_locale": norm_loc,
        "total_strings": len(entries_list),
        "prefilled_count": prefilled_count,
        "todo_count": len(entries_list) - prefilled_count,
        "skipped_internal_layers": skipped_internal,
        "skipped_machine_slugs": skipped_machine_slugs,
        "instructions": (
            "Translate each entry's 'translation' field into target_locale (idiomatic native copy). "
            "Leave 'source' untouched. Preserve any {placeholder} braces verbatim. "
            "IDs, engine enums, hidden internal layers, AI prompts, and /uploads/... paths are automatically protected."
        ),
        "entries": entries_list,
    }


def _load_translation_map(payload: Any) -> Tuple[Dict[str, str], Optional[str]]:
    """Parse either an extract-generated JSON doc or a simple {source: translation} dict."""
    target_loc: Optional[str] = None
    mapping: Dict[str, str] = {}
    if isinstance(payload, dict) and isinstance(payload.get("entries"), list):
        if isinstance(payload.get("target_locale"), str):
            target_loc = payload["target_locale"]
        for item in payload["entries"]:
            if isinstance(item, dict) and isinstance(item.get("source"), str) and isinstance(item.get("translation"), str):
                src = item["source"].strip()
                dst = item["translation"].strip()
                if src and dst:
                    mapping[src] = dst
    elif isinstance(payload, dict):
        for k, v in payload.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                mapping[k.strip()] = v.strip()
    else:
        raise ValueError("Translations JSON must be an extract document with 'entries' or a {source: translation} object")
    return mapping, target_loc


def _validate_brace_tokens(mapping: Dict[str, str]) -> List[str]:
    errs: List[str] = []
    for src, dst in mapping.items():
        src_tokens = sorted(BRACE_TOKEN_RE.findall(src))
        dst_tokens = sorted(BRACE_TOKEN_RE.findall(dst))
        if src_tokens != dst_tokens:
            errs.append(f"Placeholder mismatch in translation for {src!r}: expected tokens {src_tokens}, got {dst_tokens}")
    return errs


def _translate_field(
    obj: Dict[str, Any], key: str, mapping: Dict[str, str], stats: Dict[str, int], *, kind: str = ""
) -> Optional[Tuple[str, str]]:
    val = obj.get(key)
    if not isinstance(val, str):
        return None
    src = val.strip()
    if _is_machine_slug_or_non_text(src, kind):
        return None
    if src in mapping and mapping[src] != val:
        obj[key] = mapping[src]
        stats["fields_updated"] += 1
        return src, mapping[src]
    return None


def _sync_ai_preview_prompt_tokens(
    prompt: Any,
    renamed_aliases: Dict[str, str],
    stats: Dict[str, int],
) -> Any:
    """Update {OldLabel} -> {NewLabel} tokens inside aiPreview prompts without touching English prompt prose."""
    if not isinstance(prompt, str) or not prompt or not renamed_aliases:
        return prompt

    def _repl(match: re.Match[str]) -> str:
        tok = match.group(1).strip()
        if not tok or tok.isdigit() or tok == "当前上传图片":
            return match.group(0)
        new_tok = renamed_aliases.get(tok)
        if new_tok and new_tok != tok:
            stats["ai_prompt_tokens_synced"] += 1
            return "{" + new_tok + "}"
        return match.group(0)

    return AI_PREVIEW_PLACEHOLDER_RE.sub(_repl, prompt)


def apply_translations_to_doc(
    raw_doc: Dict[str, Any],
    mapping: Dict[str, str],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Non-destructively apply translations to safe buyer-facing fields in a Pixozy manifest."""
    brace_errs = _validate_brace_tokens(mapping)
    if brace_errs:
        raise ValueError("; ".join(brace_errs))

    doc = copy.deepcopy(raw_doc)
    fmt, artwork, canonical_schema = unwrap_pixozy_manifest(doc)
    stats: Dict[str, int] = {
        "fields_updated": 0,
        "condition_strings_synced": 0,
        "ai_prompt_tokens_synced": 0,
    }
    renamed_option_names_by_layer: Dict[str, Dict[str, str]] = {}
    renamed_schema_prompt_aliases: Dict[str, str] = {}

    if isinstance(artwork, dict):
        _translate_field(artwork, "name", mapping, stats)
    if isinstance(doc.get("pixozy"), dict):
        _translate_field(doc["pixozy"], "name", mapping, stats)
    if isinstance(canonical_schema, dict):
        _translate_field(canonical_schema, "name", mapping, stats)

    schema_layers_by_id: Dict[str, Dict[str, Any]] = {}
    if isinstance(canonical_schema, dict) and isinstance(canonical_schema.get("layers"), list):
        for sl in canonical_schema["layers"]:
            if isinstance(sl, dict) and sl.get("id") is not None:
                schema_layers_by_id[str(sl["id"])] = sl

    if fmt == "canonical_pixozy_schema" and isinstance(canonical_schema, dict):
        for sl in canonical_schema.get("layers") or []:
            if not isinstance(sl, dict):
                continue
            lid = str(sl.get("id", ""))
            ltype = str(sl.get("type") or "")
            label = str(sl.get("label") or "")
            hc = {s for s in (sl.get("hiddenControls") or []) if isinstance(s, str)}
            prim = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
            cfg = _as_dict(sl.get("config"))
            if sl.get("visible") is False or INTERNAL_CONTROL_TITLE_RE.search(label):
                continue
            if prim and prim in hc:
                if ltype in ("text", "paragraph"):
                    txt_cfg = cfg.get("text")
                    if isinstance(txt_cfg, dict):
                        _translate_field(txt_cfg, "defaultValue", mapping, stats)
                continue
            res_lbl = _translate_field(sl, "label", mapping, stats)
            if res_lbl:
                renamed_schema_prompt_aliases[res_lbl[0]] = res_lbl[1]
            _translate_field(sl, "placeholder", mapping, stats)
            _translate_field(sl, "helpText", mapping, stats)
            if ltype == "option":
                for opt in (_as_dict(cfg.get("option")).get("options") or []):
                    if isinstance(opt, dict):
                        res = _translate_field(opt, "name", mapping, stats, kind="option_choice")
                        if res:
                            renamed_option_names_by_layer.setdefault(lid, {})[res[0]] = res[1]
            elif ltype in ("text", "paragraph"):
                txt_cfg = cfg.get("text")
                if isinstance(txt_cfg, dict):
                    _translate_field(txt_cfg, "defaultValue", mapping, stats)
            elif ltype == "aiPreview":
                aip_cfg = cfg.get("aiPreview")
                if isinstance(aip_cfg, dict):
                    _translate_field(aip_cfg, "remark", mapping, stats)
            elif ltype == "multiImage":
                mi_cfg = cfg.get("multiImage")
                if isinstance(mi_cfg, dict):
                    _translate_field(mi_cfg, "remark", mapping, stats)
        if renamed_schema_prompt_aliases:
            for sl in canonical_schema.get("layers") or []:
                if not isinstance(sl, dict) or sl.get("type") != "aiPreview":
                    continue
                aip_cfg = _as_dict(sl.get("config")).get("aiPreview")
                if isinstance(aip_cfg, dict) and isinstance(aip_cfg.get("prompt"), str):
                    aip_cfg["prompt"] = _sync_ai_preview_prompt_tokens(
                        aip_cfg["prompt"], renamed_schema_prompt_aliases, stats
                    )
    elif isinstance(artwork, dict):
        visible_clipart_cat_ids: Set[int] = set()
        templates = artwork.get("templates") if isinstance(artwork.get("templates"), list) else []
        for t_idx, tpl in enumerate(templates):
            if not isinstance(tpl, dict) or not isinstance(tpl.get("layers"), list):
                continue
            tpl_renamed_prompt_aliases: Dict[str, str] = {}
            for layer in tpl["layers"]:
                if not isinstance(layer, dict):
                    continue
                lid = str(layer.get("id", ""))
                ltype = str(layer.get("type") or "")
                prop = _as_dict(layer.get("property"))
                tools = _as_dict(layer.get("tools"))
                sl = schema_layers_by_id.get(lid) if t_idx == 0 else None

                title = str(layer.get("title") or "")
                is_static_canvas_text = (
                    ltype in ("text", "paragraph")
                    and layer.get("visible") is not False
                    and not INTERNAL_CONTROL_TITLE_RE.search(title)
                    and _as_dict(
                        prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph")
                    ).get("option", 1) in (0, "0")
                    and (
                        _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph")).get("previewShow", True) is not False
                        or _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph")).get("renderToCanvas", True) is not False
                    )
                )
                if is_static_canvas_text:
                    bt_obj = prop.get("base_" + ltype)
                    if isinstance(bt_obj, dict):
                        _translate_field(bt_obj, "text", mapping, stats)
                    _translate_field(_as_dict(prop.get("individuation_" + ltype)), "defaultValue", mapping, stats)
                    if isinstance(tools, dict):
                        _translate_field(tools, "text", mapping, stats)
                    p_txt = _as_dict(_as_dict(prop.get("pixozy")).get("config")).get("text")
                    if isinstance(p_txt, dict):
                        _translate_field(p_txt, "defaultValue", mapping, stats)
                    if isinstance(sl, dict):
                        sl_txt = _as_dict(sl.get("config")).get("text")
                        if isinstance(sl_txt, dict):
                            _translate_field(sl_txt, "defaultValue", mapping, stats)
                    continue

                if _is_layer_internal_or_hidden(layer, sl):
                    continue

                old_prompt_label = _resolve_ai_preview_layer_prompt_label(layer) if ltype != "aiPreview" else ""

                is_shared = _as_dict(prop.get("anotherLayer")).get("layer") is not None or (
                    isinstance(sl, dict) and bool(sl.get("sharedSourceLayerId"))
                )
                is_editable_text = ltype in ("text", "paragraph") and _as_dict(
                    prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph")
                ).get("option", 1) not in (0, "0")
                img_opt = _as_dict(prop.get("individuation_image")).get("option") if ltype == "image" else None
                is_buyer_field = (
                    (ltype == "option")
                    or is_editable_text
                    or (ltype == "image" and img_opt in (1, 2, 3))
                    or (ltype == "calendar")
                    or (ltype == "aiPreview")
                    or (ltype == "multiImage")
                )

                if is_buyer_field and not is_shared:
                    res_t = _translate_field(layer, "title", mapping, stats)
                    if res_t and ltype != "aiPreview":
                        tpl_renamed_prompt_aliases[res_t[0]] = res_t[1]
                    p_meta = prop.get("pixozy")
                    if isinstance(p_meta, dict):
                        res_pl = _translate_field(p_meta, "label", mapping, stats)
                        if res_pl and ltype != "aiPreview":
                            tpl_renamed_prompt_aliases[res_pl[0]] = res_pl[1]
                        _translate_field(p_meta, "placeholder", mapping, stats)
                        _translate_field(p_meta, "helpText", mapping, stats)
                    if isinstance(sl, dict):
                        res_sl = _translate_field(sl, "label", mapping, stats)
                        if res_sl and ltype != "aiPreview":
                            tpl_renamed_prompt_aliases[res_sl[0]] = res_sl[1]
                        _translate_field(sl, "placeholder", mapping, stats)
                        _translate_field(sl, "helpText", mapping, stats)

                if ltype in ("text", "paragraph") and is_editable_text:
                    bt_key = "base_text" if ltype == "text" else "base_paragraph"
                    ind_key = "individuation_text" if ltype == "text" else "individuation_paragraph"
                    bt_obj = prop.get(bt_key)
                    if isinstance(bt_obj, dict):
                        _translate_field(bt_obj, "text", mapping, stats)
                    ind = prop.get(ind_key)
                    if isinstance(ind, dict):
                        if not is_shared:
                            res_it = _translate_field(ind, "title", mapping, stats)
                            if res_it:
                                tpl_renamed_prompt_aliases[res_it[0]] = res_it[1]
                            _translate_field(ind, "toggleTitle", mapping, stats)
                            _translate_field(ind, "placeholder", mapping, stats)
                            _translate_field(ind, "helpText", mapping, stats)
                            _translate_field(ind, "remark", mapping, stats)
                        _translate_field(ind, "defaultValue", mapping, stats)
                    if isinstance(tools, dict):
                        _translate_field(tools, "text", mapping, stats)
                    p_txt = _as_dict(_as_dict(prop.get("pixozy")).get("config")).get("text")
                    if isinstance(p_txt, dict):
                        _translate_field(p_txt, "defaultValue", mapping, stats)
                    if isinstance(sl, dict):
                        sl_txt = _as_dict(sl.get("config")).get("text")
                        if isinstance(sl_txt, dict):
                            _translate_field(sl_txt, "defaultValue", mapping, stats)
                elif ltype == "option":
                    bo = prop.get("base_option")
                    if isinstance(bo, dict):
                        res_bo = _translate_field(bo, "text", mapping, stats)
                        if res_bo:
                            tpl_renamed_prompt_aliases[res_bo[0]] = res_bo[1]
                        apidata = _as_dict(bo.get("category")).get("apidata")
                        if isinstance(apidata, list):
                            for item in apidata:
                                if isinstance(item, dict):
                                    res = _translate_field(item, "name", mapping, stats, kind="option_choice")
                                    if res:
                                        renamed_option_names_by_layer.setdefault(lid, {})[res[0]] = res[1]
                    p_meta = prop.get("pixozy")
                    if isinstance(p_meta, dict):
                        for opt in (_as_dict(_as_dict(p_meta.get("config")).get("option")).get("options") or []):
                            if isinstance(opt, dict):
                                res = _translate_field(opt, "name", mapping, stats, kind="option_choice")
                                if res:
                                    renamed_option_names_by_layer.setdefault(lid, {})[res[0]] = res[1]
                    if isinstance(sl, dict):
                        for opt in (_as_dict(_as_dict(sl.get("config")).get("option")).get("options") or []):
                            if isinstance(opt, dict):
                                res = _translate_field(opt, "name", mapping, stats, kind="option_choice")
                                if res:
                                    renamed_option_names_by_layer.setdefault(lid, {})[res[0]] = res[1]
                elif ltype == "image" and img_opt in (1, 2, 3):
                    inv = prop.get("individuation_image")
                    if isinstance(inv, dict):
                        res_inv = _translate_field(inv, "title", mapping, stats)
                        if res_inv:
                            tpl_renamed_prompt_aliases[res_inv[0]] = res_inv[1]
                        _translate_field(inv, "toggleTitle", mapping, stats)
                    if img_opt == 1:
                        cl = prop.get("clipart")
                        if isinstance(cl, dict):
                            res_cl = _translate_field(cl, "title", mapping, stats)
                            if res_cl:
                                tpl_renamed_prompt_aliases[res_cl[0]] = res_cl[1]
                            _translate_field(cl, "placeholder", mapping, stats)
                            cat = _as_dict(cl.get("category"))
                            if _is_pos_int(cat.get("valueCategoryId")):
                                visible_clipart_cat_ids.add(cat["valueCategoryId"])
                            for item in (cat.get("apidata") if isinstance(cat.get("apidata"), list) else []):
                                if isinstance(item, dict):
                                    _translate_field(item, "name", mapping, stats, kind="clipart_choice")
                    elif img_opt == 2:
                        cg = prop.get("clipartGroup")
                        if isinstance(cg, dict):
                            res_cg = _translate_field(cg, "title", mapping, stats)
                            if res_cg:
                                tpl_renamed_prompt_aliases[res_cg[0]] = res_cg[1]
                            _translate_field(cg, "placeholder", mapping, stats)
                            root_cid = _as_dict(cg.get("group")).get("valueCategoryId")
                            if _is_pos_int(root_cid):
                                visible_clipart_cat_ids.add(root_cid)
                    elif img_opt == 3:
                        iu = prop.get("imageUpload")
                        if isinstance(iu, dict):
                            _translate_field(iu, "title", mapping, stats)
                            _translate_field(iu, "uploadRemark", mapping, stats)
                elif ltype == "calendar":
                    cal = prop.get("calendar")
                    if isinstance(cal, dict):
                        res_cal = _translate_field(cal, "title", mapping, stats)
                        if res_cal:
                            tpl_renamed_prompt_aliases[res_cal[0]] = res_cal[1]
                        _translate_field(cal, "toggleTitle", mapping, stats)
                elif ltype == "aiPreview":
                    aip = prop.get("ai_preview")
                    if isinstance(aip, dict):
                        _translate_field(aip, "title", mapping, stats)
                        _translate_field(aip, "remark", mapping, stats)
                    p_aip = _as_dict(_as_dict(prop.get("pixozy")).get("config")).get("aiPreview")
                    if isinstance(p_aip, dict):
                        _translate_field(p_aip, "remark", mapping, stats)
                    if isinstance(sl, dict):
                        sl_aip = _as_dict(sl.get("config")).get("aiPreview")
                        if isinstance(sl_aip, dict):
                            _translate_field(sl_aip, "remark", mapping, stats)
                elif ltype == "multiImage":
                    mi = prop.get("multi_image")
                    if isinstance(mi, dict):
                        res_mi = _translate_field(mi, "text", mapping, stats)
                        if res_mi:
                            tpl_renamed_prompt_aliases[res_mi[0]] = res_mi[1]
                        _translate_field(mi, "remark", mapping, stats)

                if old_prompt_label:
                    new_prompt_label = _resolve_ai_preview_layer_prompt_label(layer)
                    if new_prompt_label and new_prompt_label != old_prompt_label:
                        tpl_renamed_prompt_aliases[old_prompt_label] = new_prompt_label

            # Sync {LayerLabel} tokens inside aiPreview prompts on this template after label translations
            if tpl_renamed_prompt_aliases:
                if t_idx == 0:
                    renamed_schema_prompt_aliases.update(tpl_renamed_prompt_aliases)
                for layer in tpl["layers"]:
                    if not isinstance(layer, dict) or layer.get("type") != "aiPreview":
                        continue
                    l_prop = _as_dict(layer.get("property"))
                    l_aip = l_prop.get("ai_preview")
                    if isinstance(l_aip, dict) and isinstance(l_aip.get("prompt"), str):
                        l_aip["prompt"] = _sync_ai_preview_prompt_tokens(
                            l_aip["prompt"], tpl_renamed_prompt_aliases, stats
                        )
                    p_aip = _as_dict(_as_dict(l_prop.get("pixozy")).get("config")).get("aiPreview")
                    if isinstance(p_aip, dict) and isinstance(p_aip.get("prompt"), str):
                        p_aip["prompt"] = _sync_ai_preview_prompt_tokens(
                            p_aip["prompt"], tpl_renamed_prompt_aliases, stats
                        )

        # Also sync canonical pixozy.schema aiPreview prompts (Admin artwork.json format)
        if renamed_schema_prompt_aliases and isinstance(canonical_schema, dict):
            for sl in canonical_schema.get("layers") or []:
                if not isinstance(sl, dict) or sl.get("type") != "aiPreview":
                    continue
                sl_aip = _as_dict(sl.get("config")).get("aiPreview")
                if isinstance(sl_aip, dict) and isinstance(sl_aip.get("prompt"), str):
                    sl_aip["prompt"] = _sync_ai_preview_prompt_tokens(
                        sl_aip["prompt"], renamed_schema_prompt_aliases, stats
                    )

        # Translate visible clipart_categories / resource entries (supports flat + 2D wrappers)
        cat_entries = _iter_resource_category_entries(artwork)
        expanded_cat_ids = _expand_clipart_category_ids([c for _tk, c, _items in cat_entries], visible_clipart_cat_ids)
        for _tk, c, items in cat_entries:
            cid = c.get("id")
            if not _is_pos_int(cid) or cid not in expanded_cat_ids:
                continue
            _translate_field(c, "name", mapping, stats, kind="clipart_category")
            for item in items:
                if isinstance(item, dict):
                    _translate_field(item, "name", mapping, stats, kind="clipart_choice")

    # Sync any string-matched condition.rules[].values referencing a renamed option choice name
    if renamed_option_names_by_layer and isinstance(canonical_schema, dict):
        for sl in canonical_schema.get("layers") or []:
            if not isinstance(sl, dict) or not isinstance(sl.get("condition"), dict):
                continue
            sc = sl["condition"]
            rules = sc.get("rules") if isinstance(sc.get("rules"), list) else []
            for r in rules:
                if not isinstance(r, dict) or r.get("dependsOnLayerId") is None:
                    continue
                dep_id = str(r["dependsOnLayerId"])
                ren = renamed_option_names_by_layer.get(dep_id)
                if not ren or not isinstance(r.get("values"), list):
                    continue
                new_vals = []
                changed = False
                for v in r["values"]:
                    if isinstance(v, str) and not v.isdigit() and v in ren:
                        new_vals.append(ren[v])
                        changed = True
                        stats["condition_strings_synced"] += 1
                    else:
                        new_vals.append(v)
                if changed:
                    r["values"] = new_vals

    return doc, stats


def localize_pixozy_zip(
    input_zip: Path,
    output_zip: Path,
    translations_mapping: Dict[str, str],
    replace_fonts: Optional[Dict[str, Path]] = None,
    password: str = DEFAULT_PIXOZY_ZIP_PASSWORD,
    encrypt_password: Optional[str] = "auto",
) -> Tuple[Dict[str, Any], Path]:
    """Non-destructively localize manifest (+ optional font swap) from plain or 123456-encrypted ZIP and re-compress."""
    if input_zip.resolve() == output_zip.resolve():
        raise ValueError("Refusing to overwrite original ZIP in place; specify a different --out path")

    font_swaps: Dict[str, bytes] = {}
    for zip_font_path, local_font_path in (replace_fonts or {}).items():
        if not local_font_path.is_file():
            raise ValueError(f"Replacement font file not found: {local_font_path}")
        fbytes = local_font_path.read_bytes()
        ferr = validate_font_bytes(fbytes)
        if ferr:
            raise ValueError(f"Invalid replacement font file {local_font_path}: {ferr}")
        norm_key = zip_font_path.replace("\\", "/").lstrip("/").lower()
        font_swaps[norm_key] = fbytes

    with zipfile.ZipFile(input_zip, "r") as zin:
        infos = zin.infolist()
        was_aes = is_zip_winzip_aes(infos)
        manifest_info = _find_manifest_info(infos)
        if manifest_info is None:
            raise ValueError("No Pixozy manifest (uploads/custom/export/info.txt or artwork.json) found in ZIP")

        raw_doc = json.loads(read_zip_entry_bytes(zin, input_zip, manifest_info, password=password).decode("utf-8-sig"))
        localized_doc, stats = apply_translations_to_doc(raw_doc, translations_mapping)

        matched_swaps: Set[str] = set()
        out_entries: List[Tuple[str, bytes]] = []
        for info in infos:
            if info.filename.endswith("/"):
                continue
            norm_entry = info.filename.replace("\\", "/").lstrip("/").lower()
            if info.filename == manifest_info.filename:
                out_entries.append((info.filename, json.dumps(localized_doc, ensure_ascii=False, indent=2).encode("utf-8")))
            elif norm_entry in font_swaps:
                out_entries.append((info.filename, font_swaps[norm_entry]))
                matched_swaps.add(norm_entry)
            else:
                out_entries.append((info.filename, read_zip_entry_bytes(zin, input_zip, info, password=password)))

        unmatched = sorted(set(font_swaps.keys()) - matched_swaps)
        if unmatched:
            raise ValueError(f"Replacement font path(s) not found inside ZIP: {unmatched}")
        stats["fonts_replaced"] = len(matched_swaps)

    resolved_enc: Optional[str]
    if encrypt_password is None or encrypt_password.lower() == "none" or encrypt_password == "":
        resolved_enc = None
    elif encrypt_password.lower() == "auto":
        resolved_enc = password if was_aes else None
    else:
        resolved_enc = encrypt_password

    write_pixozy_zip(out_entries, output_zip, encrypt_password=resolved_enc)
    stats["output_encryption"] = "winzip-aes-256" if resolved_enc else "none"
    return stats, output_zip


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely extract & apply minor-language translations to Pixozy Tools/Admin model ZIPs."
    )
    parser.add_argument("--version", action="store_true", help="Show current Pixozy Skills version")
    sub = parser.add_subparsers(dest="command")

    p_ext = sub.add_parser("extract", help="Extract safe buyer-facing strings from a Pixozy ZIP (plain or 123456 AES) into a translation JSON")
    p_ext.add_argument("zip_path", help="Input Pixozy model ZIP (info.txt or artwork.json)")
    p_ext.add_argument("--target-locale", required=True, help="Target language code or alias (e.g. de, fr, es, pl, ja)")
    p_ext.add_argument("--password", default=DEFAULT_PIXOZY_ZIP_PASSWORD, help="Input ZIP password (default: 123456)")
    p_ext.add_argument("--prefill-builtin", action="store_true", help="Pre-fill high-frequency POD labels/options from built-in glossary")
    p_ext.add_argument("--out", help="Output JSON path (default: ./<zip_stem>-<locale>-strings.json in current working directory)")

    p_app = sub.add_parser("apply", help="Apply translated JSON to a Pixozy ZIP non-destructively, re-compress, and re-validate")
    p_app.add_argument("zip_path", help="Input Pixozy model ZIP (kept untouched)")
    p_app.add_argument("--translations", required=True, help="Path to translated JSON file (from 'extract' or {source: translation} map)")
    p_app.add_argument("--target-locale", default="", help="Target language code for post-apply font & label validation")
    p_app.add_argument("--password", default=DEFAULT_PIXOZY_ZIP_PASSWORD, help="Input ZIP password (default: 123456)")
    p_app.add_argument(
        "--encrypt-password",
        default="auto",
        help="Output ZIP encryption: 'auto' (preserve 123456 WinZip AES-256 if input was encrypted), 'none' (unencrypted), or explicit password",
    )
    p_app.add_argument("--out", required=True, help="Output localized ZIP path")
    p_app.add_argument(
        "--replace-font",
        action="append",
        default=[],
        help="Optional font swap in 'zip/path/font.ttf=/local/full-latin.ttf' format (repeatable)",
    )
    p_app.add_argument("--json", action="store_true", help="Output machine-readable JSON")

    args = parser.parse_args(argv)
    if args.version:
        print(f"pixozy-pod-model-builder localizer v{read_skill_version()} ({SKILL_REPO_URL})")
        return 0

    if args.command == "extract":
        zp = Path(args.zip_path)
        if not zp.is_file():
            print(f"Error: ZIP file not found: {zp}", file=sys.stderr)
            return 2
        norm_loc = normalize_locale(args.target_locale) or args.target_locale
        if norm_loc not in SUPPORTED_STOREFRONT_LOCALES:
            print(
                f"Warning: Unrecognized --target-locale {args.target_locale!r} "
                f"(supported Pixozy locales: {', '.join(sorted(SUPPORTED_STOREFRONT_LOCALES))})",
                file=sys.stderr,
            )
        try:
            with zipfile.ZipFile(zp, "r") as zin:
                minfo = _find_manifest_info(zin.infolist())
                if minfo is None:
                    print("Error: No Pixozy manifest (info.txt or artwork.json) found in ZIP", file=sys.stderr)
                    return 2
                raw_doc = json.loads(read_zip_entry_bytes(zin, zp, minfo, password=args.password).decode("utf-8-sig"))
        except (OSError, zipfile.BadZipFile, ValueError, json.JSONDecodeError) as exc:
            print(f"Error: Failed to open/decrypt/parse ZIP {zp}: {exc}", file=sys.stderr)
            return 2

        extracted = extract_translatable_strings_from_doc(raw_doc, norm_loc, prefill_builtin=args.prefill_builtin)
        out_path = Path(args.out) if args.out else (Path.cwd() / f"{zp.stem}-{norm_loc}-strings.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(extracted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"=== Pixozy ZIP 翻译词条提取完成 (Skills v{read_skill_version()}) ===")
        print(f"输入 ZIP: {zp.name} | 目标语种: {norm_loc} | 格式: {extracted['format']}")
        print(f"• 提取可安全翻译词条: {extracted['total_strings']} 条 (已预填: {extracted['prefilled_count']} 条, 待翻译: {extracted['todo_count']} 条)")
        print(f"• 自动保护跳过的内部/隐藏图层: {len(extracted['skipped_internal_layers'])} 个 | 自动跳过机器代号: {len(extracted['skipped_machine_slugs'])} 个")
        print(f"• 词条文件已输出: {out_path}")
        print(f"下一步: 翻译 {out_path.name} 中各条目的 'translation' 字段，然后运行 `localize_pixozy_zip.py apply` 生成本地化 ZIP。")
        return 0

    if args.command == "apply":
        zp = Path(args.zip_path)
        tp = Path(args.translations)
        if not zp.is_file():
            print(f"Error: ZIP file not found: {zp}", file=sys.stderr)
            return 2
        if not tp.is_file():
            print(f"Error: Translations JSON not found: {tp}", file=sys.stderr)
            return 2
        try:
            mapping, file_locale = _load_translation_map(json.loads(tp.read_text(encoding="utf-8-sig")))
        except Exception as exc:
            print(f"Error: Invalid translations file: {exc}", file=sys.stderr)
            return 2

        target_loc = normalize_locale(args.target_locale or file_locale)
        replace_fonts: Dict[str, Path] = {}
        for item in args.replace_font:
            if "=" not in item:
                print(f"Error: --replace-font must be 'zip_path=local_path' (got {item!r})", file=sys.stderr)
                return 2
            zfont, lfont = item.split("=", 1)
            replace_fonts[zfont.strip()] = Path(lfont.strip())

        out_zip = Path(args.out)
        try:
            stats, out_path = localize_pixozy_zip(
                zp,
                out_zip,
                mapping,
                replace_fonts=replace_fonts,
                password=args.password,
                encrypt_password=args.encrypt_password,
            )
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

        val_pwd = (
            args.password
            if args.encrypt_password.lower() in ("auto", "none", "")
            else args.encrypt_password
        )
        errors, warnings, summary = validate_zip(out_path, target_locale=target_loc, password=val_pwd)
        if args.json:
            print(json.dumps({
                "output_zip": str(out_path),
                "target_locale": target_loc,
                "stats": stats,
                "errors": errors,
                "warnings": warnings,
                "summary": summary,
            }, ensure_ascii=False, indent=2))
        else:
            print(f"=== Pixozy ZIP 本地化写入与复检完成 (Skills v{read_skill_version()}) ===")
            print(f"输出 ZIP: {out_path} | 目标语种: {target_loc or '未指定'}")
            print(
                f"• 已同步更新字段: {stats['fields_updated']} 处 | 同步条件文案: {stats['condition_strings_synced']} 处 | "
                f"同步 AI 提示词变量: {stats.get('ai_prompt_tokens_synced', 0)} 处 | "
                f"替换字体: {stats['fonts_replaced']} 个 | 输出加密: {stats.get('output_encryption', 'none')}"
            )
            compat = summary.get("compatibility") if isinstance(summary.get("compatibility"), dict) else {}
            print(f"• 复检状态: {compat.get('status', 'UNKNOWN')} ({len(errors)} error(s), {len(warnings)} warning(s))")
            for e in errors:
                print(f"  ❌ {e}")
            for w in warnings:
                print(f"  ⚠️  {w}")
        return 1 if errors else 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
