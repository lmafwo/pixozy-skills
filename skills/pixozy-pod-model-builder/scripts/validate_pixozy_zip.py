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
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_skill_update import check_for_skill_update, format_update_notice
from pixozy_zip_io import DEFAULT_PIXOZY_ZIP_PASSWORD, is_zip_winzip_aes, read_zip_entry_bytes

SKILL_REPO_URL = "https://github.com/lmafwo/pixozy-skills"
VALID_CONTROL_SLOTS_BY_LAYER_TYPE: Dict[str, Set[str]] = {
    "option": {"option"},
    "product": {"product"},
    "image": {"image"},
    "color": {"color"},
    "text": {"text", "font", "color"},
    "paragraph": {"text", "font", "color"},
    "neon": {"text", "font", "color"},
    "calendar": {"text", "font", "color"},
}
PRIMARY_SLOT_BY_LAYER_TYPE: Dict[str, str] = {
    "option": "option",
    "product": "product",
    "image": "image",
    "color": "color",
    "text": "text",
    "paragraph": "text",
    "neon": "text",
}
PIXOZY_FIRST_PARTY_HOST_SUFFIXES = ("getpixozy.com", "pixozy.com")


def read_skill_version() -> str:
    ver_file = Path(__file__).resolve().parents[1] / "VERSION"
    if ver_file.is_file():
        return ver_file.read_text(encoding="utf-8").strip() or "unknown"
    return "1.3.0"

HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
HEX68_RE = re.compile(r"^#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WIN_DRIVE_RE = re.compile(r"^[a-zA-Z]:")
POS_INT_STR_RE = re.compile(r"^[1-9]\d*$")
UPLOAD_AI_PHOTO_TOKEN = "{当前上传图片}"
PROMPT_TOKEN_RE = re.compile(r"\{\{[^{}｛｝]*\}\}|\{([^{}｛｝]+)\}")
STRAY_BRACE_RE = re.compile(r"[{}｛｝]")
FORBIDDEN_TOKEN_CHARS_RE = re.compile(r"[{}｛｝\x00-\x1f]")
FORBIDDEN_PROTO_IDS = {"__proto__", "constructor", "prototype"}
INTERNAL_CONTROL_TITLE_RE = re.compile(
    r"(?:map\s*theo\s*variant|variant[\s_-]*map|size[\s_-]*map|name\s*size\s*\(|\binternal\b|\bhelper\b|do\s*not\s*show|auto[\s_-]*size)",
    re.IGNORECASE,
)
VISUAL_OPTION_TITLE_RE = re.compile(
    r"(?:color|colour|style|theme|pattern|background|backdrop|finish|border|rim|tint)",
    re.IGNORECASE,
)
SIZE_TOKEN_MAP: Dict[str, str] = {
    "xs": "xs",
    "x-small": "xs",
    "extra small": "xs",
    "s": "small",
    "small": "small",
    "m": "medium",
    "med": "medium",
    "medium": "medium",
    "l": "large",
    "large": "large",
    "xl": "xl",
    "x-large": "xl",
    "extra large": "xl",
    "xxl": "xxl",
    "2xl": "xxl",
}

VALID_ACRYLIC_PRESETS = {"warmLed", "coolLed", "noLight", "mountedWarmLed"}
VALID_HIGHLIGHT_ICONS = {"heart", "circle", "rect", "custom", "customImage"}
VALID_AI_CANVAS_FITS = {"contain", "cover"}
VALID_TEXT_DEPTH_MATERIALS = {"plain", "matte", "gloss", "metal"}
VALID_TEXT_DEPTH_SIDE_MODES = {"auto", "fixed"}
AI_PREVIEW_PLACEHOLDER_RE = re.compile(r"\{([^}]+)\}")
VALID_CONTAIN_ALIGNS = {
    "center",
    "bottom-center",
    "bottom-left",
    "bottom-right",
    "left-center",
    "right-center",
}
VALID_CONTOUR_FITS = {"fill", "cover", "contain"}
DYNAMIC_IMAGE_TOOL_KEYS = {
    "imageMoonPhase",
    "imageStarMap",
    "imageClock",
    "imageSoundwave",
    "imageMorseCode",
    "imageZodiac",
    "imageHeartbeat",
    "imageBarcode",
    "imageCoordinates",
    "imageBirthStats",
    "imageRomanNumeral",
    "imageBirthstone",
    "imagePetPaw",
    "imageMonogram",
    "imageVarsityCrest",
    "imageJewelryChain",
    "imageQrCode",
}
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

LOCALE_REQUIRED_CHARS: Dict[str, str] = {
    "de": "ÄÖÜäöüß",
    "fr": "ÉÈÊÀÇéèêëàâçùîô",
    "es": "ÁÉÍÓÚÑáéíóúñ",
    "it": "ÀÈÉÌÒÙàèéìòù",
    "pt": "ÁÂÃÀÉÊÍÓÔÕÚÇáâãàéêíóôõúç",
    "nl": "ÉËÏÖÜéëïöü",
    "pl": "ĄĆĘŁŃÓŚŹŻąćęłńóśźż",
    "ja": "あいうえおアイウエオ",
    "ko": "가나다라마",
    "zh-CN": "的一是在不了",
    "zh-TW": "的一是在不了繁體",
    "ar": "ابتثجح",
    "he": "אבגדהו",
}
RTL_LOCALES = {"ar", "he"}
SUPPORTED_STOREFRONT_LOCALES = {"en"} | set(LOCALE_REQUIRED_CHARS.keys())
LOCALE_ALIASES: Dict[str, str] = {
    "english": "en", "英语": "en",
    "german": "de", "deutsch": "de", "德语": "de",
    "french": "fr", "français": "fr", "francais": "fr", "法语": "fr",
    "spanish": "es", "español": "es", "espanol": "es", "西班牙语": "es",
    "italian": "it", "italiano": "it", "意大利语": "it",
    "portuguese": "pt", "português": "pt", "portugues": "pt", "葡萄牙语": "pt",
    "dutch": "nl", "nederlands": "nl", "荷兰语": "nl",
    "polish": "pl", "polski": "pl", "波兰语": "pl",
    "japanese": "ja", "jp": "ja", "日本語": "ja", "日语": "ja",
    "korean": "ko", "kr": "ko", "한국어": "ko", "韩语": "ko",
    "arabic": "ar", "العربية": "ar", "阿拉伯语": "ar",
    "hebrew": "he", "עברית": "he", "希伯来语": "he",
    "chinese": "zh-CN", "简体中文": "zh-CN", "中文": "zh-CN",
    "繁体中文": "zh-TW", "繁體中文": "zh-TW",
}
LOCALE_COGNATE_OPTION_VALUES: Dict[str, Set[str]] = {
    "de": {"beige", "orange", "gold", "pink"},
    "fr": {"beige", "orange"},
    "es": {"beige"},
    "it": {"beige"},
    "pt": {"beige"},
    "nl": {"beige", "orange", "gold", "pink"},
    "pl": {"beige"},
}
UNTRANSLATED_EN_BUYER_LABEL_RE = re.compile(
    r"^(?:front\s+name|back\s+name|custom\s+name|your\s+name|enter\s+(?:your\s+)?name|"
    r"custom\s+text|top\s+text|bottom\s+text|choose\s+(?:style|color|colour|font|size)|"
    r"select\s+(?:style|color|colour|font|size)|print\s+color|thread\s+color|blanket\s+color|sock\s+color|"
    r"upload\s+(?:your\s+)?(?:face\s+)?(?:photo|image)|"
    r"generate\s+(?:ai\s+)?(?:[\w-]+\s+){0,3}preview|ai\s+(?:[\w-]+\s+){0,2}preview|"
    r"size|color|colour|font|date|anniversary\s+date|couple\s+names?)$",
    re.IGNORECASE,
)
UNTRANSLATED_EN_OPTION_VALUE_SET = {
    "small", "medium", "large", "extra small", "extra large",
    "red", "blue", "pink", "white", "black", "green", "yellow", "purple", "orange", "beige", "gold", "silver",
}


def normalize_locale(raw: Optional[str]) -> Optional[str]:
    if not raw or not raw.strip():
        return None
    s = raw.strip().replace("_", "-")
    low = s.lower()
    if low in LOCALE_ALIASES:
        return LOCALE_ALIASES[low]
    if low in ("zh", "zh-cn", "zh-hans", "zh-sg"):
        return "zh-CN"
    if low in ("zh-tw", "zh-hk", "zh-hant"):
        return "zh-TW"
    base = low.split("-", 1)[0]
    if base in SUPPORTED_STOREFRONT_LOCALES:
        return base
    return s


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


def _extract_cmap_bytes(data: bytes) -> Optional[bytes]:
    """Return raw SFNT cmap table bytes from TTF/OTF/TTC/WOFF, or None if unsupported (e.g. WOFF2)."""
    if len(data) < 12:
        return None
    sig = data[:4]
    if sig in VALID_SFNT_FLAVORS or sig == b"ttcf":
        base = 0
        if sig == b"ttcf":
            if len(data) < 16:
                return None
            base = struct.unpack_from(">I", data, 12)[0]
        if base + 12 > len(data):
            return None
        num_tables = struct.unpack_from(">H", data, base + 4)[0]
        if base + 12 + num_tables * 16 > len(data):
            return None
        for i in range(num_tables):
            tag, _chk, off, length = struct.unpack_from(">4sIII", data, base + 12 + i * 16)
            if tag == b"cmap" and off + length <= len(data):
                return data[off : off + length]
        return None
    if sig == b"wOFF":
        if len(data) < 44:
            return None
        num_tables = struct.unpack_from(">H", data, 12)[0]
        if 44 + num_tables * 20 > len(data):
            return None
        for i in range(num_tables):
            tag, off, comp_len, orig_len, _chk = struct.unpack_from(">4sIIII", data, 44 + i * 20)
            if tag == b"cmap" and off + comp_len <= len(data):
                raw = data[off : off + comp_len]
                try:
                    return zlib.decompress(raw) if comp_len < orig_len else raw
                except zlib.error:
                    return None
        return None
    return None


def _cmap_contains_codepoint(cmap: bytes, cp: int) -> bool:
    """Check if any Unicode subtable (Format 4 or Format 12) in SFNT cmap maps codepoint cp to a non-zero glyph."""
    if len(cmap) < 4:
        return False
    num_subtables = struct.unpack_from(">H", cmap, 2)[0]
    if 4 + num_subtables * 8 > len(cmap):
        return False

    for i in range(num_subtables):
        plat_id, enc_id, sub_off = struct.unpack_from(">HHI", cmap, 4 + i * 8)
        if not (plat_id == 0 or (plat_id == 3 and enc_id in (1, 10))):
            continue
        if sub_off + 2 > len(cmap):
            continue
        fmt = struct.unpack_from(">H", cmap, sub_off)[0]
        if fmt == 4 and cp <= 0xFFFF and sub_off + 14 <= len(cmap):
            seg_count_x2 = struct.unpack_from(">H", cmap, sub_off + 6)[0]
            seg_count = seg_count_x2 // 2
            end_off = sub_off + 14
            start_off = end_off + seg_count_x2 + 2
            delta_off = start_off + seg_count_x2
            range_off = delta_off + seg_count_x2
            if range_off + seg_count_x2 > len(cmap):
                continue
            for s in range(seg_count):
                end_code = struct.unpack_from(">H", cmap, end_off + s * 2)[0]
                if cp > end_code:
                    continue
                start_code = struct.unpack_from(">H", cmap, start_off + s * 2)[0]
                if cp < start_code:
                    break
                if start_code == 0xFFFF and end_code == 0xFFFF:
                    break
                id_delta = struct.unpack_from(">h", cmap, delta_off + s * 2)[0]
                id_range_pos = range_off + s * 2
                id_range = struct.unpack_from(">H", cmap, id_range_pos)[0]
                if id_range == 0:
                    glyph_id = (cp + id_delta) & 0xFFFF
                else:
                    glyph_pos = id_range_pos + id_range + (cp - start_code) * 2
                    if glyph_pos + 2 > len(cmap):
                        continue
                    glyph_id = struct.unpack_from(">H", cmap, glyph_pos)[0]
                    if glyph_id != 0:
                        glyph_id = (glyph_id + id_delta) & 0xFFFF
                if glyph_id != 0:
                    return True
        elif fmt == 12 and sub_off + 16 <= len(cmap):
            num_groups = struct.unpack_from(">I", cmap, sub_off + 12)[0]
            if sub_off + 16 + num_groups * 12 > len(cmap):
                continue
            for g in range(num_groups):
                s_cp, e_cp, s_gid = struct.unpack_from(">III", cmap, sub_off + 16 + g * 12)
                if s_cp <= cp <= e_cp:
                    if s_gid + (cp - s_cp) != 0:
                        return True
                    break
    return False


def check_font_locale_glyphs(data: bytes, target_locale: str) -> Optional[List[str]]:
    """Return list of missing required characters for target_locale, or None if cmap cannot be inspected (e.g. WOFF2)."""
    req_chars = LOCALE_REQUIRED_CHARS.get(target_locale)
    if not req_chars:
        return []
    cmap = _extract_cmap_bytes(data)
    if cmap is None:
        return None
    missing = [ch for ch in req_chars if not _cmap_contains_codepoint(cmap, ord(ch))]
    return missing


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


def _is_pos_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def _as_dict(v: Any) -> Dict[str, Any]:
    return v if isinstance(v, dict) else {}


def unwrap_pixozy_manifest(data: Any) -> Tuple[str, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Identify and unwrap supported Pixozy ZIP manifest formats.

    Returns (format_kind, artwork_dict, canonical_schema_dict):
      - 'pixozy_artwork_template_export': Admin export artwork.json ({ type, artwork, pixozy.schema })
      - 'shoppaas_info_txt': Standard Shoppaas / AI-generated info.txt ({ width, high, templates })
      - 'canonical_pixozy_schema': Standalone PixozyArtworkSchema ({ version: 1, layers, mockup, printArea })
    """
    if not isinstance(data, dict):
        return "unknown", None, None

    if data.get("type") == "pixozy_artwork_template_export" and isinstance(data.get("artwork"), dict):
        pix = _as_dict(data.get("pixozy"))
        schema = pix.get("schema") if isinstance(pix.get("schema"), dict) else None
        return "pixozy_artwork_template_export", data["artwork"], schema

    if isinstance(data.get("templates"), list):
        pix = _as_dict(data.get("pixozy"))
        schema = pix.get("schema") if isinstance(pix.get("schema"), dict) else None
        return "shoppaas_info_txt", data, schema

    if data.get("version") == 1 and isinstance(data.get("layers"), list):
        return "canonical_pixozy_schema", None, data

    return "unknown", data, None


def _check_img_pool_bounds(obj: Any, pool_len: int, errors: List[str], path: str = "") -> None:
    img_keys = {"image_url", "thumb_image_url", "origin_image", "thumb_image", "url", "src"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in img_keys and isinstance(v, int) and not isinstance(v, bool):
                if v < 0 or v >= pool_len:
                    errors.append(f"img_pool index out of bounds at {path}.{k}: {v} (pool length {pool_len})")
            else:
                _check_img_pool_bounds(v, pool_len, errors, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _check_img_pool_bounds(item, pool_len, errors, f"{path}[{idx}]")


def _extract_layer_hidden_control_info(
    layer: Dict[str, Any],
    schema_layer: Optional[Dict[str, Any]] = None,
) -> Tuple[Set[str], List[Tuple[str, str]], List[Tuple[str, str]]]:
    """Return (effective_hidden_slots, mismatched_hidden_entries, mismatched_group_entries).

    Each mismatch tuple is (source_desc, bad_slot).
    """
    ltype = str(layer.get("type") or "")
    allowed_slots = VALID_CONTROL_SLOTS_BY_LAYER_TYPE.get(ltype)
    effective_hidden: Set[str] = set()
    mismatched_hidden: List[Tuple[str, str]] = []
    mismatched_groups: List[Tuple[str, str]] = []

    prop = _as_dict(layer.get("property"))
    pixozy_meta = _as_dict(prop.get("pixozy"))

    # 1. Shoppaas multiple_control entries
    mc = layer.get("multiple_control")
    if isinstance(mc, list):
        for idx, item in enumerate(mc):
            if not isinstance(item, dict):
                continue
            slot = item.get("type")
            if not isinstance(slot, str) or not slot:
                continue
            if item.get("visible") is False:
                if allowed_slots is not None and slot not in allowed_slots:
                    mismatched_hidden.append((f"multiple_control[{idx}]", slot))
                else:
                    effective_hidden.add(slot)
            if item.get("group_id") is not None and allowed_slots is not None and slot not in allowed_slots:
                mismatched_groups.append((f"multiple_control[{idx}]", slot))

    # 2. Embedded property.pixozy.hiddenControls / controlGroups
    for src_label, container in (
        ("property.pixozy", pixozy_meta),
        ("pixozy.schema", _as_dict(schema_layer)),
    ):
        hc = container.get("hiddenControls")
        if isinstance(hc, list):
            for slot in hc:
                if not isinstance(slot, str) or not slot:
                    continue
                if allowed_slots is not None and slot not in allowed_slots:
                    mismatched_hidden.append((f"{src_label}.hiddenControls", slot))
                else:
                    effective_hidden.add(slot)
        cgs = container.get("controlGroups")
        if isinstance(cgs, list):
            for idx, cg in enumerate(cgs):
                if isinstance(cg, dict) and isinstance(cg.get("slot"), str):
                    slot = cg["slot"]
                    if allowed_slots is not None and slot not in allowed_slots:
                        mismatched_groups.append((f"{src_label}.controlGroups[{idx}]", slot))

    # 3. Static image / non-personalized text implicit hide
    if ltype == "image":
        inv = _as_dict(prop.get("individuation_image"))
        if inv.get("option") == 0:
            effective_hidden.add("image")
    elif ltype in ("text", "paragraph"):
        ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
        if ind.get("option") in (0, "0"):
            effective_hidden.add("text")

    return effective_hidden, mismatched_hidden, mismatched_groups


def _check_remote_font_url(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "PixozySkillsValidator/1.3"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            code = getattr(resp, "status", 200)
            if code >= 400:
                return f"HTTP {code}"
            return None
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:
        return str(e)


def simulate_buyer_form(
    artwork: Dict[str, Any],
    schema: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Simulate what fields a buyer will actually see on the Pixozy storefront."""
    templates = artwork.get("templates") if isinstance(artwork.get("templates"), list) else []
    tpl0 = templates[0] if templates and isinstance(templates[0], dict) else {}
    layers = tpl0.get("layers") if isinstance(tpl0.get("layers"), list) else []
    schema_layers_by_id: Dict[str, Dict[str, Any]] = {}
    if isinstance(schema, dict) and isinstance(schema.get("layers"), list):
        for sl in schema["layers"]:
            if isinstance(sl, dict) and sl.get("id") is not None:
                schema_layers_by_id[str(sl["id"])] = sl

    layers_by_id: Dict[str, Dict[str, Any]] = {
        str(l.get("id")): l for l in layers if isinstance(l, dict) and l.get("id") is not None
    }
    _, _, options_by_cat = collect_clipart_category_tree(artwork)

    visible_always: List[Dict[str, Any]] = []
    visible_conditional: List[Dict[str, Any]] = []
    hidden_properly: List[Dict[str, Any]] = []
    leaked_by_mismatch: List[Dict[str, Any]] = []
    seen_cond_group_keys: Set[str] = set()

    # Match Pixozy Admin useFormItems.ts: sort buyer form fields ascending by index_preview
    ordered_layers = [
        l for _, l in sorted(
            enumerate(layers),
            key=lambda pair: (
                float(pair[1]["index_preview"])
                if isinstance(pair[1], dict) and is_finite_num(pair[1].get("index_preview"))
                else float("inf"),
                pair[0],
            ),
        )
    ]

    for l in ordered_layers:
        if not isinstance(l, dict):
            continue
        lid = str(l.get("id", ""))
        ltype = str(l.get("type") or "")
        title = str(l.get("title") or l.get("label") or f"Layer {lid}")
        prop = _as_dict(l.get("property"))
        sl = schema_layers_by_id.get(lid)

        eff_hidden, mm_hidden, _ = _extract_layer_hidden_control_info(l, sl)
        primary_slot = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
        is_hidden = primary_slot in eff_hidden if primary_slot else False

        # Determine required / options / condition
        required = False
        option_count = 0
        default_name = ""
        if ltype == "option":
            bo = _as_dict(prop.get("base_option"))
            required = bool(bo.get("requiredOn"))
            apidata = _as_dict(bo.get("category")).get("apidata")
            opts = apidata if isinstance(apidata, list) else []
            option_count = len(opts)
            def_id = _as_dict(bo.get("category")).get("valueDefault")
            for o in opts:
                if isinstance(o, dict) and o.get("id") == def_id:
                    default_name = str(o.get("name") or "")
                    break
        elif ltype in ("text", "paragraph"):
            ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
            required = bool(ind.get("requiredOn"))
            default_name = str(ind.get("defaultValue") or _as_dict(l.get("tools")).get("text") or "")
        elif ltype == "image":
            inv = _as_dict(prop.get("individuation_image"))
            img_opt = inv.get("option")
            if img_opt == 1:
                cl = _as_dict(prop.get("clipart"))
                required = bool(cl.get("requiredOn"))
                cat_obj = _as_dict(cl.get("category"))
                apidata = cat_obj.get("apidata")
                if isinstance(apidata, list) and apidata:
                    option_count = len(apidata)
                elif _is_pos_int(cat_obj.get("valueCategoryId")) and cat_obj["valueCategoryId"] in options_by_cat:
                    option_count = len(options_by_cat[cat_obj["valueCategoryId"]])
            elif img_opt == 2:
                cg = _as_dict(prop.get("clipartGroup"))
                required = bool(cg.get("requiredOn"))
            elif img_opt == 3:
                iu = _as_dict(prop.get("imageUpload"))
                required = bool(iu.get("requiredOn"))
            elif img_opt == 4:
                is_hidden = True  # shared consumer does not emit its own buyer field

        if is_hidden:
            hidden_properly.append({"id": lid, "label": title, "type": ltype, "default": default_name})
            continue

        # Check condition
        cond = _as_dict(sl.get("condition")) if isinstance(sl, dict) else {}
        cond_rules = cond.get("rules") if isinstance(cond.get("rules"), list) else []
        if not cond_rules:
            raw_cond = _as_dict(prop.get("condition"))
            raw_opts = _as_dict(raw_cond.get("layers")).get("options")
            if isinstance(raw_opts, list) and raw_opts:
                cond_rules = [
                    {"dependsOnLayerId": str(r.get("watch_option", "")), "values": r.get("desired_value") or []}
                    for r in raw_opts
                    if isinstance(r, dict) and r.get("watch_option") is not None
                ]

        field_info = {
            "id": lid,
            "label": title,
            "type": ltype,
            "required": required,
            "option_count": option_count,
            "default": default_name,
        }
        if mm_hidden:
            field_info["mismatch"] = [f"{src}:{slot}" for src, slot in mm_hidden]
            leaked_by_mismatch.append(field_info)

        if cond_rules:
            dep_ids = [str(r.get("dependsOnLayerId", "")) for r in cond_rules if isinstance(r, dict)]
            dep_names = [str(layers_by_id.get(did, {}).get("title") or did) for did in dep_ids]
            # Collapse sibling layers that share the same controlGroup & title
            cgs = sl.get("controlGroups") if isinstance(sl, dict) and isinstance(sl.get("controlGroups"), list) else []
            gid = str(cgs[0].get("groupId")) if cgs and isinstance(cgs[0], dict) and cgs[0].get("groupId") else ""
            dedup_key = f"{gid}|{title}" if gid else f"{lid}|{title}"
            if dedup_key in seen_cond_group_keys:
                continue
            seen_cond_group_keys.add(dedup_key)
            field_info["depends_on"] = dep_names
            if gid:
                field_info["control_group"] = gid
            visible_conditional.append(field_info)
        else:
            visible_always.append(field_info)

    return {
        "visible_always": visible_always,
        "visible_conditional": visible_conditional,
        "hidden_properly": hidden_properly,
        "leaked_by_mismatch": leaked_by_mismatch,
    }


def collect_clipart_category_tree(
    data: Dict[str, Any],
) -> Tuple[Dict[int, Set[int]], Set[int], Dict[int, Set[int]]]:
    """Collect parent->children clipart categories and category->option IDs from resource & clipart_categories."""
    children_by_parent: Dict[int, Set[int]] = {}
    all_cat_ids: Set[int] = set()
    options_by_cat: Dict[int, Set[int]] = {}

    def register(cat_id: Any, pid: Any, items: Any = None) -> None:
        if _is_pos_int(cat_id):
            all_cat_ids.add(cat_id)
            if _is_pos_int(pid):
                children_by_parent.setdefault(pid, set()).add(cat_id)
            if isinstance(items, list):
                opt_set = options_by_cat.setdefault(cat_id, set())
                for item in items:
                    if isinstance(item, dict) and _is_pos_int(item.get("id")):
                        opt_set.add(item["id"])

    def walk_resource(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk_resource(item)
        elif isinstance(node, dict):
            cat = node.get("category")
            if isinstance(cat, dict):
                ctype = cat.get("category_type")
                if ctype in (None, "", "clipart_category") or node.get("type") == "clipart":
                    register(cat.get("id"), cat.get("pid"), node.get("list"))
            elif node.get("category_type") in (None, "", "clipart_category") and _is_pos_int(node.get("id")):
                register(node.get("id"), node.get("pid"), node.get("list"))

    walk_resource(data.get("resource"))
    walk_resource(data.get("clipart_categories"))
    return children_by_parent, all_cat_ids, options_by_cat


def _validate_clipart_placement(val: Any, label: str, errors: List[str]) -> None:
    if not isinstance(val, dict):
        errors.append(f"{label} must be an object")
        return
    for k in ("left", "top", "angle"):
        if k in val and not is_finite_num(val[k]):
            errors.append(f"{label}.{k} must be a finite number")
    for k in ("width", "height"):
        if not is_finite_num(val.get(k)) or val[k] <= 0:
            errors.append(f"{label}.{k} must be a positive finite number")


def _is_png_opaque(raw: bytes) -> Optional[bool]:
    """Return True if PNG has no alpha channel & no tRNS chunk; False if alpha/tRNS exists; None if non-PNG."""
    if len(raw) < 33 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    color_type = raw[25]
    if color_type in (4, 6):
        return False
    # Scan chunks for tRNS
    pos = 8
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        pos += 12 + length
        if ctype == b"tRNS":
            return False
        if ctype == b"IDAT" or ctype == b"IEND":
            break
    return True


def _layer_bbox(tools: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    w = tools.get("width")
    h = tools.get("height")
    x = tools.get("left")
    y = tools.get("top")
    if not (is_finite_num(w) and is_finite_num(h) and is_finite_num(x) and is_finite_num(y)):
        return None
    sx = abs(tools.get("scaleX", 1)) if is_finite_num(tools.get("scaleX")) else 1.0
    sy = abs(tools.get("scaleY", 1)) if is_finite_num(tools.get("scaleY")) else 1.0
    ew, eh = float(w) * sx, float(h) * sy
    if ew <= 0 or eh <= 0:
        return None
    ox = str(tools.get("originX") or "left").lower()
    oy = str(tools.get("originY") or "top").lower()
    x0 = float(x) - (ew / 2.0 if ox == "center" else ew if ox == "right" else 0.0)
    y0 = float(y) - (eh / 2.0 if oy == "center" else eh if oy == "bottom" else 0.0)
    return (x0, y0, x0 + ew, y0 + eh)


def _boxes_overlap(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _box_overlap_ratio(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0.0:
        return 0.0
    area_a = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / min(area_a, area_b)


def _extract_size_token(name: str) -> Optional[str]:
    norm = re.sub(r"\s+", " ", name.strip().lower())
    if norm in SIZE_TOKEN_MAP:
        return SIZE_TOKEN_MAP[norm]
    for tok in ("extra small", "extra large", "x-small", "x-large", "small", "medium", "large", "xxl", "2xl", "xl"):
        if re.search(rf"\b{re.escape(tok)}\b", norm):
            return SIZE_TOKEN_MAP[tok]
    return None


LAYER_REF_KEYS = frozenset({
    "dependsOnLayerId",
    "watch_option",
    "sourceLayerId",
    "sharedSourceLayerId",
    "referenceLayerId",
    "gateLayerId",
    "layerId",
})


def _collect_layer_references(obj: Any, self_id: str, out: Set[str]) -> None:
    """Recursively collect referenced layer IDs across condition, paint/selection/filter bindings, shared sources, etc."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in LAYER_REF_KEYS and isinstance(v, (str, int)) and not isinstance(v, bool):
                sv = str(v).strip()
                if sv and sv != self_id:
                    out.add(sv)
            elif k == "anotherLayer" and isinstance(v, dict):
                lv = v.get("layer")
                if isinstance(lv, (str, int)) and not isinstance(lv, bool):
                    sv = str(lv).strip()
                    if sv and sv != self_id:
                        out.add(sv)
                _collect_layer_references(v, self_id, out)
            else:
                _collect_layer_references(v, self_id, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_layer_references(item, self_id, out)


def _extract_condition_signature(
    layer: Dict[str, Any],
    schema_layer: Optional[Dict[str, Any]] = None,
) -> Optional[Tuple[Any, ...]]:
    """Return normalized condition signature including operator/negate/textLength/textAt/grouped/constant, or None."""
    rules_out: List[Tuple[Any, ...]] = []
    action = "show"
    grouped = False
    constant: Optional[bool] = None
    if isinstance(schema_layer, dict) and isinstance(schema_layer.get("condition"), dict):
        sc = schema_layer["condition"]
        action = str(sc.get("action") or "show")
        grouped = bool(sc.get("grouped", False))
        if isinstance(sc.get("constant"), bool):
            constant = sc["constant"]
        if isinstance(sc.get("rules"), list) and sc["rules"]:
            for r in sc["rules"]:
                if isinstance(r, dict) and r.get("dependsOnLayerId") is not None:
                    vals = tuple(sorted(str(v) for v in (r.get("values") or [])))
                    op = str(r.get("operator") or "and")
                    neg = bool(r.get("negate", False))
                    lit = bool(r.get("literalValues", False))
                    tl = r.get("textLength")
                    tl_sig = (tl.get("min"), tl.get("max")) if isinstance(tl, dict) else None
                    ta = r.get("textAt")
                    ta_sig = tuple(sorted((str(k), str(v)) for k, v in ta.items())) if isinstance(ta, dict) else None
                    rules_out.append((str(r["dependsOnLayerId"]), op, neg, lit, vals, tl_sig, ta_sig))
        elif sc.get("dependsOnLayerId") is not None:
            raw_v = sc.get("values") if isinstance(sc.get("values"), list) else ([sc["value"]] if sc.get("value") is not None else [])
            rules_out.append((str(sc["dependsOnLayerId"]), "and", False, False, tuple(sorted(str(v) for v in raw_v)), None, None))
    if not rules_out and constant is None:
        raw_c = _as_dict(_as_dict(layer.get("property")).get("condition"))
        raw_l = _as_dict(raw_c.get("layers"))
        if raw_l.get("action"):
            action = str(raw_l["action"])
        comb_op = str(raw_l.get("combination_operator") or "and")
        for opt in (raw_l.get("options") if isinstance(raw_l.get("options"), list) else []):
            if isinstance(opt, dict) and opt.get("watch_option") is not None:
                dv = opt.get("desired_value")
                vals = tuple(sorted(str(v) for v in (dv if isinstance(dv, list) else [dv]))) if dv is not None else ()
                neg = bool(opt.get("negate", False))
                rules_out.append((str(opt["watch_option"]), comb_op, neg, False, vals, None, None))
    if not rules_out and constant is None:
        return None
    return (action, grouped, constant, tuple(sorted(rules_out, key=str)))


def _conditions_mutually_exclusive(
    sig_a: Optional[Tuple[Any, ...]],
    sig_b: Optional[Tuple[Any, ...]],
    single_select_option_ids: Set[str],
) -> bool:
    """Return True when two condition signatures are guaranteed never to hold simultaneously."""
    if sig_a is None or sig_b is None:
        return False
    act_a, grp_a, const_a, rules_a = sig_a
    act_b, grp_b, const_b, rules_b = sig_b
    if const_a is False or const_b is False:
        return True
    if grp_a or grp_b or not rules_a or not rules_b:
        return False

    # Complement pair: single show rule vs identical hide rule on the same layer/values
    if len(rules_a) == 1 and len(rules_b) == 1 and {act_a, act_b} == {"show", "hide"}:
        ra, rb = rules_a[0], rules_b[0]
        if ra[0] == rb[0] and ra[2] == rb[2] and ra[4] == rb[4] and ra[4] and ra[5] is None and rb[5] is None and ra[6] is None and rb[6] is None:
            return True

    # Both AND-combined "show" conditions requiring disjoint option sets on the same single-select option layer
    if act_a == "show" and act_b == "show":
        if any(r[1].lower() == "or" for r in rules_a) or any(r[1].lower() == "or" for r in rules_b):
            return False
        pos_a: Dict[str, Set[str]] = {}
        for dep_id, _op, neg, _lit, vals, tl_sig, ta_sig in rules_a:
            if not neg and vals and dep_id in single_select_option_ids and "*" not in vals and "-1" not in vals and tl_sig is None and ta_sig is None:
                pos_a[dep_id] = set(vals) if dep_id not in pos_a else (pos_a[dep_id] & set(vals))
        for dep_id, _op, neg, _lit, vals, tl_sig, ta_sig in rules_b:
            if not neg and vals and dep_id in pos_a and "*" not in vals and "-1" not in vals and tl_sig is None and ta_sig is None:
                if pos_a[dep_id].isdisjoint(set(vals)):
                    return True
    return False


def _is_valid_asset_or_https_url(val: Any) -> bool:
    if not isinstance(val, str):
        return False
    s = val.strip()
    if not s:
        return False
    low = s.lower()
    return low.startswith("https://") or s.startswith("/uploads/") or low.startswith("data:image/")


def _resolve_ai_preview_layer_prompt_label(layer: Dict[str, Any]) -> str:
    """Mirror Pixozy Admin resolveAiPreviewLayerPromptLabel() alias priority."""
    prop = _as_dict(layer.get("property"))
    ltype = str(layer.get("type") or "")
    candidate = ""
    if ltype == "text":
        candidate = str(_as_dict(prop.get("individuation_text")).get("title") or "")
    elif ltype == "paragraph":
        candidate = str(_as_dict(prop.get("individuation_paragraph")).get("title") or "")
    elif ltype == "multiImage":
        candidate = str(_as_dict(prop.get("multi_image")).get("text") or "")
    elif ltype == "option":
        candidate = str(_as_dict(prop.get("base_option")).get("text") or "")
    elif ltype == "product":
        candidate = str(_as_dict(prop.get("base_product")).get("text") or "")
    elif ltype == "music":
        candidate = str(_as_dict(prop.get("individuation_music")).get("title") or "")
    elif ltype == "calendar":
        candidate = str(
            _as_dict(prop.get("calendar")).get("title")
            or _as_dict(prop.get("individuation_calendar")).get("title")
            or ""
        )
    elif ltype == "color":
        bc = _as_dict(prop.get("base_color"))
        candidate = str(bc.get("title") or bc.get("colorTitle") or "")
    elif ltype == "neon":
        candidate = str(
            _as_dict(prop.get("neon")).get("title")
            or _as_dict(prop.get("individuation_text")).get("title")
            or ""
        )
    elif ltype == "scrabble":
        candidate = str(_as_dict(prop.get("scrabble")).get("title") or "")
    elif ltype == "video":
        candidate = str(_as_dict(prop.get("video")).get("text") or "")
    elif ltype == "image":
        opt = _as_dict(prop.get("individuation_image")).get("option")
        if opt == 3:
            candidate = str(_as_dict(prop.get("imageUpload")).get("title") or "")
        elif opt == 1:
            candidate = str(
                _as_dict(prop.get("clipart")).get("title")
                or _as_dict(prop.get("individuation_image")).get("title")
                or ""
            )
        elif opt == 2:
            candidate = str(
                _as_dict(prop.get("clipartGroup")).get("title")
                or _as_dict(prop.get("individuation_image")).get("title")
                or ""
            )
        elif opt == 4:
            candidate = str(_as_dict(prop.get("map")).get("title") or "")
        elif opt == 5:
            candidate = str(_as_dict(prop.get("imageText")).get("title") or "")
    if candidate.strip():
        return candidate.strip()
    layer_title = str(layer.get("title") or "").strip()
    if layer_title:
        return layer_title
    p_meta = _as_dict(prop.get("pixozy"))
    return str(p_meta.get("label") or "").strip()


def _collect_ai_preview_layer_aliases(layer: Dict[str, Any]) -> List[str]:
    """Mirror Pixozy Admin collectLayerRuntimeAliases() for {token} resolution."""
    prop = _as_dict(layer.get("property"))
    p_meta = _as_dict(prop.get("pixozy"))
    label = _resolve_ai_preview_layer_prompt_label(layer)
    id_candidates = [layer.get("layer_id"), layer.get("id"), p_meta.get("id")]
    raw_aliases: List[Any] = [label, *id_candidates]
    for cid in id_candidates:
        s = str(cid).strip() if cid is not None and not isinstance(cid, bool) else ""
        if s and ":" in s:
            tail = s.split(":")[-1].strip()
            if tail:
                raw_aliases.append(tail)
    seen: Set[str] = set()
    aliases: List[str] = []
    for item in raw_aliases:
        if item is None or isinstance(item, bool):
            continue
        norm = str(item).strip()
        if not norm or norm in seen:
            continue
        seen.add(norm)
        aliases.append(norm)
    return aliases


def _classify_ai_preview_prompt_layer(
    layer: Dict[str, Any],
    sl: Optional[Dict[str, Any]],
) -> Tuple[str, List[str]]:
    """Classify a layer for ai_preview.prompt {token} lookup: valid | hidden | attachment | skip."""
    ltype = str(layer.get("type") or "")
    if ltype in ("aiPreview", "group"):
        return "skip", []
    prop = _as_dict(layer.get("property"))
    aliases = _collect_ai_preview_layer_aliases(layer)
    if ltype == "multiImage" and _as_dict(prop.get("multi_image")).get("attachmentMode") is True:
        return "attachment", aliases
    eff_h, _, _ = _extract_layer_hidden_control_info(layer, sl)
    prim = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
    if layer.get("visible") in (False, 0) or (prim and prim in eff_h):
        return "hidden", aliases
    # Runtime resolvePodAiPreviewPromptV2 does not substitute single-image uploads, products, or videos
    if ltype in ("product", "video") or (
        ltype == "image" and _as_dict(prop.get("individuation_image")).get("option") == 3
    ):
        return "skip", aliases
    # Shared consumer layers & static non-editable layers are not buyer-form inputs
    if _as_dict(prop.get("anotherLayer")).get("layer") is not None or (
        isinstance(sl, dict) and bool(sl.get("sharedSourceLayerId"))
    ):
        return "skip", aliases
    if ltype == "image" and _as_dict(prop.get("individuation_image")).get("option") not in (1, 2, 4, 5):
        return "skip", aliases
    if ltype in ("text", "paragraph"):
        ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
        if ind.get("option", 1) in (0, "0"):
            return "skip", aliases
    return "valid", aliases


def _has_unconditional_printable_fallback(
    dict_layers: List[Dict[str, Any]],
    schema_layers_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
) -> bool:
    """Mirror compile-pod-experience.ts fallback check for allowPurchaseWithoutPreview + canvasImage."""
    for l in dict_layers:
        ltype = l.get("type")
        if ltype not in ("image", "text", "paragraph"):
            continue
        lid_s = str(l.get("id", ""))
        sl = (schema_layers_by_id or {}).get(lid_s)
        if _extract_condition_signature(l, sl) is not None:
            continue
        prop = _as_dict(l.get("property"))
        tools = _as_dict(l.get("tools"))
        if ltype == "image":
            inv = _as_dict(prop.get("individuation_image"))
            if inv.get("layerToggle") is True:
                continue
            src = tools.get("src") or l.get("url")
            if isinstance(src, str) and src.strip() and inv.get("renderToCanvas", True) is not False:
                return True
        else:
            bt = _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph"))
            ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
            if ind.get("layerToggle") is True:
                continue
            if bt.get("renderToCanvas", True) is False:
                continue
            req = bt.get("requiredOn") is True or ind.get("requiredOn") is True
            txt = bt.get("text") if isinstance(bt.get("text"), str) else tools.get("text")
            if req or (isinstance(txt, str) and txt.strip()):
                return True
    return False


def validate_template(
    tpl: Any,
    t_idx: int,
    total_templates: int,
    errors: List[str],
    warnings: List[str],
    clipart_children_by_parent: Optional[Dict[int, Set[int]]] = None,
    clipart_category_ids: Optional[Set[int]] = None,
    clipart_options_by_cat: Optional[Dict[int, Set[int]]] = None,
    schema_layers_by_id: Optional[Dict[str, Dict[str, Any]]] = None,
    seen_external_fonts: Optional[Set[str]] = None,
    check_remote_fonts: bool = False,
    canvas_w: Optional[float] = None,
    canvas_h: Optional[float] = None,
    opaque_zip_assets: Optional[Dict[str, bool]] = None,
    target_locale: Optional[str] = None,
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
    single_select_option_ids: Set[str] = set()
    layer_ids: Set[int] = set()
    layer_id_strs: Set[str] = set()
    layers_by_id_str: Dict[str, Dict[str, Any]] = {}
    dict_layers: List[Dict[str, Any]] = []
    for li, l in enumerate(layers):
        if not isinstance(l, dict):
            errors.append(f"{prefix}layers[{li}] must be an object")
            continue
        dict_layers.append(l)
        lid = l.get("id")
        if not isinstance(lid, int) or isinstance(lid, bool):
            errors.append(f"{prefix}Layer missing integer id: {l.get('title', '<untitled>')}")
        else:
            if lid in layer_ids:
                errors.append(f"{prefix}Duplicate layer id: {lid}")
            layer_ids.add(lid)
            layer_id_strs.add(str(lid))
            layers_by_id_str[str(lid)] = l
            if "layer_id" in l and l["layer_id"] != lid:
                warnings.append(f"{prefix}Layer {lid} ({l.get('title', '')}): layer_id ({l['layer_id']}) differs from id ({lid})")
        if l.get("type") == "option":
            bo = _as_dict(_as_dict(l.get("property")).get("base_option"))
            apidata = _as_dict(bo.get("category")).get("apidata")
            seen_opt_ids: Set[int] = set()
            if isinstance(apidata, list):
                for item in apidata:
                    oid = item.get("id") if isinstance(item, dict) else None
                    if isinstance(oid, int) and not isinstance(oid, bool):
                        if oid in seen_opt_ids:
                            errors.append(f"{prefix}Layer {lid}: duplicate option item id {oid} in category.apidata")
                        seen_opt_ids.add(oid)
            if isinstance(lid, int) and not isinstance(lid, bool):
                option_items_by_layer[lid] = seen_opt_ids
                if bo.get("multiple") is not True:
                    single_select_option_ids.add(str(lid))

    # Check index_layer z-order consistency
    idx_layers = [l.get("index_layer") for l in dict_layers if isinstance(l.get("index_layer"), int) and not isinstance(l.get("index_layer"), bool)]
    if len(idx_layers) == len(dict_layers) and dict_layers:
        if idx_layers != sorted(idx_layers, reverse=True):
            warnings.append(
                f"{prefix}layers index_layer values {idx_layers} are not strictly descending "
                "(Pixozy convention: array index 0 = topmost highest index_layer, last = bottommost index_layer 1)"
            )

    # Pre-pass: index aiPreview prompt aliases & AI-bound text layers (avoids previewShow=false FP)
    ai_preview_layer_ids: List[str] = [
        str(l.get("id", "")) for l in dict_layers if l.get("type") == "aiPreview"
    ]
    ai_preview_valid_aliases: Dict[str, List[str]] = {}
    ai_preview_hidden_aliases: Set[str] = set()
    ai_preview_attachment_aliases: Set[str] = set()
    for l in dict_layers:
        lid_s = str(l.get("id", ""))
        sl_pre = (schema_layers_by_id or {}).get(lid_s) if lid_s else None
        status, aliases = _classify_ai_preview_prompt_layer(l, sl_pre)
        if status == "valid":
            for alias in aliases:
                ai_preview_valid_aliases.setdefault(alias, []).append(lid_s)
        elif status == "hidden":
            ai_preview_hidden_aliases.update(aliases)
        elif status == "attachment":
            ai_preview_attachment_aliases.update(aliases)
    ai_preview_ambiguous_aliases: Set[str] = {
        alias for alias, lids in ai_preview_valid_aliases.items() if len(lids) > 1
    }

    ai_bound_text_layer_ids: Set[str] = set()
    ai_canvas_hidden_layer_ids: Set[str] = set()
    ai_ref_clipart_layer_ids: Set[str] = set()
    external_image_target_ids: Set[str] = set()
    fixed_target_owners: Dict[str, str] = {}
    for l in dict_layers:
        l_prop = _as_dict(l.get("property"))
        if l.get("type") == "image":
            iu_ai = _as_dict(_as_dict(l_prop.get("imageUpload")).get("aiProcessing"))
            if isinstance(iu_ai.get("promptInputs"), list):
                for pi in iu_ai["promptInputs"]:
                    if isinstance(pi, dict) and pi.get("layerId") is not None:
                        ai_bound_text_layer_ids.add(str(pi["layerId"]).strip())
            if iu_ai.get("enabled") is True and isinstance(iu_ai.get("referenceLayerId"), str) and iu_ai["referenceLayerId"].strip():
                ai_ref_clipart_layer_ids.add(iu_ai["referenceLayerId"].strip())
        elif l.get("type") == "multiImage":
            mi_ft = _as_dict(l_prop.get("multi_image")).get("fixedTargetLayerIds")
            if isinstance(mi_ft, list):
                for fid in mi_ft:
                    if isinstance(fid, (str, int)) and not isinstance(fid, bool) and str(fid).strip():
                        external_image_target_ids.add(str(fid).strip())
        elif l.get("type") == "aiPreview" and l.get("visible") not in (False, 0):
            l_aip = _as_dict(l_prop.get("ai_preview"))
            if isinstance(l_aip.get("outputLayerIds"), list):
                for oid in l_aip["outputLayerIds"]:
                    if isinstance(oid, str) and oid.strip():
                        external_image_target_ids.add(oid.strip())
            l_ci = l_aip.get("canvasImage")
            if isinstance(l_ci, dict) and isinstance(l_ci.get("hideLayerIds"), list):
                for hid in l_ci["hideLayerIds"]:
                    if isinstance(hid, str) and hid.strip():
                        ai_bound_text_layer_ids.add(hid.strip())
                        if l_ci.get("renderToCanvas") is True:
                            ai_canvas_hidden_layer_ids.add(hid.strip())
            if isinstance(l_aip.get("referenceInputs"), list):
                for ref in l_aip["referenceInputs"]:
                    if isinstance(ref, dict) and ref.get("layerId") is not None:
                        ai_bound_text_layer_ids.add(str(ref["layerId"]).strip())
            l_prompt = l_aip.get("prompt")
            if isinstance(l_prompt, str) and l_prompt.strip():
                for raw_tok in AI_PREVIEW_PLACEHOLDER_RE.findall(l_prompt):
                    tok = raw_tok.strip()
                    if tok in ai_preview_valid_aliases and tok not in ai_preview_ambiguous_aliases:
                        ai_bound_text_layer_ids.update(ai_preview_valid_aliases[tok])

    preview_only_layers: List[str] = []
    production_layers: List[str] = []

    for l in dict_layers:
        lid = l.get("id")
        ltype = l.get("type")
        title = l.get("title", "")
        loc = f"{prefix}Layer {lid} ({title})"
        raw_tools = l.get("tools")
        raw_prop = l.get("property")
        if raw_tools is not None and not isinstance(raw_tools, dict):
            errors.append(f"{loc}: tools must be an object")
        if raw_prop is not None and not isinstance(raw_prop, dict):
            errors.append(f"{loc}: property must be an object")
        tools = _as_dict(raw_tools)
        prop = _as_dict(raw_prop)

        # Track preview vs production isolation
        if ltype == "image":
            inv = _as_dict(prop.get("individuation_image"))
            if inv.get("renderToCanvas", True) is False:
                preview_only_layers.append(f"{lid}:{title}")
            else:
                production_layers.append(f"{lid}:{title}")
        elif ltype in ("text", "paragraph"):
            bt = _as_dict(prop.get("base_text") or prop.get("base_paragraph"))
            if bt.get("renderToCanvas", True) is False:
                preview_only_layers.append(f"{lid}:{title}")
            else:
                production_layers.append(f"{lid}:{title}")
        elif ltype == "aiPreview":
            aip_ci = _as_dict(_as_dict(prop.get("ai_preview")).get("canvasImage"))
            if aip_ci:
                if aip_ci.get("renderToCanvas") is True:
                    production_layers.append(f"{lid}:{title}")
                elif aip_ci.get("previewShow") is True:
                    preview_only_layers.append(f"{lid}:{title}")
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

        # c2. 3D Text Depth (base_text.textDepth) checks (matches packages/pod-schema/src/text-depth.ts)
        if "textDepth" in bt and bt["textDepth"] is not None:
            td = bt["textDepth"]
            if not isinstance(td, dict):
                errors.append(f"{loc}: base_text.textDepth must be an object")
            else:
                if not isinstance(td.get("side"), str) or not HEX6_RE.match(td["side"]):
                    errors.append(f"{loc}: textDepth.side must be a 6-digit hex color #rrggbb")
                if "sideMode" in td and td["sideMode"] is not None and td["sideMode"] not in VALID_TEXT_DEPTH_SIDE_MODES:
                    errors.append(f"{loc}: textDepth.sideMode must be 'auto' or 'fixed' (got {td['sideMode']!r})")
                if not is_finite_num(td.get("depth")) or not (1 <= td["depth"] <= 35):
                    errors.append(f"{loc}: textDepth.depth must be in [1, 35] (got {td.get('depth')!r})")
                if not is_finite_num(td.get("angle")) or not (0 <= td["angle"] <= 360):
                    errors.append(f"{loc}: textDepth.angle must be in [0, 360] (got {td.get('angle')!r})")
                if "material" in td and td["material"] is not None and td["material"] not in VALID_TEXT_DEPTH_MATERIALS:
                    errors.append(f"{loc}: textDepth.material must be one of {sorted(VALID_TEXT_DEPTH_MATERIALS)} (got {td['material']!r})")
                if "bevel" in td and td["bevel"] is not None:
                    check_range(td.get("bevel"), 0, 8, f"{loc} textDepth.bevel", errors)
                if "light" in td and td["light"] is not None:
                    check_range(td.get("light"), 0, 360, f"{loc} textDepth.light", errors)
                if not isinstance(td.get("production"), bool):
                    errors.append(f"{loc}: textDepth.production must be a boolean")
                if (
                    bt.get("backgroundEnabled")
                    or tools.get("effects")
                    or tools.get("shadowEnabled")
                    or tools.get("warp")
                    or tools.get("ringSurface")
                    or tools.get("vertical")
                    or tools.get("embroideryThreads")
                    or (_as_dict(tools.get("ellipseArc")).get("inkFrame"))
                ):
                    errors.append(
                        f"{loc}: textDepth requires plain or curved text without backgroundEnabled, effects, shadowEnabled, warp, ringSurface, vertical, or embroideryThreads"
                    )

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
            if tools.get("imagePerspective") is not None:
                errors.append(f"{loc}: imageContourBorder cannot be combined with tools.imagePerspective")

        # e2. Pixozy Admin image layer parity (top-level layer.url + tools.scaleX/scaleY)
        if ltype == "image":
            img_opt_parity = _as_dict(prop.get("individuation_image")).get("option")
            raw_src = tools.get("src")
            raw_url = l.get("url")
            has_src = (
                (isinstance(raw_src, str) and bool(raw_src.strip()))
                or (isinstance(raw_src, int) and not isinstance(raw_src, bool) and raw_src >= 0)
            )
            has_url = (
                (isinstance(raw_url, str) and bool(raw_url.strip()))
                or (isinstance(raw_url, int) and not isinstance(raw_url, bool) and raw_url >= 0)
            )
            if img_opt_parity in (0, None, 3) and has_src and not has_url:
                errors.append(
                    f"{loc}: image layer defines tools.src ({raw_src!r}) but is missing top-level layer.url — "
                    f"Pixozy Admin canvas and preview only read layer.url, so this layer renders blank!"
                )
            elif img_opt_parity in (0, None, 3) and has_url and not has_src:
                warnings.append(
                    f"{loc}: image layer defines top-level layer.url ({raw_url!r}) without tools.src — "
                    f"set both identically for full Admin + Native V2 parity"
                )
            elif (
                img_opt_parity in (0, None)
                and not has_url
                and not has_src
                and l.get("visible") not in (False, 0)
                and not prop.get("medztClipartFrame")
                and not any(tools.get(dk) is not None for dk in DYNAMIC_IMAGE_TOOL_KEYS)
                and str(lid) not in external_image_target_ids
            ):
                errors.append(
                    f"{loc}: static image layer has neither layer.url nor tools.src — it will render blank in both Pixozy Admin and storefront!"
                )
            elif (
                img_opt_parity in (0, None)
                and isinstance(raw_src, str) and raw_src.strip()
                and isinstance(raw_url, str) and raw_url.strip()
                and raw_src.strip() != raw_url.strip()
            ):
                warnings.append(
                    f"{loc}: static image layer has mismatched top-level layer.url ({raw_url!r}) vs tools.src ({raw_src!r}) — keep both identical"
                )
            for sk in ("scaleX", "scaleY"):
                if sk in tools and tools[sk] is not None:
                    sv = tools[sk]
                    if not is_finite_num(sv) or sv == 0:
                        errors.append(f"{loc}: tools.{sk} must be a non-zero finite number (got {sv!r})")
            if img_opt_parity in (0, None, 3) and (has_src or has_url) and (tools.get("scaleX") is None or tools.get("scaleY") is None):
                warnings.append(
                    f"{loc}: image layer is missing explicit tools.scaleX/scaleY (recommended: 1) — add scaleX: 1, scaleY: 1 for Pixozy Admin canvas parity"
                )

        # e3. 3D Perspective quad checks (matches packages/pod-schema/src/image-perspective.ts)
        if "imagePerspective" in tools and tools["imagePerspective"] is not None:
            ip = tools["imagePerspective"]
            if ltype != "image":
                errors.append(f"{loc}: tools.imagePerspective is only supported on image layers")
            elif not isinstance(ip, dict):
                errors.append(f"{loc}: tools.imagePerspective must be an object")
            else:
                sar = ip.get("sourceAspectRatio")
                sar_valid = is_finite_num(sar) and 0 < sar <= 100
                if not sar_valid:
                    errors.append(f"{loc}: tools.imagePerspective.sourceAspectRatio must be a finite number in (0, 100] (got {sar!r})")
                corners = ip.get("corners")
                if not isinstance(corners, dict):
                    errors.append(f"{loc}: tools.imagePerspective.corners must be an object with tl, tr, br, bl")
                else:
                    pts: List[Tuple[float, float]] = []
                    corners_ok = True
                    for ck in ("tl", "tr", "br", "bl"):
                        pt = corners.get(ck)
                        if not isinstance(pt, dict) or not is_finite_num(pt.get("x")) or not is_finite_num(pt.get("y")):
                            errors.append(f"{loc}: tools.imagePerspective.corners.{ck} must have finite numeric x and y")
                            corners_ok = False
                        elif abs(pt["x"]) > 100 or abs(pt["y"]) > 100:
                            errors.append(f"{loc}: tools.imagePerspective.corners.{ck} coordinates must be within [-100, 100]")
                            corners_ok = False
                        else:
                            pts.append((float(pt["x"]), float(pt["y"])))
                    if corners_ok:
                        crosses = [
                            (pts[(i + 1) % 4][0] - pts[i][0]) * (pts[(i + 2) % 4][1] - pts[(i + 1) % 4][1])
                            - (pts[(i + 1) % 4][1] - pts[i][1]) * (pts[(i + 2) % 4][0] - pts[(i + 1) % 4][0])
                            for i in range(4)
                        ]
                        if not (all(c > 1e-8 for c in crosses) or all(c < -1e-8 for c in crosses)):
                            errors.append(
                                f"{loc}: tools.imagePerspective.corners must form a non-degenerate convex quad in tl->tr->br->bl order"
                            )
                # Align cropAspectRatio on imageUpload type=2 with perspective sourceAspectRatio
                if sar_valid and _as_dict(prop.get("individuation_image")).get("option") == 3:
                    iu_p = _as_dict(prop.get("imageUpload"))
                    if iu_p.get("type") == 2 and iu_p.get("cropMode") != "free":
                        car = iu_p.get("cropAspectRatio")
                        if car is None:
                            warnings.append(
                                f"{loc}: imageUpload (type=2) with tools.imagePerspective should set cropAspectRatio={round(float(sar), 4)} to match sourceAspectRatio"
                            )
                        elif is_finite_num(car) and car > 0 and abs(float(car) - float(sar)) / float(sar) > 0.15:
                            warnings.append(
                                f"{loc}: imageUpload.cropAspectRatio ({car}) differs by >15% from imagePerspective.sourceAspectRatio ({sar}) — uploaded photos may stretch"
                            )

        # f. ImageUpload containAlign & orderedProcessing checks
        raw_iu = prop.get("imageUpload")
        if raw_iu is not None and not isinstance(raw_iu, dict):
            errors.append(f"{loc}: property.imageUpload must be an object")
        iu = _as_dict(raw_iu)
        if "cropAspectRatio" in iu and iu["cropAspectRatio"] is not None:
            car_val = iu["cropAspectRatio"]
            if not is_finite_num(car_val) or car_val <= 0:
                errors.append(f"{loc}: imageUpload.cropAspectRatio must be a positive finite number (got {car_val!r})")
        if "clearOnHide" in iu and iu["clearOnHide"] is not None and not isinstance(iu["clearOnHide"], bool):
            errors.append(f"{loc}: imageUpload.clearOnHide must be a boolean (got {iu['clearOnHide']!r})")
        sl_for_iu = (schema_layers_by_id or {}).get(str(lid)) if lid is not None else None
        raw_cond_f = _as_dict(prop.get("condition"))
        raw_scond_f = _as_dict(sl_for_iu.get("condition")) if isinstance(sl_for_iu, dict) else {}
        cond_scope_f = raw_cond_f.get("scope") or raw_scond_f.get("scope")
        has_upload_cond = bool(_as_dict(raw_cond_f.get("layers")).get("options")) or bool(raw_scond_f.get("rules") or raw_scond_f.get("dependsOnLayerId") is not None)
        if ltype == "image" and _as_dict(prop.get("individuation_image")).get("option") == 3:
            if cond_scope_f == "control" and iu.get("clearOnHide") is not True:
                errors.append(
                    f"{loc}: condition.scope='control' requires imageUpload.clearOnHide=true (real Pixozy schema rejects import otherwise)"
                )
            elif has_upload_cond and iu.get("clearOnHide") is not True:
                warnings.append(
                    f"{loc}: conditional imageUpload layer omits imageUpload.clearOnHide=true — "
                    f"add clearOnHide: true so switching back to a smaller tier (e.g. 12 Photos -> 6 Photos) clears hidden uploads cleanly"
                )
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

        # f2. ImageUpload aiProcessing strict checks (matching Pixozy artwork.ts & upload-ai-prompt-inputs.ts)
        if "aiProcessing" in iu and iu["aiProcessing"] is not None:
            ai = iu["aiProcessing"]
            if not isinstance(ai, dict):
                errors.append(f"{loc}: imageUpload.aiProcessing must be an object")
            else:
                # Strict optional primitive type checks matching Pixozy assertArtworkSchema
                for bool_key in ("enabled", "allowRegenerate"):
                    if bool_key in ai and ai[bool_key] is not None and not isinstance(ai[bool_key], bool):
                        errors.append(f"{loc}: aiProcessing.{bool_key} must be a boolean (got {ai[bool_key]!r})")
                for str_key in ("prompt", "baseImage", "referenceImage"):
                    if str_key in ai and ai[str_key] is not None and not isinstance(ai[str_key], str):
                        errors.append(f"{loc}: aiProcessing.{str_key} must be a string (got {ai[str_key]!r})")

                mode = ai.get("mode")
                if mode is not None and mode != "text-to-image":
                    errors.append(f"{loc}: aiProcessing.mode must be omitted or 'text-to-image' (got {mode!r})")
                prompt_val = ai.get("prompt")
                base_img = ai.get("baseImage")
                ref_img = ai.get("referenceImage")
                ref_layer_id = ai.get("referenceLayerId")
                prompt_inputs = ai.get("promptInputs")

                if mode == "text-to-image":
                    if base_img or ref_img or ref_layer_id:
                        errors.append(f"{loc}: aiProcessing mode='text-to-image' cannot combine with baseImage, referenceImage, or referenceLayerId")
                    if isinstance(prompt_val, str) and UPLOAD_AI_PHOTO_TOKEN in prompt_val:
                        errors.append(f"{loc}: aiProcessing mode='text-to-image' prompt cannot contain {UPLOAD_AI_PHOTO_TOKEN}")

                if ref_img and base_img:
                    errors.append(f"{loc}: aiProcessing.referenceImage cannot combine with baseImage")
                if ref_layer_id is not None:
                    if not isinstance(ref_layer_id, str) or not ref_layer_id.strip() or len(ref_layer_id) > 256 or ref_layer_id in FORBIDDEN_PROTO_IDS:
                        errors.append(f"{loc}: aiProcessing.referenceLayerId must be a valid non-empty layer ID string")
                    else:
                        if ref_img or base_img:
                            errors.append(f"{loc}: aiProcessing.referenceLayerId cannot combine with fixed referenceImage/baseImage")
                        target = layers_by_id_str.get(ref_layer_id)
                        if target is None or ref_layer_id == str(lid):
                            errors.append(f"{loc}: aiProcessing.referenceLayerId '{ref_layer_id}' must reference another layer on the same template")
                        else:
                            t_inv = _as_dict(_as_dict(target.get("property")).get("individuation_image"))
                            if target.get("type") != "image" or t_inv.get("option") not in (1, 2):
                                errors.append(
                                    f"{loc}: aiProcessing.referenceLayerId '{ref_layer_id}' must target an independent clipart (option: 1) or clipartGroup (option: 2) image layer"
                                )

                declared_tokens: Set[str] = set()
                if prompt_inputs is not None:
                    max_inputs = 31 if ref_layer_id else 32
                    if not isinstance(prompt_inputs, list) or len(prompt_inputs) == 0 or len(prompt_inputs) > max_inputs:
                        errors.append(f"{loc}: aiProcessing.promptInputs must be an array of 1 to {max_inputs} entries")
                    else:
                        for pi, entry in enumerate(prompt_inputs):
                            if not isinstance(entry, dict):
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}] must be an object")
                                continue
                            bad_keys = sorted(set(entry.keys()) - {"token", "layerId", "kind"})
                            if bad_keys:
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}] has unsupported keys: {bad_keys}")
                            tok = entry.get("token")
                            ref_lid = entry.get("layerId")
                            kind = entry.get("kind")
                            if (
                                not isinstance(tok, str)
                                or not tok
                                or tok != tok.strip()
                                or len(tok) > 128
                                or FORBIDDEN_TOKEN_CHARS_RE.search(tok)
                                or tok == "当前上传图片"
                            ):
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}].token '{tok}' is invalid")
                            elif tok in declared_tokens:
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}] duplicate token '{tok}'")
                            else:
                                declared_tokens.add(tok)
                            if kind is not None and kind not in ("text", "option"):
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}].kind must be 'text' or 'option' (got {kind!r})")
                            if not isinstance(ref_lid, str) or not ref_lid or ref_lid in FORBIDDEN_PROTO_IDS:
                                errors.append(f"{loc}: aiProcessing.promptInputs[{pi}].layerId must be a non-empty string")
                            else:
                                target = layers_by_id_str.get(ref_lid)
                                if target is None:
                                    errors.append(f"{loc}: aiProcessing.promptInputs[{pi}].layerId '{ref_lid}' does not match any layer id")
                                elif kind == "option":
                                    bo_t = _as_dict(_as_dict(target.get("property")).get("base_option"))
                                    opts_t = _as_dict(bo_t.get("category")).get("apidata")
                                    if target.get("type") != "option" or not isinstance(opts_t, list) or not opts_t:
                                        errors.append(f"{loc}: aiProcessing.promptInputs[{pi}] kind='option' must reference an option layer with non-empty apidata")
                                else:
                                    if target.get("type") not in ("text", "paragraph"):
                                        errors.append(f"{loc}: aiProcessing.promptInputs[{pi}] kind='text' must reference a text or paragraph layer")

                if ai.get("enabled") is True:
                    if not isinstance(prompt_val, str) or not prompt_val.strip():
                        errors.append(f"{loc}: aiProcessing.enabled=true requires a non-empty prompt")
                    else:
                        used_tokens: Set[str] = set()
                        undeclared_tokens: List[str] = []

                        def _check_tok(m: re.Match[str]) -> str:
                            full = m.group(0)
                            if full.startswith("{{") or full == UPLOAD_AI_PHOTO_TOKEN:
                                return ""
                            tok_name = m.group(1)
                            if tok_name not in declared_tokens:
                                undeclared_tokens.append(tok_name)
                            else:
                                used_tokens.add(tok_name)
                            return ""

                        remaining = PROMPT_TOKEN_RE.sub(_check_tok, prompt_val)
                        for ut in undeclared_tokens:
                            errors.append(f"{loc}: aiProcessing.prompt references undeclared token '{{{ut}}}' (add to promptInputs or use {UPLOAD_AI_PHOTO_TOKEN})")
                        if STRAY_BRACE_RE.search(remaining):
                            errors.append(f"{loc}: aiProcessing.prompt contains unmatched curly braces")
                        unused = sorted(declared_tokens - used_tokens)
                        if unused:
                            errors.append(f"{loc}: aiProcessing.promptInputs declares unused token(s): {unused}")

                    for img_key, img_val in (("baseImage", base_img), ("referenceImage", ref_img)):
                        if img_val:
                            if not isinstance(img_val, str) or not (
                                img_val.lower().startswith("https://")
                                or img_val.startswith("/uploads/")
                                or img_val.startswith("uploads/")
                            ):
                                errors.append(f"{loc}: aiProcessing.{img_key} must use an https:// URL or bundled /uploads/... ZIP path")

        # f2b. imageEffectSet metadata parity check (Admin effect selector needs imageEffectList)
        eff_set = iu.get("imageEffectSet")
        if isinstance(eff_set, dict):
            eff_list_codes = eff_set.get("imageEffects")
            if isinstance(eff_list_codes, list) and len(eff_list_codes) > 0:
                eff_meta = eff_set.get("imageEffectList")
                if not isinstance(eff_meta, list) or len(eff_meta) == 0:
                    warnings.append(
                        f"{loc}: imageUpload.imageEffectSet.imageEffects is non-empty ({eff_list_codes!r}) "
                        f"without matching imageEffectList metadata — Pixozy Admin effect selector will appear blank!"
                    )

        # f3. Clipart (option: 1) & ClipartGroup (option: 2) + categoryFollow + reposition checks
        if ltype == "image":
            img_opt = _as_dict(prop.get("individuation_image")).get("option")
            if "clipart_reposition" in tools and tools["clipart_reposition"] is not None:
                _validate_clipart_placement(tools["clipart_reposition"], f"{loc} tools.clipart_reposition", errors)
            if "grouped_reposition" in tools and tools["grouped_reposition"] is not None:
                gr = tools["grouped_reposition"]
                if not isinstance(gr, dict):
                    errors.append(f"{loc}: tools.grouped_reposition must be an object")
                else:
                    for cid_k, pl_val in gr.items():
                        if not isinstance(cid_k, str) or not POS_INT_STR_RE.match(cid_k):
                            errors.append(f"{loc}: tools.grouped_reposition key '{cid_k}' must be a positive integer string")
                        else:
                            _validate_clipart_placement(pl_val, f"{loc} tools.grouped_reposition[{cid_k}]", errors)

            if img_opt == 1:
                cl = prop.get("clipart")
                if not isinstance(cl, dict):
                    errors.append(f"{loc}: individuation_image.option=1 requires property.clipart object")
                else:
                    raw_cat = cl.get("category")
                    if raw_cat is not None and not isinstance(raw_cat, dict):
                        errors.append(f"{loc}: clipart.category must be an object")
                    else:
                        cat_obj = _as_dict(raw_cat)
                        cat_id = cat_obj.get("valueCategoryId")
                        if cat_id is not None and not _is_pos_int(cat_id):
                            errors.append(f"{loc}: clipart.category.valueCategoryId must be a positive integer")
                        inline_opts: Set[int] = set()
                        if isinstance(cat_obj.get("apidata"), list):
                            for item in cat_obj["apidata"]:
                                if isinstance(item, dict) and _is_pos_int(item.get("id")):
                                    inline_opts.add(item["id"])
                        known_opts: Set[int] = set(inline_opts)
                        if _is_pos_int(cat_id) and clipart_options_by_cat and cat_id in clipart_options_by_cat:
                            known_opts |= clipart_options_by_cat[cat_id]
                        val_def = cat_obj.get("valueDefault")
                        if val_def is not None:
                            if not _is_pos_int(val_def):
                                errors.append(f"{loc}: clipart.category.valueDefault must be a positive integer (got {val_def!r})")
                            elif known_opts and val_def not in known_opts:
                                errors.append(
                                    f"{loc}: clipart.category.valueDefault ({val_def}) does not belong to category {cat_id} options"
                                )

            if img_opt == 2:
                cg = prop.get("clipartGroup")
                if not isinstance(cg, dict):
                    errors.append(f"{loc}: individuation_image.option=2 requires property.clipartGroup object")
                else:
                    raw_grp = cg.get("group")
                    if raw_grp is not None and not isinstance(raw_grp, dict):
                        errors.append(f"{loc}: clipartGroup.group must be an object")
                        grp = {}
                    else:
                        grp = _as_dict(raw_grp)

                    root_cat_id = grp.get("valueCategoryId")
                    if not _is_pos_int(root_cat_id):
                        errors.append(f"{loc}: clipartGroup.group.valueCategoryId must be a positive integer")
                    elif clipart_category_ids and root_cat_id not in clipart_category_ids:
                        warnings.append(f"{loc}: clipartGroup root category {root_cat_id} not found in top-level resource/clipart_categories")

                    root_children = (clipart_children_by_parent or {}).get(root_cat_id) if _is_pos_int(root_cat_id) else None
                    def_grp_id = grp.get("valueDefaultGroup")
                    if def_grp_id is not None:
                        if not _is_pos_int(def_grp_id):
                            errors.append(f"{loc}: clipartGroup.group.valueDefaultGroup must be a positive integer (got {def_grp_id!r})")
                        elif root_children and def_grp_id not in root_children:
                            errors.append(
                                f"{loc}: clipartGroup.group.valueDefaultGroup ({def_grp_id}) is not a child of root category {root_cat_id}"
                            )

                    def_opt_id = grp.get("valueDefault")
                    if def_opt_id is not None:
                        if not _is_pos_int(def_opt_id):
                            errors.append(f"{loc}: clipartGroup.group.valueDefault must be a positive integer (got {def_opt_id!r})")
                        elif _is_pos_int(def_grp_id) and clipart_options_by_cat and def_grp_id in clipart_options_by_cat:
                            if def_opt_id not in clipart_options_by_cat[def_grp_id]:
                                errors.append(
                                    f"{loc}: clipartGroup.group.valueDefault ({def_opt_id}) does not belong to default child category {def_grp_id}"
                                )

                    def_by_cat = cg.get("defaultOptionIdsByCategoryId")
                    if def_by_cat is not None:
                        if not isinstance(def_by_cat, dict):
                            errors.append(f"{loc}: clipartGroup.defaultOptionIdsByCategoryId must be an object")
                        else:
                            for ck, ov in def_by_cat.items():
                                if not isinstance(ck, str) or not POS_INT_STR_RE.match(ck) or not _is_pos_int(ov):
                                    errors.append(f"{loc}: clipartGroup.defaultOptionIdsByCategoryId entry {ck!r}:{ov!r} requires positive integer IDs")
                                else:
                                    ck_int = int(ck)
                                    if root_children and ck_int not in root_children:
                                        errors.append(
                                            f"{loc}: clipartGroup.defaultOptionIdsByCategoryId category {ck_int} is not a child of root category {root_cat_id}"
                                        )
                                    elif clipart_options_by_cat and ck_int in clipart_options_by_cat and ov not in clipart_options_by_cat[ck_int]:
                                        errors.append(
                                            f"{loc}: clipartGroup.defaultOptionIdsByCategoryId[{ck_int}] option {ov} does not belong to category {ck_int}"
                                        )

                    cf = cg.get("categoryFollow")
                    if cf is not None:
                        if not isinstance(cf, dict):
                            errors.append(f"{loc}: clipartGroup.categoryFollow must be an object")
                        else:
                            src_raw = cf.get("sourceLayerId")
                            src_str = str(src_raw) if isinstance(src_raw, (str, int)) and not isinstance(src_raw, bool) and str(src_raw).strip() else ""
                            cmap = cf.get("categoryIdsBySourceCategoryId")
                            if not src_str or not isinstance(cmap, dict) or len(cmap) == 0:
                                errors.append(f"{loc}: clipartGroup.categoryFollow requires sourceLayerId and non-empty categoryIdsBySourceCategoryId")
                            else:
                                src_layer = layers_by_id_str.get(src_str)
                                if src_layer is None or src_str == str(lid):
                                    errors.append(f"{loc}: clipartGroup.categoryFollow.sourceLayerId '{src_str}' must reference another layer on the same template")
                                else:
                                    src_prop = _as_dict(src_layer.get("property"))
                                    src_inv = _as_dict(src_prop.get("individuation_image"))
                                    src_cg = src_prop.get("clipartGroup")
                                    if src_layer.get("type") != "image" or src_inv.get("option") != 2 or not isinstance(src_cg, dict) or src_cg.get("categoryFollow") is not None:
                                        errors.append(
                                            f"{loc}: clipartGroup.categoryFollow.sourceLayerId '{src_str}' must reference an independent clipartGroup (option: 2) layer without categoryFollow"
                                        )
                                    else:
                                        src_grp = src_cg.get("group")
                                        if not isinstance(src_grp, dict):
                                            errors.append(f"{loc}: clipartGroup.categoryFollow source layer '{src_str}' has invalid clipartGroup.group")
                                        else:
                                            src_root_id = src_grp.get("valueCategoryId")
                                            src_children = (clipart_children_by_parent or {}).get(src_root_id) if _is_pos_int(src_root_id) else None
                                            tgt_children = root_children
                                            for sk, tv in cmap.items():
                                                if not isinstance(sk, str) or not POS_INT_STR_RE.match(sk) or not _is_pos_int(tv):
                                                    errors.append(f"{loc}: clipartGroup.categoryFollow mapping {sk!r} -> {tv!r} requires positive integer category IDs")
                                                else:
                                                    sk_int = int(sk)
                                                    if src_children and sk_int not in src_children:
                                                        errors.append(f"{loc}: clipartGroup.categoryFollow source category {sk_int} is not a child of source root {src_root_id}")
                                                    if tgt_children and tv not in tgt_children:
                                                        errors.append(f"{loc}: clipartGroup.categoryFollow target category {tv} is not a child of target root {root_cat_id}")

        # g. Shared layer (anotherLayer) & ai_preview reference checks
        al = prop.get("anotherLayer")
        if isinstance(al, dict) and al.get("layer") is not None:
            ref_id = str(al["layer"])
            if ref_id not in layer_id_strs:
                errors.append(f"{loc}: anotherLayer.layer '{ref_id}' does not match any layer id")

        aip = prop.get("ai_preview")
        if ltype == "aiPreview" and aip is None:
            errors.append(f"{loc}: aiPreview layer requires property.ai_preview object")
        elif aip is not None and not isinstance(aip, dict):
            errors.append(f"{loc}: property.ai_preview must be an object")
        elif isinstance(aip, dict):
            for bk in ("allowRegenerate", "allowPurchaseWithoutPreview", "requiredOn"):
                if bk in aip and aip[bk] is not None and not isinstance(aip[bk], bool):
                    errors.append(f"{loc}: ai_preview.{bk} must be a boolean (got {aip[bk]!r})")
            for uk in ("baseImage", "referenceImage", "previewUrl"):
                if uk in aip and aip[uk] is not None and aip[uk] != "":
                    if not _is_valid_asset_or_https_url(aip[uk]):
                        errors.append(f"{loc}: ai_preview.{uk} must be a valid https:// or /uploads/... path (got {aip[uk]!r})")

            has_ref_inputs = False
            if "referenceInputs" in aip and aip["referenceInputs"] is not None:
                ref_inputs = aip["referenceInputs"]
                if not isinstance(ref_inputs, list) or len(ref_inputs) == 0:
                    errors.append(f"{loc}: ai_preview.referenceInputs must be a non-empty array")
                else:
                    has_ref_inputs = True
                    for ri, ref in enumerate(ref_inputs):
                        if not isinstance(ref, dict):
                            errors.append(f"{loc}: ai_preview.referenceInputs[{ri}] must be an object")
                            continue
                        raw_ref_id = ref.get("layerId")
                        ref_id = str(raw_ref_id).strip() if isinstance(raw_ref_id, (str, int)) and not isinstance(raw_ref_id, bool) else ""
                        if not ref_id or ref_id not in layer_id_strs:
                            errors.append(f"{loc}: ai_preview.referenceInputs[{ri}].layerId '{ref_id}' does not match any layer id")
                        if "index" in ref and ref["index"] is not None:
                            idx_v = ref["index"]
                            if not isinstance(idx_v, int) or isinstance(idx_v, bool) or idx_v < 0:
                                errors.append(f"{loc}: ai_preview.referenceInputs[{ri}].index must be a non-negative integer")

            if ltype == "aiPreview" and not has_ref_inputs:
                base_img = aip.get("baseImage")
                if not isinstance(base_img, str) or not base_img.strip():
                    errors.append(
                        f"{loc}: ai_preview.baseImage is required when referenceInputs is not set (Pixozy Admin rejects empty baseImage)"
                    )

            if ltype == "aiPreview":
                aip_prompt = aip.get("prompt")
                if not isinstance(aip_prompt, str) or not aip_prompt.strip():
                    errors.append(f"{loc}: ai_preview.prompt must be a non-empty string")
                else:
                    seen_aip_toks: Set[str] = set()
                    for raw_tok in AI_PREVIEW_PLACEHOLDER_RE.findall(aip_prompt):
                        tok = raw_tok.strip()
                        if not tok or tok in seen_aip_toks:
                            continue
                        seen_aip_toks.add(tok)
                        if tok in ai_preview_ambiguous_aliases:
                            errors.append(
                                f"{loc}: ai_preview.prompt token '{{{tok}}}' is ambiguous across multiple layers {ai_preview_valid_aliases.get(tok)} — use unique layer labels or numeric IDs"
                            )
                        elif tok in ai_preview_attachment_aliases and tok not in ai_preview_valid_aliases:
                            errors.append(
                                f"{loc}: ai_preview.prompt token '{{{tok}}}' references an attachment-only multiImage layer (cannot be bound to AI prompt)"
                            )
                        elif tok in ai_preview_valid_aliases:
                            continue
                        elif tok in ai_preview_hidden_aliases:
                            errors.append(
                                f"{loc}: ai_preview.prompt token '{{{tok}}}' references a hidden/invisible layer — keep visible=1 and disable previewShow/renderToCanvas instead of hiding the control"
                            )
                        else:
                            errors.append(
                                f"{loc}: ai_preview.prompt token '{{{tok}}}' does not match any visible buyer-editable layer label or ID"
                            )

            has_output_layers = "outputLayerIds" in aip and aip["outputLayerIds"] is not None
            if has_output_layers:
                out_ids = aip["outputLayerIds"]
                if not isinstance(out_ids, list) or len(out_ids) == 0:
                    errors.append(f"{loc}: ai_preview.outputLayerIds must be a non-empty array of unique image layer IDs")
                else:
                    seen_out: Set[str] = set()
                    for oi, oid in enumerate(out_ids):
                        if not isinstance(oid, str) or not oid.strip():
                            errors.append(f"{loc}: ai_preview.outputLayerIds[{oi}] must be a non-empty string")
                            continue
                        oid_s = oid.strip()
                        if oid_s in seen_out:
                            errors.append(f"{loc}: ai_preview.outputLayerIds contains duplicate layer ID '{oid_s}'")
                        seen_out.add(oid_s)
                        target_l = layers_by_id_str.get(oid_s)
                        if target_l is None:
                            errors.append(f"{loc}: ai_preview.outputLayerIds[{oi}] '{oid_s}' does not match any layer id")
                        elif target_l.get("type") != "image":
                            errors.append(f"{loc}: ai_preview.outputLayerIds[{oi}] '{oid_s}' must reference an image layer (got '{target_l.get('type')}')")

            if "canvasImage" in aip and aip["canvasImage"] is not None:
                ci = aip["canvasImage"]
                if not isinstance(ci, dict):
                    errors.append(f"{loc}: ai_preview.canvasImage must be an object")
                else:
                    if ltype != "aiPreview":
                        errors.append(f"{loc}: ai_preview.canvasImage is only supported on type='aiPreview' layers")
                    if has_output_layers:
                        errors.append(f"{loc}: ai_preview.canvasImage cannot be combined with ai_preview.outputLayerIds")
                    if len(ai_preview_layer_ids) != 1:
                        errors.append(
                            f"{loc}: ai_preview.canvasImage requires exactly 1 aiPreview layer on the template (found {len(ai_preview_layer_ids)}: {ai_preview_layer_ids})"
                        )
                    tw, th = tools.get("width"), tools.get("height")
                    if not (is_finite_num(tw) and is_finite_num(th) and 1 <= tw <= 32768 and 1 <= th <= 32768):
                        errors.append(
                            f"{loc}: ai_preview.canvasImage requires finite tools.width and tools.height in 1..32768 (got {tw!r}x{th!r})"
                        )
                    if not isinstance(ci.get("fit"), str) or ci["fit"] not in VALID_AI_CANVAS_FITS:
                        errors.append(f"{loc}: ai_preview.canvasImage.fit must be 'contain' or 'cover' (got {ci.get('fit')!r})")
                    align_v = ci.get("alignment")
                    if not isinstance(align_v, int) or isinstance(align_v, bool) or not (0 <= align_v <= 8):
                        errors.append(f"{loc}: ai_preview.canvasImage.alignment must be an integer 0..8 (got {align_v!r})")
                    ci_bool_ok = True
                    for cbk in ("trimTransparent", "previewShow", "renderToCanvas", "renderToMirrorCanvas"):
                        if not isinstance(ci.get(cbk), bool):
                            errors.append(f"{loc}: ai_preview.canvasImage.{cbk} must be a boolean (got {ci.get(cbk)!r})")
                            ci_bool_ok = False
                    if ci_bool_ok and not (ci["previewShow"] or ci["renderToCanvas"] or ci["renderToMirrorCanvas"]):
                        errors.append(
                            f"{loc}: ai_preview.canvasImage requires at least one of previewShow, renderToCanvas, or renderToMirrorCanvas to be true"
                        )
                    hide_ids = ci.get("hideLayerIds")
                    if not isinstance(hide_ids, list):
                        errors.append(f"{loc}: ai_preview.canvasImage.hideLayerIds must be an array of layer ID strings")
                    else:
                        seen_hide: Set[str] = set()
                        for hi, hid in enumerate(hide_ids):
                            if not isinstance(hid, str) or not hid.strip():
                                errors.append(f"{loc}: ai_preview.canvasImage.hideLayerIds[{hi}] must be a non-empty string")
                                continue
                            hid_s = hid.strip()
                            if hid_s in seen_hide:
                                errors.append(f"{loc}: ai_preview.canvasImage.hideLayerIds contains duplicate ID '{hid_s}'")
                            seen_hide.add(hid_s)
                            h_target = layers_by_id_str.get(hid_s)
                            if h_target is None:
                                errors.append(f"{loc}: ai_preview.canvasImage.hideLayerIds[{hi}] '{hid_s}' does not match any layer id")
                            elif h_target.get("type") not in ("text", "paragraph", "image"):
                                errors.append(
                                    f"{loc}: ai_preview.canvasImage.hideLayerIds[{hi}] '{hid_s}' must reference a text, paragraph, or image layer (got '{h_target.get('type')}')"
                                )
                    if (
                        aip.get("allowPurchaseWithoutPreview") is True
                        and ci.get("renderToCanvas") is True
                        and not _has_unconditional_printable_fallback(dict_layers, schema_layers_by_id)
                    ):
                        errors.append(
                            f"{loc}: ai_preview.allowPurchaseWithoutPreview=true with canvasImage.renderToCanvas=true requires at least one unconditional printable fallback image/text layer"
                        )

        # h. Option, additional fees & multi-select quantity checks
        if ltype == "option":
            raw_bo = prop.get("base_option")
            if raw_bo is not None and not isinstance(raw_bo, dict):
                errors.append(f"{loc}: property.base_option must be an object")
            bo = _as_dict(raw_bo)
            bo_cat = _as_dict(bo.get("category"))
            apidata = bo_cat.get("apidata") if isinstance(bo_cat.get("apidata"), list) else []
            valid_ids = {item["id"] for item in apidata if isinstance(item, dict) and isinstance(item.get("id"), int) and not isinstance(item.get("id"), bool)}
            apidata_price_by_id = {
                item["id"]: item.get("price")
                for item in apidata
                if isinstance(item, dict) and isinstance(item.get("id"), int) and not isinstance(item.get("id"), bool)
            }
            pval = _as_dict(bo.get("price")).get("value")
            if bo.get("priceOn") is True:
                if not isinstance(pval, list) or not pval:
                    errors.append(f"{loc}: priceOn=true requires base_option.price.value array")
                else:
                    seen_price_ids: Set[int] = set()
                    for entry in pval:
                        if not isinstance(entry, dict):
                            errors.append(f"{loc}: price.value entries must be objects")
                            continue
                        oid = entry.get("id")
                        price = entry.get("price")
                        if oid not in valid_ids:
                            errors.append(f"{loc}: price.value references unknown option id {oid}")
                        elif oid in seen_price_ids:
                            errors.append(f"{loc}: base_option.price.value contains duplicate option id {oid}")
                        else:
                            seen_price_ids.add(oid)
                        if not is_finite_num(price) or price < 0:
                            errors.append(f"{loc}: invalid fee price {price!r} for option id {oid}")
                        elif oid in apidata_price_by_id and is_finite_num(apidata_price_by_id[oid]):
                            if abs(float(apidata_price_by_id[oid]) - float(price)) > 1e-6:
                                warnings.append(
                                    f"{loc}: option id {oid} price mismatch between base_option.price.value ({price}) "
                                    f"and category.apidata[].price ({apidata_price_by_id[oid]}) — keep both synchronized"
                                )
                    for oid, api_price in apidata_price_by_id.items():
                        if is_finite_num(api_price) and float(api_price) > 0 and oid not in seen_price_ids:
                            errors.append(
                                f"{loc}: option id {oid} sets category.apidata[].price={api_price} > 0 "
                                f"but is missing from base_option.price.value — Pixozy checkout reads fees only from price.value and will silently charge $0!"
                            )
            else:
                nonzero_items: List[str] = []
                for oid, api_price in apidata_price_by_id.items():
                    if is_finite_num(api_price) and float(api_price) > 0:
                        nonzero_items.append(f"apidata[{oid}]={api_price}")
                if isinstance(pval, list):
                    for entry in pval:
                        if isinstance(entry, dict) and is_finite_num(entry.get("price")) and float(entry["price"]) > 0:
                            nonzero_items.append(f"price.value[{entry.get('id')}]={entry['price']}")
                if nonzero_items:
                    warnings.append(
                        f"{loc}: option defines non-zero price(s) ({', '.join(nonzero_items[:4])}) while base_option.priceOn is not true — "
                        f"checkout will silently charge $0 unless base_option.priceOn: true is enabled!"
                    )
            if bo.get("multiple") is True:
                if bo_cat.get("valueDefault") is not None:
                    warnings.append(f"{loc}: multiple=true should use category.valueDefaultIds (array) instead of valueDefault")
                mn, mx = bo.get("minSelections"), bo.get("maxSelections")
                if is_finite_num(mn) and is_finite_num(mx) and mn > mx:
                    errors.append(f"{loc}: minSelections ({mn}) > maxSelections ({mx})")
            qty = bo.get("quantity")
            if isinstance(qty, dict):
                qids = qty.get("optionIds") if isinstance(qty.get("optionIds"), list) else []
                for qid in qids:
                    if qid not in valid_ids:
                        errors.append(f"{loc}: quantity.optionIds references unknown option id {qid}")
                qmn, qmx = qty.get("minTotal"), qty.get("maxTotal")
                if is_finite_num(qmn) and is_finite_num(qmx) and qmn > qmx:
                    errors.append(f"{loc}: quantity.minTotal ({qmn}) > maxTotal ({qmx})")

        # i. Calendar checks
        if ltype == "calendar":
            raw_cal = prop.get("calendar")
            if raw_cal is not None and not isinstance(raw_cal, dict):
                errors.append(f"{loc}: property.calendar must be an object")
            cal = _as_dict(raw_cal)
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

        # i2. Multi-Image layer checks (including fixedTargetLayerIds Admin preview caveat)
        if ltype == "multiImage":
            raw_mi = prop.get("multi_image")
            if raw_mi is not None and not isinstance(raw_mi, dict):
                errors.append(f"{loc}: property.multi_image must be an object")
            mi = _as_dict(raw_mi)
            mi_min, mi_max = mi.get("minCount"), mi.get("maxCount")
            if mi_min is not None and (not isinstance(mi_min, int) or isinstance(mi_min, bool) or mi_min < 0):
                errors.append(f"{loc}: multi_image.minCount must be a non-negative integer (got {mi_min!r})")
            if mi_max is not None and (not isinstance(mi_max, int) or isinstance(mi_max, bool) or mi_max <= 0):
                errors.append(f"{loc}: multi_image.maxCount must be a positive integer (got {mi_max!r})")
            if (
                isinstance(mi_min, int) and not isinstance(mi_min, bool)
                and isinstance(mi_max, int) and not isinstance(mi_max, bool)
                and mi_min > mi_max
            ):
                errors.append(f"{loc}: multi_image.minCount ({mi_min}) cannot exceed maxCount ({mi_max})")
            if "fixedTargetLayerIds" in mi and mi["fixedTargetLayerIds"] is not None:
                ft_ids = mi["fixedTargetLayerIds"]
                if not isinstance(ft_ids, list) or len(ft_ids) == 0:
                    errors.append(f"{loc}: multi_image.fixedTargetLayerIds must be a non-empty array of unique image layer IDs")
                else:
                    seen_ft: Set[str] = set()
                    for fi, fid in enumerate(ft_ids):
                        if not isinstance(fid, (str, int)) or isinstance(fid, bool) or not str(fid).strip():
                            errors.append(f"{loc}: multi_image.fixedTargetLayerIds[{fi}] must be a non-empty layer ID")
                            continue
                        fid_s = str(fid).strip()
                        if fid_s in seen_ft:
                            errors.append(f"{loc}: multi_image.fixedTargetLayerIds contains duplicate layer ID '{fid_s}'")
                        seen_ft.add(fid_s)
                        target_l = layers_by_id_str.get(fid_s)
                        if target_l is None:
                            errors.append(f"{loc}: multi_image.fixedTargetLayerIds[{fi}] '{fid_s}' does not match any layer id")
                        elif target_l.get("type") != "image":
                            errors.append(f"{loc}: multi_image.fixedTargetLayerIds[{fi}] '{fid_s}' must reference an image layer (got '{target_l.get('type')}')")
                        else:
                            prev_owner = fixed_target_owners.get(fid_s)
                            if prev_owner is not None and prev_owner != str(lid):
                                errors.append(
                                    f"{loc}: multi_image.fixedTargetLayerIds[{fi}] '{fid_s}' is already claimed by multiImage Layer {prev_owner} — fixed targets must be unique across the template"
                                )
                            else:
                                fixed_target_owners[fid_s] = str(lid)
                            target_opt = _as_dict(_as_dict(target_l.get("property")).get("individuation_image")).get("option")
                            if target_opt not in (0, None):
                                warnings.append(
                                    f"{loc}: multi_image.fixedTargetLayerIds[{fi}] '{fid_s}' targets a non-static image layer (option={target_opt}) — bind fixedTargetLayerIds to static (option=0) target layers"
                                )
                    if isinstance(mi_max, int) and not isinstance(mi_max, bool) and len(ft_ids) != mi_max:
                        warnings.append(
                            f"{loc}: multi_image.fixedTargetLayerIds count ({len(ft_ids)}) differs from maxCount ({mi_max})"
                        )
                    warnings.append(
                        f"{loc}: multi_image.fixedTargetLayerIds only live-previews on the Native V2 storefront — "
                        f"Pixozy Admin right-side preview does NOT wire multiImage uploads into target layers; "
                        f"for multi-frame real-time photo preview in both Admin and storefront, prefer independent imageUpload (option: 3) layers with tools.imagePerspective"
                    )

        # j. Condition references
        cond = prop.get("condition")
        if isinstance(cond, dict):
            cond_scope = cond.get("scope")
            if cond_scope is not None:
                if cond_scope not in ("layer", "control"):
                    errors.append(f"{loc}: condition.scope must be 'layer' or 'control' (got {cond_scope!r})")
                elif cond_scope == "control":
                    is_img_upload = (
                        ltype == "image"
                        and _as_dict(prop.get("individuation_image")).get("option") == 3
                        and isinstance(prop.get("imageUpload"), dict)
                    )
                    if not is_img_upload:
                        errors.append(f"{loc}: condition.scope='control' requires an imageUpload (option=3) layer")
            cond_layers = _as_dict(cond.get("layers"))
            cond_action = cond_layers.get("action")
            if cond_action is not None and cond_action not in ("show", "hide"):
                errors.append(f"{loc}: condition.layers.action must be 'show' or 'hide' (got {cond_action!r})")
            cond_opts = cond_layers.get("options") if isinstance(cond_layers.get("options"), list) else []
            for c in cond_opts:
                if not isinstance(c, dict):
                    continue
                watch = c.get("watch_option")
                raw_desired = c.get("desired_value")
                desired = raw_desired if isinstance(raw_desired, list) else []
                if watch == lid:
                    errors.append(f"{loc}: condition watch_option {watch} cannot reference itself")
                elif watch not in layer_ids:
                    errors.append(f"{loc}: condition watch_option {watch} does not match any layer id")
                else:
                    if isinstance(raw_desired, list) and len(raw_desired) == 0:
                        warnings.append(
                            f"{loc}: condition on watch_option {watch} has empty desired_value [] — rule will never match any option"
                        )
                    elif watch in option_items_by_layer:
                        for dv in desired:
                            if dv not in option_items_by_layer[watch]:
                                errors.append(f"{loc}: condition desired_value {dv} not found in option layer {watch}")

        # k. Hidden controls slot mismatch, form sanity, external font & production consistency checks
        sl = (schema_layers_by_id or {}).get(str(lid)) if lid is not None else None
        eff_hidden, mm_hidden, mm_groups = _extract_layer_hidden_control_info(l, sl)
        expected_slot = PRIMARY_SLOT_BY_LAYER_TYPE.get(str(ltype or ""))
        if mm_hidden:
            bad_desc = ", ".join(f"{src}='{slot}'" for src, slot in mm_hidden)
            errors.append(
                f"{loc}: hidden control type mismatch ({bad_desc}) for layer type '{ltype}' "
                f"(expected '{expected_slot or ltype}') — control may unexpectedly appear on the buyer form!"
            )
        if mm_groups and not mm_hidden:
            bad_desc = ", ".join(f"{src}='{slot}'" for src, slot in mm_groups)
            warnings.append(f"{loc}: control group slot mismatch ({bad_desc}) for layer type '{ltype}'")

        # Form sanity: redundant single-option visible selector & hidden-required-without-default
        if ltype == "option":
            bo = _as_dict(prop.get("base_option"))
            bo_cat = _as_dict(bo.get("category"))
            apidata = bo_cat.get("apidata") if isinstance(bo_cat.get("apidata"), list) else []
            has_fee = bo.get("priceOn") is True and any(
                is_finite_num(p.get("price")) and p.get("price") > 0
                for p in (_as_dict(bo.get("price")).get("value") or [])
                if isinstance(p, dict)
            )
            has_toggle = bo.get("toggle") is not None or (isinstance(sl, dict) and _as_dict(_as_dict(sl.get("config")).get("option")).get("toggle") is not None)
            if "option" not in eff_hidden and len(apidata) <= 1 and not has_fee and not has_toggle:
                only_name = apidata[0].get("name") if apidata and isinstance(apidata[0], dict) else "<empty>"
                warnings.append(
                    f"{loc}: visible option layer has only {len(apidata)} choice ({only_name!r}) with no fee/toggle — "
                    f"redundant on buyer form; hide via hiddenControls: ['option'] while keeping defaultOptionId"
                )
            if "option" in eff_hidden and bo.get("requiredOn") is True and bo_cat.get("valueDefault") is None:
                errors.append(f"{loc}: hidden required option layer has no default value (category.valueDefault)")
            if l.get("visible") is not False and "option" not in eff_hidden and INTERNAL_CONTROL_TITLE_RE.search(str(title)):
                warnings.append(
                    f"{loc}: looks like an internal/variant-mapping control field exposed to buyers — "
                    f"hide via hiddenControls: ['option'] while preserving its internal variant/condition bindings"
                )

        # Production consistency: customizable buyer-facing layer excluded from production
        if ltype == "image":
            inv = _as_dict(prop.get("individuation_image"))
            if (
                inv.get("option") in (1, 2, 3)
                and "image" not in eff_hidden
                and inv.get("previewShow", True) is not False
                and inv.get("renderToCanvas", True) is False
                and str(lid) not in ai_ref_clipart_layer_ids
            ):
                warnings.append(
                    f"{loc}: buyer-customizable image layer is visible in preview (previewShow=true) "
                    f"but excluded from production (renderToCanvas=false) — buyer edits may be missing from factory print!"
                )
        elif ltype in ("text", "paragraph"):
            bt = _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph"))
            raw_ind = prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph")
            ind = _as_dict(raw_ind)
            is_shared_text = (
                _as_dict(prop.get("anotherLayer")).get("layer") is not None
                or bt.get("option") == 2
                or (isinstance(sl, dict) and bool(sl.get("sharedSourceLayerId")))
            )
            if l.get("visible") is not False and ind.get("option", 1) not in (0, "0") and "text" not in eff_hidden:
                if INTERNAL_CONTROL_TITLE_RE.search(str(title)):
                    warnings.append(
                        f"{loc}: looks like an internal helper text field exposed to buyers"
                    )
                if ltype == "text" and not is_shared_text:
                    if isinstance(raw_ind, dict):
                        it_val = raw_ind.get("inputType")
                        if not (isinstance(it_val, int) and not isinstance(it_val, bool) and it_val in (1, 2, 3, 4, 5)):
                            errors.append(
                                f"{loc}: editable text layer individuation_text.inputType must be an integer in 1..5 "
                                f"(1=text, 2=number, 3=date, 4=english, 5=time; got {it_val!r}) — "
                                f"Pixozy Admin preview form renders NO text input box without it!"
                            )
                    elif raw_ind is None:
                        warnings.append(
                            f"{loc}: editable text layer omits property.individuation_text "
                            f"(recommended: option=1, inputType=1, inputParse=1, inputLimit=...)"
                        )
                if (
                    ind.get("inputLimit") is None
                    and any(k in d for d in (bt, ind) for k in ("maxLen", "maxLength"))
                ):
                    warnings.append(
                        f"{loc}: text max length uses non-standard key ('maxLen'/'maxLength') without "
                        f"individuation_text.inputLimit — Pixozy importer only maps inputLimit and will drop the limit!"
                    )
                if (
                    ind.get("inputMinLength") is None
                    and any("minLength" in d for d in (bt, ind))
                ):
                    warnings.append(
                        f"{loc}: text min length uses non-standard key 'minLength' without "
                        f"individuation_text.inputMinLength — Pixozy importer only maps inputMinLength!"
                    )
                if bt.get("defaultText") is not None and bt.get("text") is None:
                    warnings.append(
                        f"{loc}: base_text uses non-standard 'defaultText' without 'text' — "
                        f"Pixozy Admin/importer reads base_text.text!"
                    )
                is_ai_bound_text = str(lid) in ai_bound_text_layer_ids
                if bt.get("previewShow", True) is False and not is_ai_bound_text:
                    warnings.append(
                        f"{loc}: buyer-editable text layer has previewShow=false — custom name/text will NOT appear in storefront preview!"
                    )
                if bt.get("previewShow", True) is not False and bt.get("renderToCanvas", True) is False and str(lid) not in ai_canvas_hidden_layer_ids:
                    warnings.append(
                        f"{loc}: buyer-editable text layer is visible in preview (previewShow=true) "
                        f"but excluded from production (renderToCanvas=false)!"
                    )
                op_val = tools.get("opacity")
                if is_finite_num(op_val) and op_val <= 0:
                    warnings.append(f"{loc}: buyer-editable text layer has opacity={op_val} — text will be invisible!")
                stroke_col = tools.get("stroke")
                stroke_w = tools.get("strokeWidth")
                if isinstance(stroke_col, str) and stroke_col.strip() and is_finite_num(stroke_w):
                    if stroke_w <= 0:
                        warnings.append(
                            f"{loc}: text layer defines stroke color {stroke_col!r} with strokeWidth={stroke_w} — outer stroke/border will NOT render!"
                        )
                    elif tools.get("strokeEnable") is not True:
                        warnings.append(
                            f"{loc}: text layer sets stroke={stroke_col!r} and strokeWidth={stroke_w} without tools.strokeEnable=true — "
                            f"Pixozy importer silently drops stroke on ordinary text unless strokeEnable=true!"
                        )
                tx, ty = tools.get("left"), tools.get("top")
                if canvas_w and canvas_h and is_finite_num(tx) and is_finite_num(ty):
                    if tx < -canvas_w * 0.2 or tx > canvas_w * 1.2 or ty < -canvas_h * 0.2 or ty > canvas_h * 1.2:
                        warnings.append(
                            f"{loc}: buyer-editable text position ({tx}, {ty}) falls outside canvas {canvas_w}x{canvas_h} — text may not be visible!"
                        )

        # Canonical pixozy.schema condition graph validation (Bug 2)
        if isinstance(sl, dict) and isinstance(sl.get("condition"), dict):
            scond = sl["condition"]
            srules = scond.get("rules") if isinstance(scond.get("rules"), list) else []
            if not srules and scond.get("dependsOnLayerId") is not None:
                srules = [{"dependsOnLayerId": scond.get("dependsOnLayerId"), "values": scond.get("values") or ([scond["value"]] if scond.get("value") is not None else [])}]
            for r_idx, r in enumerate(srules):
                if not isinstance(r, dict) or r.get("dependsOnLayerId") is None:
                    continue
                dep_id = str(r["dependsOnLayerId"])
                if dep_id not in layer_id_strs or dep_id == str(lid):
                    errors.append(
                        f"{loc}: pixozy.schema condition rule[{r_idx}] dependsOnLayerId '{dep_id}' does not match another layer on this template"
                    )
                elif dep_id.isdigit() and int(dep_id) in option_items_by_layer and option_items_by_layer[int(dep_id)]:
                    valid_dep_opts = {str(x) for x in option_items_by_layer[int(dep_id)]}
                    for dv in (r.get("values") if isinstance(r.get("values"), list) else []):
                        dv_s = str(dv)
                        if dv_s not in ("*", "-1") and dv_s.isdigit() and dv_s not in valid_dep_opts:
                            errors.append(
                                f"{loc}: pixozy.schema condition rule[{r_idx}] value '{dv_s}' not found in option layer {dep_id} (breaks color/option switching!)"
                            )

        # External font URL compatibility check
        font_urls_to_check: List[str] = []
        if isinstance(tools.get("fontUrl"), str) and tools["fontUrl"].strip():
            font_urls_to_check.append(tools["fontUrl"].strip())
        if isinstance(sl, dict):
            s_furl = _as_dict(_as_dict(_as_dict(sl.get("config")).get("text")).get("render")).get("fontUrl")
            if isinstance(s_furl, str) and s_furl.strip() and s_furl.strip() not in font_urls_to_check:
                font_urls_to_check.append(s_furl.strip())
        for furl in font_urls_to_check:
            if furl.lower().startswith("http://"):
                errors.append(f"{loc}: insecure HTTP font URL is not supported: {furl}")
            elif furl.lower().startswith("https://"):
                host = furl.split("://", 1)[1].split("/", 1)[0].lower()
                is_first_party = any(host == sfx or host.endswith("." + sfx) for sfx in PIXOZY_FIRST_PARTY_HOST_SUFFIXES)
                if not is_first_party and (seen_external_fonts is None or furl not in seen_external_fonts):
                    if seen_external_fonts is not None:
                        seen_external_fonts.add(furl)
                    warnings.append(
                        f"{loc}: external third-party font URL ({furl}) is not bundled in ZIP or hosted on Pixozy assets "
                        "(risk of expiry/CORS failure)"
                    )
                if check_remote_fonts:
                    remote_err = _check_remote_font_url(furl)
                    if remote_err:
                        errors.append(f"{loc}: remote font URL unreachable ({remote_err}): {furl}")

    # l. Z-order occlusion check: opaque or backdrop-like image overlapping buyer-editable text below it
    if canvas_w and canvas_h and canvas_w > 0 and canvas_h > 0:
        canvas_area = canvas_w * canvas_h
        overlay_hints = ("sheen", "gloss", "overlay", "frame", "border", "reflection", "highlight", "glass", "shadow", "light")
        backdrop_hints = ("bg", "background", "mockup", "blanket", "base", "backdrop", "surface", "fabric", "sock", "plaque")
        opaque_images: List[Tuple[int, str, Any, Tuple[float, float, float, float]]] = []
        editable_texts: List[Tuple[int, str, Any, Optional[Tuple[float, float, float, float]]]] = []
        for idx_pos, l in enumerate(dict_layers):
            ltype = l.get("type")
            lid = l.get("id")
            title = str(l.get("title") or "")
            tools = _as_dict(l.get("tools"))
            prop = _as_dict(l.get("property"))
            z = l.get("index_layer") if isinstance(l.get("index_layer"), int) and not isinstance(l.get("index_layer"), bool) else (len(dict_layers) - idx_pos)
            if ltype == "image":
                inv = _as_dict(prop.get("individuation_image"))
                img_opt = inv.get("option", 0)
                op = tools.get("opacity", 1)
                bbox = _layer_bbox(tools)
                if not bbox:
                    continue
                area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                src_str = str(tools.get("src") or l.get("url") or "").strip()
                src_low = src_str.lower()
                src_key = src_low.lstrip("/")
                looks_like_overlay = any(h in title.lower() or h in src_low for h in overlay_hints)
                looks_like_backdrop = any(h in title.lower() or h in src_low for h in backdrop_hints)
                is_definitely_opaque = src_low.endswith((".jpg", ".jpeg")) or (
                    opaque_zip_assets is not None and opaque_zip_assets.get(src_key) is True
                )
                is_known_transparent = opaque_zip_assets is not None and opaque_zip_assets.get(src_key) is False
                # Flag if: (a) definitely opaque (JPEG or non-alpha PNG) covering >=50% canvas, OR
                #          (b) full-canvas (>=75%) backdrop-named layer (unless known transparent non-backdrop overlay)
                should_flag = (
                    (is_definitely_opaque and area >= canvas_area * 0.50)
                    or (looks_like_backdrop and area >= canvas_area * 0.75 and not is_known_transparent)
                )
                if (
                    img_opt in (0, 1, 2)
                    and inv.get("previewShow", True) is not False
                    and (not is_finite_num(op) or op >= 0.85)
                    and not looks_like_overlay
                    and should_flag
                ):
                    opaque_images.append((z, title, lid, bbox))
            elif ltype in ("text", "paragraph"):
                bt_t = _as_dict(prop.get("base_text") if ltype == "text" else prop.get("base_paragraph"))
                ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
                sl_t = (schema_layers_by_id or {}).get(str(lid)) if lid is not None else None
                eff_h, _, _ = _extract_layer_hidden_control_info(l, sl_t)
                is_ai_only_hidden = str(lid) in ai_bound_text_layer_ids and bt_t.get("previewShow", True) is False
                if ind.get("option", 1) not in (0, "0") and "text" not in eff_h and not is_ai_only_hidden:
                    editable_texts.append((z, title, lid, _layer_bbox(tools)))
        for tz, ttitle, tlid, tbox in editable_texts:
            for iz, ititle, ilid, ibox in opaque_images:
                if iz > tz and (tbox is None or _boxes_overlap(ibox, tbox)):
                    warnings.append(
                        f"{prefix}Layer {ilid} ({ititle}, index_layer={iz}) is an opaque/backdrop image placed ABOVE "
                        f"editable text Layer {tlid} ({ttitle}, index_layer={tz}) — custom text may be completely covered in preview!"
                    )

    # m. Text ghosting / simultaneous overlapping text layers check (Bug 3)
    vis_text_entries: List[Tuple[str, str, Tuple[float, float, float, float], Optional[Any], str]] = []
    for l in dict_layers:
        if l.get("type") not in ("text", "paragraph"):
            continue
        if l.get("visible") is False:
            continue
        lid_s = str(l.get("id", ""))
        title = str(l.get("title") or "")
        prop = _as_dict(l.get("property"))
        bt = _as_dict(prop.get("base_text") if l.get("type") == "text" else prop.get("base_paragraph"))
        if bt.get("previewShow", True) is False:
            continue
        tools = _as_dict(l.get("tools"))
        op_v = tools.get("opacity")
        if is_finite_num(op_v) and op_v <= 0:
            continue
        tbox = _layer_bbox(tools)
        if not tbox:
            continue
        sl_t = (schema_layers_by_id or {}).get(lid_s)
        csig = _extract_condition_signature(l, sl_t)
        al = _as_dict(prop.get("anotherLayer"))
        shared_src = str(al.get("layer") or (sl_t.get("sharedSourceLayerId") if isinstance(sl_t, dict) else "") or "")
        vis_text_entries.append((lid_s, title, tbox, csig, shared_src))

    reported_ghost_pairs: Set[Tuple[str, str]] = set()
    for i in range(len(vis_text_entries)):
        id1, t1, b1, c1, s1 = vis_text_entries[i]
        for j in range(i + 1, len(vis_text_entries)):
            id2, t2, b2, c2, s2 = vis_text_entries[j]
            if _box_overlap_ratio(b1, b2) < 0.35:
                continue
            same_cond = c1 is not None and c1 == c2
            both_uncond_dup = (
                c1 is None
                and c2 is None
                and (
                    (s1 and s1 == s2)
                    or (s1 and s1 == id2)
                    or (s2 and s2 == id1)
                    or (t1.strip().lower() == t2.strip().lower() and t1.strip() != "")
                )
            )
            if same_cond or both_uncond_dup:
                pair = (min(id1, id2), max(id1, id2))
                if pair not in reported_ghost_pairs:
                    reported_ghost_pairs.add(pair)
                    reason = "identical condition rules" if same_cond else "both unconditional on same text/source"
                    warnings.append(
                        f"{prefix}Text ghosting conflict: Layer {id1} ({t1}) and Layer {id2} ({t2}) overlap at the same canvas position "
                        f"with {reason} — both may render simultaneously causing double/ghosted text!"
                    )

    # m2. Production imageUpload bounding-box overlap check (catches hidden back-side uploads colliding with front uploads on factory print)
    prod_upload_entries: List[Tuple[str, str, Tuple[float, float, float, float], Optional[Any]]] = []
    for l in dict_layers:
        if l.get("type") != "image" or l.get("visible") in (False, 0):
            continue
        prop = _as_dict(l.get("property"))
        inv = _as_dict(prop.get("individuation_image"))
        if inv.get("option") != 3 or inv.get("renderToCanvas", True) is False:
            continue
        tools = _as_dict(l.get("tools"))
        ubox = _layer_bbox(tools)
        if not ubox:
            continue
        lid_s = str(l.get("id", ""))
        title = str(l.get("title") or "")
        sl_u = (schema_layers_by_id or {}).get(lid_s)
        csig = _extract_condition_signature(l, sl_u)
        prod_upload_entries.append((lid_s, title, ubox, csig))

    for i in range(len(prod_upload_entries)):
        id1, t1, b1, c1 = prod_upload_entries[i]
        for j in range(i + 1, len(prod_upload_entries)):
            id2, t2, b2, c2 = prod_upload_entries[j]
            ratio = _box_overlap_ratio(b1, b2)
            if ratio < 0.20:
                continue
            if _conditions_mutually_exclusive(c1, c2, single_select_option_ids):
                continue
            warnings.append(
                f"{prefix}Production upload overlap: Layer {id1} ({t1}) and Layer {id2} ({t2}) overlap by "
                f"{ratio * 100:.0f}% on the production canvas (renderToCanvas=true) and are not mutually exclusive — "
                f"printed buyer photos will collide in factory output; place previewShow=false extra photos in clear non-overlapping canvas margins!"
            )

    # n. Unwired visual option check (Bug 2 & 6) & Multi-variant Size default consistency check (Bug 4)
    referenced_layer_ids: Set[str] = set()
    for l in dict_layers:
        lid_s = str(l.get("id", ""))
        _collect_layer_references(l.get("property"), lid_s, referenced_layer_ids)
        _collect_layer_references(l.get("tools"), lid_s, referenced_layer_ids)
        sl_l = (schema_layers_by_id or {}).get(lid_s)
        if isinstance(sl_l, dict):
            _collect_layer_references(sl_l, lid_s, referenced_layer_ids)

    size_option_defaults: List[Tuple[str, str, str]] = []
    uncond_visible_inputs: Dict[Tuple[str, str], List[str]] = {}
    for l in dict_layers:
        ltype = str(l.get("type") or "")
        lid_s = str(l.get("id", ""))
        title = str(l.get("title") or "")
        prop = _as_dict(l.get("property"))
        sl_l = (schema_layers_by_id or {}).get(lid_s)
        eff_h, _, _ = _extract_layer_hidden_control_info(l, sl_l)
        csig = _extract_condition_signature(l, sl_l)
        al = _as_dict(prop.get("anotherLayer"))
        is_shared = al.get("layer") is not None or (isinstance(sl_l, dict) and bool(sl_l.get("sharedSourceLayerId")))

        # Track duplicate unconditional visible buyer inputs (Bug 1 — skip static non-editable text!)
        prim = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
        is_editable_input = True
        if ltype in ("text", "paragraph"):
            ind = _as_dict(prop.get("individuation_text") if ltype == "text" else prop.get("individuation_paragraph"))
            if ind.get("option", 1) in (0, "0"):
                is_editable_input = False
        if (
            l.get("visible") is not False
            and ltype in ("text", "paragraph", "option")
            and is_editable_input
            and prim not in eff_h
            and csig is None
            and not is_shared
            and title.strip()
        ):
            uncond_visible_inputs.setdefault((ltype, title.strip().lower()), []).append(lid_s)

        # Target-locale buyer-facing label & option translation audit (v2.3.0 — inspect ALL buyer-rendered label fields!)
        if target_locale and target_locale.lower() != "en" and l.get("visible") is not False and prim not in eff_h and not is_shared:
            is_buyer_field = (
                (ltype == "option")
                or (ltype in ("text", "paragraph") and is_editable_input)
                or (ltype == "image" and _as_dict(prop.get("individuation_image")).get("option") in (1, 2, 3))
                or (ltype == "calendar")
                or (ltype == "aiPreview")
            )
            if is_buyer_field:
                label_candidates: List[Tuple[str, str]] = []
                if title.strip():
                    label_candidates.append(("title", title.strip()))
                if ltype == "text":
                    it_title = _as_dict(prop.get("individuation_text")).get("title")
                    if isinstance(it_title, str) and it_title.strip():
                        label_candidates.append(("individuation_text.title", it_title.strip()))
                elif ltype == "paragraph":
                    ip_title = _as_dict(prop.get("individuation_paragraph")).get("title")
                    if isinstance(ip_title, str) and ip_title.strip():
                        label_candidates.append(("individuation_paragraph.title", ip_title.strip()))
                elif ltype == "option":
                    bo_text = _as_dict(prop.get("base_option")).get("text")
                    if isinstance(bo_text, str) and bo_text.strip():
                        label_candidates.append(("base_option.text", bo_text.strip()))
                elif ltype == "image":
                    for subk in ("individuation_image", "imageUpload", "clipart", "clipartGroup"):
                        st_val = _as_dict(prop.get(subk)).get("title")
                        if isinstance(st_val, str) and st_val.strip():
                            label_candidates.append((f"{subk}.title", st_val.strip()))
                elif ltype == "calendar":
                    cal_title = _as_dict(prop.get("calendar")).get("title")
                    if isinstance(cal_title, str) and cal_title.strip():
                        label_candidates.append(("calendar.title", cal_title.strip()))
                elif ltype == "aiPreview":
                    aip_title = _as_dict(prop.get("ai_preview")).get("title")
                    if isinstance(aip_title, str) and aip_title.strip():
                        label_candidates.append(("ai_preview.title", aip_title.strip()))
                if isinstance(sl_l, dict) and isinstance(sl_l.get("label"), str) and sl_l["label"].strip():
                    label_candidates.append(("pixozy.schema.label", sl_l["label"].strip()))

                untrans_label_hits: List[str] = []
                seen_hit_vals: Set[str] = set()
                for field_src, val_str in label_candidates:
                    if UNTRANSLATED_EN_BUYER_LABEL_RE.match(val_str):
                        dedup_key = f"{field_src}={val_str.lower()}"
                        if dedup_key not in seen_hit_vals:
                            seen_hit_vals.add(dedup_key)
                            untrans_label_hits.append(f"{field_src}={val_str!r}")
                if untrans_label_hits:
                    warnings.append(
                        f"{prefix}Layer {lid_s} ({title}): visible buyer-facing label ({', '.join(untrans_label_hits)}) "
                        f"appears untranslated English for target locale '{target_locale}'!"
                    )
            if ltype == "option":
                cognate_vals = LOCALE_COGNATE_OPTION_VALUES.get(target_locale, set())
                bo_opts = _as_dict(_as_dict(prop.get("base_option")).get("category")).get("apidata")
                if isinstance(bo_opts, list):
                    untrans_vals = [
                        str(item["name"])
                        for item in bo_opts
                        if isinstance(item, dict)
                        and isinstance(item.get("name"), str)
                        and item["name"].strip().lower() in UNTRANSLATED_EN_OPTION_VALUE_SET
                        and item["name"].strip().lower() not in cognate_vals
                    ]
                    if untrans_vals:
                        warnings.append(
                            f"{prefix}Layer {lid_s} ({title}): visible option choices {untrans_vals[:5]} appear untranslated English "
                            f"for target locale '{target_locale}'!"
                        )

        if ltype == "option":
            bo = _as_dict(prop.get("base_option"))
            bo_cat = _as_dict(bo.get("category"))
            apidata = bo_cat.get("apidata") if isinstance(bo_cat.get("apidata"), list) else []
            has_fee = bo.get("priceOn") is True and any(
                is_finite_num(p.get("price")) and p.get("price") > 0
                for p in (_as_dict(bo.get("price")).get("value") or [])
                if isinstance(p, dict)
            )
            if (
                l.get("visible") is not False
                and "option" not in eff_h
                and len(apidata) >= 2
                and not has_fee
                and VISUAL_OPTION_TITLE_RE.search(title)
                and lid_s not in referenced_layer_ids
            ):
                warnings.append(
                    f"{prefix}Layer {lid_s} ({title}): visual/color option layer has {len(apidata)} choices "
                    f"but is not referenced by any condition, color link, or selection binding — switching it may NOT update preview!"
                )
            # Check multi-variant size default consistency (Bug 4 — normalize string/int IDs & schema fallback)
            size_tokens_present: Set[str] = set()
            def_id = bo_cat.get("valueDefault")
            if def_id is None and isinstance(sl_l, dict):
                def_id = _as_dict(_as_dict(sl_l.get("config")).get("option")).get("defaultOptionId")
            def_id_str = str(def_id) if def_id is not None else None
            def_size_tok: Optional[str] = None
            for item in apidata:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    st = _extract_size_token(item["name"])
                    if st:
                        size_tokens_present.add(st)
                        if def_id_str is not None and item.get("id") is not None and str(item.get("id")) == def_id_str:
                            def_size_tok = st
            if len(size_tokens_present) >= 2 and def_size_tok is not None:
                size_option_defaults.append((lid_s, title, def_size_tok))

    for (lt, norm_title), ids in uncond_visible_inputs.items():
        if len(ids) > 1:
            warnings.append(
                f"{prefix}Duplicate visible unconditional {lt} input '{norm_title}' on layers {ids} — may show duplicate fields on buyer form!"
            )

    if len(size_option_defaults) >= 2:
        distinct_defaults = {tok for _, _, tok in size_option_defaults}
        if len(distinct_defaults) > 1:
            desc = ", ".join(f"Layer {lid} ({t})='{tok}'" for lid, t, tok in size_option_defaults)
            warnings.append(
                f"{prefix}Multi-variant size default mismatch across option layers ({desc}) — "
                f"initial preview may mix inconsistent size configurations!"
            )

    if not production_layers:
        errors.append(f"{prefix}No printable production layers found (all layers have renderToCanvas=false)!")

    return preview_only_layers, production_layers, len(layers)


def validate_zip(
    zip_path: Path,
    check_remote_fonts: bool = False,
    target_locale: Optional[str] = None,
    password: str = DEFAULT_PIXOZY_ZIP_PASSWORD,
) -> Tuple[List[str], List[str], Dict[str, Any]]:
    errors: List[str] = []
    warnings: List[str] = []
    norm_locale = normalize_locale(target_locale)
    if norm_locale and norm_locale not in SUPPORTED_STOREFRONT_LOCALES:
        warnings.append(
            f"Unrecognized --target-locale {target_locale!r} — font glyph coverage check skipped "
            f"(supported Pixozy locales: {', '.join(sorted(SUPPORTED_STOREFRONT_LOCALES))})"
        )
    summary: Dict[str, Any] = {
        "skill_version": read_skill_version(),
        **({"target_locale": norm_locale} if norm_locale else {}),
    }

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
            if (info.flag_bits & 0x1) and info.compress_type != 99:
                errors.append(
                    f"ZIP entry uses unsupported legacy ZipCrypto encryption (method={info.compress_type}): {norm} — "
                    "Pixozy Admin only accepts unencrypted ZIP or WinZip AES (method 99, e.g. Pixozy Tools 123456)!"
                )
            if info.flag_bits & 0x8:
                errors.append(
                    f"ZIP entry uses streaming data descriptor (flags & 0x8): {norm} — rejected by Pixozy Admin importer!"
                )
            entries_lower[norm.lower()] = info

        if is_zip_winzip_aes(infos):
            summary["encryption"] = "winzip-aes"
        else:
            summary["encryption"] = "none"

        info_key = None
        if "uploads/custom/export/info.txt" in entries_lower:
            info_key = "uploads/custom/export/info.txt"
        elif "artwork.json" in entries_lower:
            info_key = "artwork.json"
        else:
            for k in entries_lower:
                if k.endswith("/info.txt") or k.endswith(".json"):
                    info_key = k
                    break

        if not info_key:
            return errors + ["Missing required manifest: uploads/custom/export/info.txt or artwork.json"], warnings, summary

        try:
            raw_bytes = read_zip_entry_bytes(zf, zip_path, entries_lower[info_key], password=password)
            raw_doc = json.loads(raw_bytes.decode("utf-8-sig"))
        except Exception as e:
            return errors + [f"Failed to read/parse {info_key}: {e}"], warnings, summary

        fmt, artwork_data, canonical_schema = unwrap_pixozy_manifest(raw_doc)
        summary["format"] = fmt
        summary["manifest"] = info_key
        summary["files_in_zip"] = len(entries_lower)

        if fmt == "canonical_pixozy_schema" and canonical_schema is not None:
            summary["name"] = canonical_schema.get("name", "<unnamed>")
            mk = _as_dict(canonical_schema.get("mockup"))
            summary["canvas"] = f"{mk.get('width')}x{mk.get('height')}"
            summary["template_count"] = 1
            schema_layers = [sl for sl in (canonical_schema.get("layers") or []) if isinstance(sl, dict)]
            summary["layer_count"] = len(schema_layers)
            schema_ids = {str(sl.get("id")) for sl in schema_layers if sl.get("id") is not None}
            detected_schema_comps: Set[str] = set()
            for sl in schema_layers:
                ltype = str(sl.get("type") or "")
                allowed = VALID_CONTROL_SLOTS_BY_LAYER_TYPE.get(ltype)
                hc = sl.get("hiddenControls")
                if isinstance(hc, list) and allowed is not None:
                    for slot in hc:
                        if isinstance(slot, str) and slot not in allowed:
                            errors.append(
                                f"Layer {sl.get('id')} ({sl.get('label', '')}): hidden control type mismatch "
                                f"(hiddenControls='{slot}') for layer type '{ltype}'"
                            )
                if isinstance(sl.get("condition"), dict):
                    detected_schema_comps.add("conditions")
                    sc = sl["condition"]
                    srules = sc.get("rules") if isinstance(sc.get("rules"), list) else (
                        [{"dependsOnLayerId": sc.get("dependsOnLayerId")}] if sc.get("dependsOnLayerId") is not None else []
                    )
                    for r_idx, r in enumerate(srules):
                        if isinstance(r, dict) and r.get("dependsOnLayerId") is not None:
                            dep = str(r["dependsOnLayerId"])
                            if dep not in schema_ids or dep == str(sl.get("id", "")):
                                errors.append(
                                    f"Layer {sl.get('id')} ({sl.get('label', '')}): condition rule[{r_idx}] "
                                    f"dependsOnLayerId '{dep}' does not match another layer"
                                )
                if ltype in ("calendar", "aiPreview", "multiImage", "neon", "scrabble"):
                    detected_schema_comps.add(ltype)
                if norm_locale and norm_locale.lower() != "en":
                    prim_s = PRIMARY_SLOT_BY_LAYER_TYPE.get(ltype)
                    hc_set = {s for s in (hc if isinstance(hc, list) else []) if isinstance(s, str)}
                    if prim_s not in hc_set and not sl.get("sharedSourceLayerId"):
                        s_label = str(sl.get("label") or "").strip()
                        if s_label and UNTRANSLATED_EN_BUYER_LABEL_RE.match(s_label):
                            warnings.append(
                                f"Layer {sl.get('id')} ({s_label}): visible buyer-facing label (pixozy.schema.label={s_label!r}) "
                                f"appears untranslated English for target locale '{norm_locale}'!"
                            )
                        if ltype == "option":
                            cognate_vals = LOCALE_COGNATE_OPTION_VALUES.get(norm_locale, set())
                            s_opts = _as_dict(_as_dict(sl.get("config")).get("option")).get("options")
                            if isinstance(s_opts, list):
                                bad_o = [
                                    str(o["name"])
                                    for o in s_opts
                                    if isinstance(o, dict)
                                    and isinstance(o.get("name"), str)
                                    and o["name"].strip().lower() in UNTRANSLATED_EN_OPTION_VALUE_SET
                                    and o["name"].strip().lower() not in cognate_vals
                                ]
                                if bad_o:
                                    warnings.append(
                                        f"Layer {sl.get('id')} ({s_label}): visible option choices {bad_o[:5]} appear untranslated English "
                                        f"for target locale '{norm_locale}'!"
                                    )
            all_s_msgs = errors + warnings
            summary["compatibility"] = {
                "status": "BLOCKED" if errors else ("NEEDS_REVIEW" if warnings else "READY"),
                "production_ready": len(errors) == 0 and len(schema_layers) > 0,
                "detected_components": sorted(detected_schema_comps),
                "risk_counts": {
                    "hidden_control_mismatches": sum(1 for m in all_s_msgs if "hidden control type mismatch" in m),
                    "internal_control_leaks": 0,
                    "unwired_visual_options": sum(1 for m in all_s_msgs if "dependsOnLayerId" in m),
                    "text_ghosting_conflicts": 0,
                    "lost_stroke_or_invisible_text": 0,
                    "size_default_mismatches": 0,
                    "preview_occlusion_or_pip": 0,
                    "external_fonts": 0,
                    "missing_locale_glyphs": sum(1 for m in all_s_msgs if "missing-glyph boxes" in m),
                    "untranslated_buyer_labels": sum(1 for m in all_s_msgs if "appear untranslated English" in m or "appears untranslated English" in m),
                },
            }
            return errors, warnings, summary

        data = artwork_data if isinstance(artwork_data, dict) else {}
        summary["name"] = data.get("name", "<unnamed>")
        summary["canvas"] = f"{data.get('width')}x{data.get('high')}"

        # 1. Check canvas dimensions
        for dim in ("width", "high"):
            val = data.get(dim)
            if not is_finite_num(val) or val <= 0:
                errors.append(f"Top-level '{dim}' must be a positive number (got {val!r})")

        # 1b. Check img_pool index bounds when present (e.g. Pixozy Admin exports)
        if isinstance(data.get("img_pool"), list):
            _check_img_pool_bounds(data, len(data["img_pool"]), errors)

        # 2. Check all /uploads/... references exist in ZIP + validate font structures + warn on orphans
        refs: Set[str] = set()
        collect_upload_refs(raw_doc, refs)
        missing_refs = sorted(r for r in refs if r not in entries_lower)
        for m in missing_refs:
            errors.append(f"Referenced asset missing from ZIP: /{m}")
        summary["referenced_assets"] = len(refs)

        opaque_zip_assets: Dict[str, bool] = {}
        for entry_key, zinfo in entries_lower.items():
            ext = Path(entry_key).suffix.lower()
            if ext in FONT_EXTENSIONS:
                try:
                    fbytes = read_zip_entry_bytes(zf, zip_path, zinfo, password=password)
                except Exception as exc:
                    errors.append(f"Failed to decrypt/read font /{entry_key}: {exc}")
                    continue
                font_err = validate_font_bytes(fbytes)
                if font_err:
                    errors.append(f"Invalid or corrupt font file /{entry_key}: {font_err}")
                elif norm_locale and norm_locale in LOCALE_REQUIRED_CHARS:
                    missing_glyphs = check_font_locale_glyphs(fbytes, norm_locale)
                    if missing_glyphs:
                        sample = "".join(missing_glyphs[:12])
                        warnings.append(
                            f"Bundled font /{entry_key} is missing {len(missing_glyphs)} required '{norm_locale}' glyph(s) "
                            f"({sample}) — localized buyer names/text may render as missing-glyph boxes (□□)!"
                        )
            elif ext in (".jpg", ".jpeg"):
                opaque_zip_assets[entry_key] = True
            elif ext == ".png":
                try:
                    op_flag = _is_png_opaque(read_zip_entry_bytes(zf, zip_path, zinfo, password=password))
                except Exception:
                    op_flag = None
                if op_flag is not None:
                    opaque_zip_assets[entry_key] = op_flag
            if entry_key != info_key and entry_key not in refs:
                warnings.append(f"Unreferenced file in ZIP (unused bloat): /{entry_key}")

        canvas_w = float(data["width"]) if is_finite_num(data.get("width")) and data["width"] > 0 else None
        canvas_h = float(data["high"]) if is_finite_num(data.get("high")) and data["high"] > 0 else None

        # Detect whether any template already embeds a full-canvas preview-only background mockup (Mode A)
        has_embedded_full_mockup = False
        raw_tpls = data.get("templates") if isinstance(data.get("templates"), list) else []
        if canvas_w and canvas_h:
            for tpl_item in raw_tpls:
                if not isinstance(tpl_item, dict):
                    continue
                for l in tpl_item.get("layers") or []:
                    if not isinstance(l, dict) or l.get("type") != "image":
                        continue
                    inv = _as_dict(_as_dict(l.get("property")).get("individuation_image"))
                    tl = _as_dict(l.get("tools"))
                    bbox = _layer_bbox(tl)
                    op = tl.get("opacity", 1) if is_finite_num(tl.get("opacity")) else 1
                    if inv.get("renderToCanvas") is False and inv.get("previewShow", True) is not False and op >= 0.85 and bbox:
                        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
                        if area >= canvas_w * canvas_h * 0.8:
                            has_embedded_full_mockup = True
                            break
                if has_embedded_full_mockup:
                    break

        # 3. Validate imported_previews 1:1 natural pixel dimension rule + picture-in-picture guard
        plan_cfg = _as_dict(data.get("plan_config"))
        imp = plan_cfg.get("imported_previews")
        if isinstance(imp, dict) and isinstance(imp.get("images"), list):
            for idx, img in enumerate(imp["images"]):
                if not isinstance(img, dict):
                    errors.append(f"imported_previews.images[{idx}] must be an object")
                    continue
                url = str(img.get("image_url", "")).lstrip("/").lower()
                decl_w = img.get("width")
                decl_h = img.get("height")
                if url in entries_lower:
                    dims = read_image_dimensions(read_zip_entry_bytes(zf, zip_path, entries_lower[url], password=password))
                    if dims:
                        nat_w, nat_h = dims
                        if decl_w != nat_w or decl_h != nat_h:
                            errors.append(
                                f"imported_previews.images[{idx}] declared {decl_w}x{decl_h} != natural image size {nat_w}x{nat_h} "
                                f"(/{url}). This causes zoomed/cropped previews in Pixozy Admin!"
                            )
                        for li, pl in enumerate(img.get("layers") or []):
                            if isinstance(pl, dict) and pl.get("type") == "print" and isinstance(pl.get("rect"), dict):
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
                                        area_ratio = (rw * rh) / max(1.0, float(nat_w * nat_h))
                                        if has_embedded_full_mockup and area_ratio < 0.85:
                                            warnings.append(
                                                f"imported_previews.images[{idx}].layers[{li}].rect covers only {area_ratio * 100:.0f}% "
                                                f"of /{url}, while artwork already embeds a full-canvas mockup background — "
                                                f"causes an undersized 'picture-in-picture' preview! Use a 1:1 full-frame transparent base (Mode A) "
                                                f"or remove the embedded mockup from artwork (Mode B)."
                                            )
                                        if canvas_w and canvas_h:
                                            art_ar = canvas_w / canvas_h
                                            rect_ar = rw / rh
                                            if abs(art_ar - rect_ar) / max(art_ar, rect_ar) > 0.15:
                                                warnings.append(
                                                    f"imported_previews.images[{idx}].layers[{li}].rect aspect ratio ({rect_ar:.2f}) "
                                                    f"differs significantly from artwork canvas ({art_ar:.2f}) — preview may shrink or letterbox!"
                                                )
                else:
                    if url.startswith("uploads/"):
                        errors.append(f"imported_previews.images[{idx}].image_url not in ZIP: /{url}")
        elif fmt != "pixozy_artwork_template_export":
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

        clipart_children_by_parent, clipart_category_ids, clipart_options_by_cat = collect_clipart_category_tree(data)
        schema_layers_by_id: Dict[str, Dict[str, Any]] = {}
        if isinstance(canonical_schema, dict) and isinstance(canonical_schema.get("layers"), list):
            for sl in canonical_schema["layers"]:
                if isinstance(sl, dict) and sl.get("id") is not None:
                    schema_layers_by_id[str(sl["id"])] = sl
        seen_external_fonts: Set[str] = set()

        for t_idx, tpl in enumerate(templates):
            prev_only, prod_only, lcount = validate_template(
                tpl,
                t_idx,
                len(templates),
                errors,
                warnings,
                clipart_children_by_parent=clipart_children_by_parent,
                clipart_category_ids=clipart_category_ids,
                clipart_options_by_cat=clipart_options_by_cat,
                schema_layers_by_id=schema_layers_by_id if t_idx == 0 else None,
                seen_external_fonts=seen_external_fonts,
                check_remote_fonts=check_remote_fonts,
                canvas_w=canvas_w,
                canvas_h=canvas_h,
                opaque_zip_assets=opaque_zip_assets,
                target_locale=norm_locale,
            )
            all_preview_only.extend(prev_only)
            all_production.extend(prod_only)
            total_layers += lcount

        summary["layer_count"] = total_layers
        summary["preview_only_layers"] = all_preview_only
        summary["production_layers"] = all_production
        summary["buyer_form"] = simulate_buyer_form(data, canonical_schema)

        # Build Export Compatibility & Risk Summary
        detected_components: Set[str] = set()
        for t_idx_c, tpl in enumerate(templates):
            if not isinstance(tpl, dict):
                continue
            for l in tpl.get("layers") or []:
                if not isinstance(l, dict):
                    continue
                lt = str(l.get("type") or "")
                tl = _as_dict(l.get("tools"))
                pr = _as_dict(l.get("property"))
                if lt == "image":
                    opt = _as_dict(pr.get("individuation_image")).get("option")
                    if opt == 1:
                        detected_components.add("clipart")
                    elif opt == 2:
                        detected_components.add("clipartGroup")
                        if _as_dict(pr.get("clipartGroup")).get("categoryFollow"):
                            detected_components.add("categoryFollow")
                    elif opt == 3:
                        detected_components.add("imageUpload")
                        iu = _as_dict(pr.get("imageUpload"))
                        if iu.get("orderedProcessing"):
                            detected_components.add("orderedProcessing")
                        if _as_dict(iu.get("aiProcessing")).get("enabled"):
                            detected_components.add("aiProcessing")
                    elif opt == 6:
                        detected_components.add("imageText")
                    if tl.get("imageContourBorder"):
                        detected_components.add("imageContourBorder")
                    if tl.get("imagePerspective"):
                        detected_components.add("imagePerspective")
                    if pr.get("medztClipartFrame"):
                        detected_components.add("clipartFrame")
                elif lt in ("text", "paragraph"):
                    if tl.get("curveEnable") or tl.get("ellipseArc"):
                        detected_components.add("ellipseArc")
                    if _as_dict(_as_dict(pr.get("base_text")).get("acrylicPreset")).get("enabled"):
                        detected_components.add("acrylicPreset")
                    if tl.get("effects"):
                        detected_components.add("textEffects")
                elif lt == "option":
                    if _as_dict(pr.get("base_option")).get("priceOn") is True:
                        detected_components.add("paidOptions")
                elif lt in ("calendar", "aiPreview", "multiImage", "neon", "scrabble"):
                    detected_components.add(lt)
                sl_c = schema_layers_by_id.get(str(l.get("id", ""))) if t_idx_c == 0 else None
                if _extract_condition_signature(l, sl_c):
                    detected_components.add("conditions")

        all_msgs = errors + warnings
        summary["compatibility"] = {
            "status": "BLOCKED" if errors else ("NEEDS_REVIEW" if warnings else "READY"),
            "production_ready": len(errors) == 0 and len(all_production) > 0,
            "detected_components": sorted(detected_components),
            "risk_counts": {
                "hidden_control_mismatches": sum(1 for m in all_msgs if "hidden control type mismatch" in m),
                "internal_control_leaks": sum(
                    1 for m in all_msgs
                    if "internal/variant-mapping control" in m
                    or "internal helper text" in m
                    or "Duplicate visible unconditional" in m
                ),
                "unwired_visual_options": sum(
                    1 for m in all_msgs
                    if "not referenced by any condition" in m or "breaks color/option switching" in m
                ),
                "text_ghosting_conflicts": sum(1 for m in all_msgs if "Text ghosting conflict" in m),
                "lost_stroke_or_invisible_text": sum(
                    1 for m in all_msgs
                    if "outer stroke/border will NOT render" in m
                    or "previewShow=false" in m
                    or "text will be invisible" in m
                    or "falls outside canvas" in m
                ),
                "size_default_mismatches": sum(1 for m in all_msgs if "size default mismatch" in m),
                "preview_occlusion_or_pip": sum(1 for m in all_msgs if "placed ABOVE editable text" in m or "picture-in-picture" in m),
                "external_fonts": sum(1 for m in all_msgs if "external third-party font URL" in m),
                "missing_locale_glyphs": sum(1 for m in all_msgs if "missing-glyph boxes" in m),
                "untranslated_buyer_labels": sum(1 for m in all_msgs if "appear untranslated English" in m or "appears untranslated English" in m),
            },
        }

    return errors, warnings, summary


def main():
    args = sys.argv[1:]
    if not args:
        print(f"Pixozy Skills v{read_skill_version()} — ZIP Contract Validator")
        print("Usage: python3 validate_pixozy_zip.py [--version] [--check-update] [--check-remote-fonts] [--target-locale <de|fr|...>] <model.zip> [more.zip ...]")
        sys.exit(2)
    if "--version" in args:
        print(f"pixozy-pod-model-builder v{read_skill_version()} ({SKILL_REPO_URL})")
        sys.exit(0)

    check_remote_fonts = False
    check_update = False
    target_locale: Optional[str] = None
    password = DEFAULT_PIXOZY_ZIP_PASSWORD
    zip_args: List[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--check-remote-fonts":
            check_remote_fonts = True
        elif a == "--check-update":
            check_update = True
        elif a == "--target-locale" and i + 1 < len(args):
            target_locale = args[i + 1]
            i += 1
        elif a.startswith("--target-locale="):
            target_locale = a.split("=", 1)[1]
        elif a == "--password" and i + 1 < len(args):
            password = args[i + 1]
            i += 1
        elif a.startswith("--password="):
            password = a.split("=", 1)[1]
        elif not a.startswith("--"):
            zip_args.append(a)
        i += 1
    if check_update:
        info = check_for_skill_update(force=True)
        print(format_update_notice(info, quiet=False))
        if not zip_args:
            sys.exit(0)
    if not zip_args:
        print("Usage: python3 validate_pixozy_zip.py [--version] [--check-update] [--check-remote-fonts] [--target-locale <de|fr|...>] [--password 123456] <model.zip> [more.zip ...]")
        sys.exit(2)

    exit_code = 0
    for arg in zip_args:
        zp = Path(arg)
        errors, warnings, summary = validate_zip(
            zp,
            check_remote_fonts=check_remote_fonts,
            target_locale=target_locale,
            password=password,
        )
        print(f"\n=== Pixozy ZIP Validation (Skills v{read_skill_version()}): {zp.name} ===")
        if summary:
            print(f"  Format:     {summary.get('format')} ({summary.get('manifest')})")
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
            compat = summary.get("compatibility")
            if isinstance(compat, dict):
                print(
                    f"  Compat:     {compat.get('status')} | ProductionReady: {compat.get('production_ready')} | "
                    f"Components: {', '.join(compat.get('detected_components') or ['basic'])}"
                )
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
