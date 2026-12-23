#!/usr/bin/env python3
"""Universal Shopify-Compatible Product CSV Validator (Shopify / Shoplazza 店匠 / Shopline).

Zero external dependencies (Python 3 stdlib only).

Catches the most common AI launch defects BEFORE importing into store admin:
  - Blank / transparent / mockup-base image placed at Image Position = 1
  - Missing, duplicated, or gapped Image Position ordering (detail image sequence bugs)
  - Low-resolution thumbnail image URLs or non-HTTPS / local paths
  - Invalid Variant Price or Variant Compare At Price < Variant Price
  - Duplicate variant option combinations or >100 variants (classic CSV limit)
  - Leaked competitor domains/brand names in Title, Vendor, Body (HTML), Tags, or URLs
  - Optional HTTP HEAD reachability verification (--check-images)

Usage:
    python3 validate_store_csv.py product.csv
    python3 validate_store_csv.py product.csv --competitor-domains gossby.com,duckbe.com --competitor-brands Gossby,Duckbe
    python3 validate_store_csv.py product.csv --check-images
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SKILL_REPO_URL = "https://github.com/lmafwo/pixozy-skills"
REMOTE_VERSION_URL = (
    "https://raw.githubusercontent.com/lmafwo/pixozy-skills/main/"
    "skills/pixozy-storefront-launch-qa/VERSION"
)

REQUIRED_HEADERS = {"Handle", "Title", "Variant Price"}
RECOMMENDED_HEADERS = {"Body (HTML)", "Vendor", "Option1 Name", "Option1 Value", "Image Src", "Image Position"}

BLANK_HERO_RE = re.compile(
    r"(?:^|[/_\-\s])(blank|template|transparent|mockup[-_]?bg|mockup[-_]?only|preview[-_]?base|preview[-_]?only|base[-_]?only|canvas[-_]?base|no[-_]?text|unpersonalized|empty[-_]?(?:plaque|blanket|sock|mug|sign))(?:$|[/_\-\s\.?])"
    r"|(?:BlankMockup|PreviewBase|MockupBg|MockupOnly|TemplateBase|TransparentBase|EmptyBase)"
    r"|(?:空白底图|预览底图|无字底图|模板底图|空白模板)",
    re.IGNORECASE,
)
LOW_RES_URL_RE = re.compile(
    r"(?:_(?:pico|icon|thumb|small|compact)\.(?:jpg|jpeg|png|webp)|[?&](?:width|w)=([1-3]\d\d|[1-9]\d)\b)",
    re.IGNORECASE,
)
SCRIPT_TAG_RE = re.compile(r"<\s*script\b", re.IGNORECASE)
INSECURE_HTML_IMG_RE = re.compile(r"""<\s*img\b[^>]*\bsrc\s*=\s*["']\s*(http://|file://|/uploads/)""", re.IGNORECASE)
HANDLE_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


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
        req = urllib.request.Request(REMOTE_VERSION_URL, headers={"User-Agent": f"PixozyStoreCsvValidator/{local_ver}"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            remote_ver = resp.read().decode("utf-8").strip()
            result["remote_version"] = remote_ver
            if remote_ver and _parse_semver(remote_ver) > _parse_semver(local_ver):
                result["update_available"] = True
    except Exception as e:
        result["error"] = str(e)
    return result


def read_skill_version() -> str:
    ver_file = Path(__file__).resolve().parents[1] / "VERSION"
    if ver_file.is_file():
        return ver_file.read_text(encoding="utf-8").strip() or "2.0.0"
    return "2.0.0"


def _parse_float(raw: str) -> Optional[float]:
    s = raw.strip()
    if not s:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _check_http_url(url: str) -> Optional[str]:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "PixozyStoreCsvValidator/2.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            code = getattr(resp, "status", 200)
            return f"HTTP {code}" if code >= 400 else None
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:
        return str(e)


def validate_store_csv(
    csv_path: Path,
    competitor_domains: Optional[List[str]] = None,
    competitor_brands: Optional[List[str]] = None,
    check_images: bool = False,
) -> Tuple[List[str], List[str], Dict[str, Any]]:
    errors: List[str] = []
    warnings: List[str] = []
    summary: Dict[str, Any] = {"skill_version": read_skill_version(), "products": []}

    if not csv_path.is_file():
        return [f"File not found: {csv_path}"], warnings, summary

    try:
        text = csv_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        return [f"CSV must be valid UTF-8: {e}"], warnings, summary

    reader = csv.DictReader(text.splitlines())
    headers = set(reader.fieldnames or [])
    if not headers:
        return ["CSV file is empty or missing header row"], warnings, summary

    missing_req = sorted(REQUIRED_HEADERS - headers)
    if missing_req:
        errors.append(f"Missing required Shopify-compatible CSV columns: {missing_req}")
    missing_rec = sorted(RECOMMENDED_HEADERS - headers)
    if missing_rec:
        warnings.append(f"Missing recommended CSV columns (may limit Shoplazza/Shopline/Shopify import): {missing_rec}")

    rows = list(reader)
    summary["row_count"] = len(rows)
    if not rows:
        errors.append("CSV contains header only (0 product rows)")
        return errors, warnings, summary

    # Group rows by Handle & detect unquoted-comma overflow + case-only Handle collisions
    products_by_handle: Dict[str, List[Tuple[int, Dict[str, str]]]] = {}
    handles_lower: Dict[str, str] = {}
    seen_skus: Dict[str, Tuple[str, int]] = {}
    for row_num, row in enumerate(rows, start=2):
        if None in row and row[None]:
            errors.append(
                f"Row {row_num}: extra overflow column(s) {row[None]!r} — likely an unquoted comma inside Title, Body (HTML), or Tags!"
            )
        handle = (row.get("Handle") or "").strip()
        if not handle:
            errors.append(f"Row {row_num}: missing Handle")
            continue
        h_low = handle.lower()
        if h_low in handles_lower and handles_lower[h_low] != handle:
            errors.append(
                f"Row {row_num}: case-only Handle collision '{handle}' conflicts with '{handles_lower[h_low]}' (will split product on import!)"
            )
        else:
            handles_lower[h_low] = handle
        products_by_handle.setdefault(handle, []).append((row_num, row))

    comp_domains = [d.strip().lower() for d in (competitor_domains or []) if d.strip()]
    comp_brands = [b.strip() for b in (competitor_brands or []) if b.strip()]
    checked_urls: Dict[str, Optional[str]] = {}

    for handle, prows in products_by_handle.items():
        if not HANDLE_RE.match(handle):
            warnings.append(f"Product '{handle}': Handle should be lowercase letters, digits, and hyphens only")

        first_row_num, first = prows[0]
        title = (first.get("Title") or "").strip()
        body_html = (first.get("Body (HTML)") or "").strip()
        vendor = (first.get("Vendor") or "").strip()
        tags = (first.get("Tags") or "").strip()
        published = (first.get("Published") or "").strip().lower()

        if not title:
            errors.append(f"Product '{handle}' (Row {first_row_num}): missing Title on first row")
        elif len(title) > 150:
            warnings.append(f"Product '{handle}': Title length ({len(title)}) exceeds 150 chars (may truncate on mobile/collection cards)")
        if not vendor:
            warnings.append(f"Product '{handle}': missing Vendor (set merchant's own brand name)")
        if not body_html:
            warnings.append(f"Product '{handle}': missing Body (HTML) product description")
        else:
            if SCRIPT_TAG_RE.search(body_html):
                errors.append(f"Product '{handle}': Body (HTML) contains forbidden <script> tag")
            if INSECURE_HTML_IMG_RE.search(body_html):
                warnings.append(f"Product '{handle}': Body (HTML) contains insecure http:// or local image src")
        if published not in ("", "true", "false"):
            errors.append(f"Product '{handle}': Published must be TRUE or FALSE (got {first.get('Published')!r})")
        elif published == "true":
            warnings.append(
                f"Product '{handle}': Published=TRUE in CSV — consider importing as FALSE (Draft) first, "
                "configuring Pixozy Campaign & verifying side-by-side preview, then publishing"
            )

        # Competitor leak check in copy fields
        for field_name, val in (("Title", title), ("Vendor", vendor), ("Body (HTML)", body_html), ("Tags", tags), ("Handle", handle)):
            low = val.lower()
            for dom in comp_domains:
                if dom in low:
                    errors.append(f"Product '{handle}': competitor domain '{dom}' leaked in {field_name}!")
            for br in comp_brands:
                if re.search(rf"\b{re.escape(br)}\b", val, re.IGNORECASE):
                    errors.append(f"Product '{handle}': competitor brand '{br}' leaked in {field_name}!")

        # Variant & Gallery inspection
        gallery_by_pos: Dict[int, List[Tuple[int, str, str]]] = {}
        gallery_urls: Set[str] = set()
        seen_gallery_urls: Set[str] = set()
        variant_images: List[Tuple[int, str]] = []
        variant_combos: Set[Tuple[str, str, str]] = set()
        option_names: Dict[int, str] = {}
        variant_count = 0

        for rnum, row in prows:
            # Gallery image columns
            img_src = (row.get("Image Src") or "").strip()
            img_pos_raw = (row.get("Image Position") or "").strip()
            img_alt = (row.get("Image Alt Text") or "").strip()
            if img_pos_raw and not img_src:
                errors.append(f"Product '{handle}' Row {rnum}: Image Position ({img_pos_raw!r}) provided without Image Src")
            if img_alt:
                for dom in comp_domains:
                    if dom in img_alt.lower():
                        errors.append(f"Product '{handle}' Row {rnum}: competitor domain '{dom}' leaked in Image Alt Text!")
                for br in comp_brands:
                    if re.search(rf"\b{re.escape(br)}\b", img_alt, re.IGNORECASE):
                        errors.append(f"Product '{handle}' Row {rnum}: competitor brand '{br}' leaked in Image Alt Text!")
            if img_src:
                if not img_src.lower().startswith("https://"):
                    errors.append(f"Product '{handle}' Row {rnum}: Image Src must be an https:// URL (got {img_src!r})")
                else:
                    gallery_urls.add(img_src)
                    if img_src in seen_gallery_urls:
                        warnings.append(f"Product '{handle}' Row {rnum}: duplicate Image Src URL in gallery: {img_src}")
                    seen_gallery_urls.add(img_src)
                    if LOW_RES_URL_RE.search(img_src):
                        warnings.append(f"Product '{handle}' Row {rnum}: Image Src looks like a low-res thumbnail URL: {img_src}")
                    for dom in comp_domains:
                        if dom in img_src.lower():
                            warnings.append(f"Product '{handle}' Row {rnum}: Image Src points directly to competitor domain '{dom}' (risk of hotlink block/watermark)")
                    if check_images and img_src not in checked_urls:
                        checked_urls[img_src] = _check_http_url(img_src)
                        if checked_urls[img_src]:
                            errors.append(f"Product '{handle}' Row {rnum}: Image Src unreachable ({checked_urls[img_src]}): {img_src}")

                if not img_pos_raw:
                    errors.append(f"Product '{handle}' Row {rnum}: Image Src provided without Image Position")
                else:
                    try:
                        pos = int(img_pos_raw)
                        if pos < 1:
                            raise ValueError()
                        gallery_by_pos.setdefault(pos, []).append((rnum, img_src, img_alt))
                    except ValueError:
                        errors.append(f"Product '{handle}' Row {rnum}: Image Position must be a positive integer (got {img_pos_raw!r})")

            # Variant columns (rows with Option1 Value or Variant Price or Variant SKU)
            opt_vals = tuple((row.get(f"Option{i} Value") or "").strip() for i in (1, 2, 3))
            price_raw = (row.get("Variant Price") or "").strip()
            cmp_raw = (row.get("Variant Compare At Price") or "").strip()
            var_img = (row.get("Variant Image") or "").strip()
            sku = (row.get("Variant SKU") or "").strip()

            is_variant_row = bool(any(opt_vals) or price_raw or sku or var_img)
            if is_variant_row:
                variant_count += 1
                for i in (1, 2, 3):
                    oname = (row.get(f"Option{i} Name") or "").strip()
                    if oname:
                        if i in option_names and option_names[i] != oname:
                            errors.append(
                                f"Product '{handle}' Row {rnum}: Option{i} Name changed from {option_names[i]!r} to {oname!r}"
                            )
                        option_names[i] = oname
                    if opt_vals[i - 1] and i not in option_names:
                        errors.append(
                            f"Product '{handle}' Row {rnum}: Option{i} Value ({opt_vals[i - 1]!r}) provided without Option{i} Name"
                        )

                if sku:
                    if sku in seen_skus:
                        prev_h, prev_r = seen_skus[sku]
                        errors.append(
                            f"Product '{handle}' Row {rnum}: duplicate Variant SKU '{sku}' (already used by '{prev_h}' Row {prev_r})"
                        )
                    else:
                        seen_skus[sku] = (handle, rnum)

                if any(opt_vals):
                    if opt_vals in variant_combos:
                        errors.append(f"Product '{handle}' Row {rnum}: duplicate variant option combination {opt_vals}")
                    variant_combos.add(opt_vals)

                price = _parse_float(price_raw)
                if price is None or price <= 0:
                    errors.append(
                        f"Product '{handle}' Row {rnum}: Variant Price must be a positive number without currency symbol (got {price_raw!r})"
                    )
                if cmp_raw:
                    cmp_price = _parse_float(cmp_raw)
                    if cmp_price is None or cmp_price < 0:
                        errors.append(f"Product '{handle}' Row {rnum}: invalid Variant Compare At Price {cmp_raw!r}")
                    elif price is not None and cmp_price < price:
                        errors.append(
                            f"Product '{handle}' Row {rnum}: Variant Compare At Price ({cmp_price}) < Variant Price ({price})"
                        )

                if var_img:
                    if not var_img.lower().startswith("https://"):
                        errors.append(f"Product '{handle}' Row {rnum}: Variant Image must be an https:// URL (got {var_img!r})")
                    else:
                        variant_images.append((rnum, var_img))
                        for dom in comp_domains:
                            if dom in var_img.lower():
                                warnings.append(f"Product '{handle}' Row {rnum}: Variant Image points directly to competitor domain '{dom}'")
                        if check_images and var_img not in checked_urls:
                            checked_urls[var_img] = _check_http_url(var_img)
                            if checked_urls[var_img]:
                                errors.append(f"Product '{handle}' Row {rnum}: Variant Image unreachable ({checked_urls[var_img]}): {var_img}")

        if variant_count == 0:
            errors.append(f"Product '{handle}': no valid variant rows found")
        elif variant_count > 100:
            warnings.append(
                f"Product '{handle}': {variant_count} variants exceeds classic 100-variant CSV limit (may fail on Shopify/Shoplazza/Shopline)"
            )

        # Gallery ordering & Hero Position 1 checks
        if not gallery_by_pos:
            errors.append(f"Product '{handle}': no gallery images (Image Src) found")
        else:
            for pos, entries in sorted(gallery_by_pos.items()):
                if len(entries) > 1:
                    rnums = [e[0] for e in entries]
                    errors.append(f"Product '{handle}': duplicate Image Position {pos} on rows {rnums}")
            sorted_positions = sorted(gallery_by_pos.keys())
            if 1 not in gallery_by_pos:
                errors.append(f"Product '{handle}': missing hero image at Image Position 1 (found positions {sorted_positions})")
            else:
                rnum1, url1, alt1 = gallery_by_pos[1][0]
                if BLANK_HERO_RE.search(url1) or BLANK_HERO_RE.search(alt1):
                    errors.append(
                        f"Product '{handle}' Row {rnum1}: Image Position 1 appears to be a blank/template/preview-base mockup "
                        f"({url1!r}, alt={alt1!r}) — Position 1 MUST be a finished personalized hero showcase!"
                    )
            expected_positions = list(range(1, len(sorted_positions) + 1))
            if sorted_positions != expected_positions:
                warnings.append(
                    f"Product '{handle}': Image Position sequence {sorted_positions} is not contiguous 1..{len(sorted_positions)} "
                    "(verify gallery order in Store Admin after import)"
                )

        # Check Variant Images are included in gallery
        for rnum, vurl in variant_images:
            if gallery_urls and vurl not in gallery_urls:
                warnings.append(
                    f"Product '{handle}' Row {rnum}: Variant Image is not in Image Src gallery (some SaaS importers may reorder or drop unlinked variant images): {vurl}"
                )

        summary["products"].append(
            {
                "handle": handle,
                "title": title,
                "vendor": vendor,
                "variant_count": variant_count,
                "gallery_count": len(gallery_by_pos),
                "hero_image": gallery_by_pos[1][0][1] if 1 in gallery_by_pos else None,
            }
        )

    return errors, warnings, summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate universal Shopify-compatible Product CSVs for Shopify, Shoplazza (店匠), and Shopline."
    )
    parser.add_argument("csv_paths", nargs="*", help="One or more CSV files to validate")
    parser.add_argument("--competitor-domains", default="", help="Comma-separated competitor domains to block (e.g. gossby.com,duckbe.com)")
    parser.add_argument("--competitor-brands", default="", help="Comma-separated competitor brand names to block (e.g. Gossby,Duckbe)")
    parser.add_argument("--check-images", action="store_true", help="Send HTTP HEAD requests to verify image URLs return 200")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    parser.add_argument("--version", action="store_true", help="Show current Pixozy Skills version")
    parser.add_argument("--check-update", action="store_true", help="Check GitHub for newer Pixozy Skills releases")

    args = parser.parse_args(argv)
    if args.version:
        print(f"pixozy-storefront-launch-qa v{read_skill_version()} ({SKILL_REPO_URL})")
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
                f"更新命令: npx skills add lmafwo/pixozy-skills ({SKILL_REPO_URL})"
            )
        else:
            print(f"✅ 当前已是最新版 Pixozy Skills: v{info['local_version']} ({SKILL_REPO_URL})")
        if not args.csv_paths:
            return 0
    if not args.csv_paths:
        parser.print_help()
        return 2

    comp_domains = [x.strip() for x in args.competitor_domains.split(",") if x.strip()]
    comp_brands = [x.strip() for x in args.competitor_brands.split(",") if x.strip()]

    exit_code = 0
    results = []
    for p_str in args.csv_paths:
        cp = Path(p_str)
        errors, warnings, summary = validate_store_csv(
            cp,
            competitor_domains=comp_domains,
            competitor_brands=comp_brands,
            check_images=args.check_images,
        )
        if errors:
            exit_code = 1
        if args.json:
            results.append({"file": str(cp), "errors": errors, "warnings": warnings, "summary": summary})
        else:
            print(f"\n=== Pixozy Universal Store CSV Validation (Skills v{read_skill_version()}): {cp.name} ===")
            print(f"  Rows: {summary.get('row_count', 0)} | Products: {len(summary.get('products', []))}")
            for prod in summary.get("products", []):
                print(
                    f"  - [{prod['handle']}] {prod['title']!r} | Variants: {prod['variant_count']} | "
                    f"Gallery: {prod['gallery_count']} | Hero(Pos 1): {prod['hero_image'] or '<MISSING>'}"
                )
            for w in warnings:
                print(f"  [WARN]  {w}")
            for e in errors:
                print(f"  [ERROR] {e}")
            if errors:
                print(f"  RESULT: FAIL ({len(errors)} error(s))")
            else:
                print(f"  RESULT: PASS (0 errors, {len(warnings)} warning(s))")
            print(f"  💡 Skills v{read_skill_version()} | Updates: {SKILL_REPO_URL}")

    if args.json:
        print(json.dumps(results if len(results) > 1 else results[0], ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
