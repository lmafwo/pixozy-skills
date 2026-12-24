---
name: pixozy-storefront-launch-qa
metadata:
  version: "2.4.0"
  repository: "https://github.com/lmafwo/pixozy-skills"
description: >-
  End-to-end POD product launch, store CSV generation/validation, Chrome admin
  import, Pixozy Tools design export, Pixozy Campaign (营销活动) print-area
  configuration, and side-by-side competitor visual QA for Shopify, Shoplazza
  (店匠), and Shopline. Use whenever a merchant shares a reference/competitor
  product URL to launch a similar personalized product in their own store,
  generate and validate a universal Shopify-compatible CSV, control Chrome to
  import and polish price/variants/copy/images in store admin, configure Pixozy
  Campaign mockups & print areas, or audit why a live preview differs from the
  reference (missing outer yellow/white border, blank mockup at Position 1,
  wrong detail-image order, custom text not showing, or undersized
  picture-in-picture preview).
---

# Pixozy Storefront Launch & Visual QA (`v2.4.0`)

Launch personalized POD products from a **reference product URL** to a **verified live storefront** across **Shopify, Shoplazza (店匠), and Shopline** — pairing seamlessly with **`pixozy-pod-model-builder`** and the **Pixozy Tools** Chrome extension.

> **Codex / Sandbox Zero-Friction Rules (避免反复弹权限、拒绝无谓卡顿)**:
> 1. **Workspace-Only File I/O**: Save ALL outputs inside the **current working directory** (`./product-import.csv`, `./translations-de.json`, `./model-de.zip`, `./.pixozy-feedback/`). NEVER write to `~/`, `/tmp`, or parent directories outside the workspace unless the user explicitly gives that path.
> 2. **Zero Unsolicited Network Calls**: Run all local scripts (`validate_store_csv.py`, `validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`) **100% offline by default**. NEVER run `--check-update`, `--check-images`, `--check-remote-fonts`, `curl`, `git pull`, or live exchange-rate lookups unless the user explicitly asks! Only visit the exact reference URL and store admin URL provided by the user.
> 3. **Keep Scraped Prices As-Is (价格按抓取原值，不做汇率换算)**: NEVER convert currencies, NEVER look up FX rates, and NEVER pause to ask about exchange rates! Take the exact scraped numeric price from the reference page, strip currency symbols (`$`/`€`/`£`), format with ASCII decimal dot (`29.99`, NEVER `29,99`), set `Published = FALSE` (Draft), and proceed directly without stalling.
> 4. **Zero Unnecessary Confirmation Stops**: Do NOT interrupt mid-task for minor defaults or routine file writes; only pause for real blockers (e.g. store admin login credentials or explicit publish/delete approval).

---

## Hard 2-Track Boundary (严禁混淆：商品 CSV ≠ Pixozy Tools 模型 ZIP!)

Never mix up the two separate assets or use Pixozy Tools to export store product CSVs:

| Track | Artifact | Where It Comes From | Where It Gets Imported |
| :---: | :--- | :--- | :--- |
| **Track 1** | **Store Product CSV** (`./product-import.csv`) | Scraped/extracted **directly from the reference product web page** (Title, Description, Variants, **exact scraped prices**, Gallery Image URLs) — **NEVER from Pixozy Tools!** | **Shopify / Shoplazza (店匠) / Shopline Product Admin** |
| **Track 2** | **Pixozy Design Model ZIP** (`./model-de.zip`, password `123456`) | Exported by **Pixozy Tools Chrome extension** (or authored with `pixozy-pod-model-builder`), localized via `localize_pixozy_zip.py`, and fixed via `diagnose_and_fix_pixozy_zip.py` | **Pixozy Admin → Artworks**, then bound in **Pixozy Campaign** to the Track 1 store product |

---

## Standard 5-Phase Launch & QA Workflow

### Phase 1: Reference URL Deconstruction & Visual Spec Ledger (先对账，再动手)
Before generating any CSV, image, or campaign config, open the reference product URL (via Chrome/browser control) and write a concise **Visual & Merchandising Ledger**:
1. **Visual Effects & Borders**: Does the reference have an **outer contour border** (e.g., yellow/white sticker or acrylic/block rim → `tools.imageContourBorder` or outer border layer), **text stroke/shadow**, **3D embroidery stitches**, **acrylic/LED glow**, or **custom alpha mask**? Record exact colors, thicknesses, and positions so nothing gets dropped!
2. **Merchandising & Gallery Order**: Record exact image roles (`Position 1` = finished personalized hero showcase; `Position 2..N` = craft close-up, lifestyle/gift scenes, color/style showcase, size chart).
3. **Customization Controls & Defaults**: List every buyer input (text inputs + default sample text, color swatches, fonts, styles, clipart parts, paid add-ons) and conditional links.
4. **Backdrop Architecture Decision (Pick ONE — Never Mix!)**:
   - **Mode A (Self-Contained Artwork Preview)**: Artwork contains full-canvas preview-only background mockup (`renderToCanvas: false, previewShow: true`), and preview wrapper uses `100%` full-frame `transparent-800x800.png` (`left: 0, top: 0, width: 800, height: 800`).
   - **Mode B (Campaign Mockup Projection)**: Campaign mockup IS the clean blank product photo (`100%` frame), and the artwork has a **transparent background** (NO baked-in product photo!) projected onto the exact physical print/embroidery zone `rect`.
   - **NEVER mix Mode A + Mode B** — putting a product photo inside BOTH the Campaign mockup and the Artwork at a smaller `rect` creates an ugly **"picture-in-picture" undersized inner box**!

Read:
- Universal CSV, copywriting, image order & multi-platform rules: [`references/01-universal-store-csv-contract.md`](./references/01-universal-store-csv-contract.md)
- Pixozy Tools export, Campaign print-area sizing & 6-point visual QA: [`references/02-pixozy-tools-campaign-and-visual-qa.md`](./references/02-pixozy-tools-campaign-and-visual-qa.md)
- Export compatibility report, Size×Color×Length matrix QA & 4-stage bug triage: [`references/03-export-compatibility-and-bug-triage.md`](./references/03-export-compatibility-and-bug-triage.md)
- Cross-language & minor-language localization (`EN → DE / FR / ES / IT / PT / NL / PL / JA / KO / AR / HE`): [`references/04-multilingual-localization-guide.md`](./references/04-multilingual-localization-guide.md)

---

### Phase 2: Copywriting, Image Optimization & Universal Store CSV (Track 1 — From Reference Page ONLY!)
Generate a **Shopify-compatible Product CSV** (`./product-import.csv` in the current workspace — universally importable into **Shopify, Shoplazza / 店匠, and Shopline**) directly from the **reference product web page data** (do **NOT** invoke Pixozy Tools for product CSV generation!):
1. **Copywriting Optimization & Minor-Language Localization (文案优化与小语种本地化)**:
   - Rewrite Title, emotional hook, selling bullets, material/size/care specs, and personalization guide cleanly for the merchant's own brand **in the merchant's target store language** (e.g., reference site is English while store operates in **German `de`, French `fr`, Spanish `es`, Italian `it`, Dutch `nl`, Portuguese `pt`, Polish `pl`, Japanese `ja`**, etc.).
   - Follow [`references/04-multilingual-localization-guide.md`](./references/04-multilingual-localization-guide.md): translate `Title`, `Body (HTML)`, `Option1..3 Name/Value`, `Image Alt Text`, `Tags`, convert US inches to **metric `cm`** for EU/JP markets, keep CSV headers & `Published` (`FALSE` Draft) in English.
   - **Pricing Rule (No Exchange-Rate Conversion!)**: Copy the **exact numeric `Variant Price` & `Variant Compare At Price` scraped from the reference page** (strip `$`/`€`/`£`, always use ASCII dot decimal `29.99`, NEVER comma `29,99`, NEVER fetch FX rates or stall on currency conversion). Keep `Published = FALSE` so the merchant can adjust margin later in admin if desired.
   - **Zero Competitor Leaks**: Strip ALL competitor brand names, competitor URLs (`gossby.com`, `duckbe.com`, `macorner.co`, etc.), competitor SKUs, and watermarked images from `Title`, `Vendor`, `Body (HTML)`, `Tags`, and `Image Src`.
2. **Image Optimization & Strict Gallery Ordering (图片优化与排序铁律)**:
   - **`Image Position = 1` MUST be a finished personalized hero showcase photo** (e.g., completed name sign / embroidered blanket / embroidered socks).
   - **NEVER put a blank preview base, flat template, or transparent canvas at `Image Position = 1`!** Keep blank preview mockups inside the Pixozy ZIP or Campaign mockup config, NOT as the store's hero card image.
   - Use high-resolution clean URLs (avoid `_small` / `width=200` thumbnails); keep `Image Position` contiguous (`1, 2, 3...`) and map `Variant Image` accurately to each color/style variant.
3. **Run Offline CSV Pre-Flight Validation BEFORE Importing** (100% offline by default — do NOT add `--check-images` unless the user explicitly asks to probe remote URLs!):
   ```bash
   python3 scripts/validate_store_csv.py ./product-import.csv \
     --target-locale de \
     --competitor-domains gossby.com,duckbe.com \
     --competitor-brands Gossby,Duckbe
   ```
   Fix every `[ERROR]` and review every `[WARN]` before opening the store admin!

---

### Phase 3: Chrome Control — Import CSV & Post-Import Admin Inspection
When controlling Chrome to upload into **Shopify / Shoplazza (店匠) / Shopline**:
1. Never invent credentials; if the store admin requires login, pause and let the merchant sign in.
2. Import the validated CSV through the platform's standard Product Import UI.
3. **Immediately open the imported product in Store Admin** and verify all 4 areas (fix inline if the platform altered anything during import):
   - **Media Gallery Order**: Confirm Position 1 is the finished hero showcase (NOT a blank preview base!) and detail/lifestyle/size images are in the exact intended order. Drag-reorder if needed.
   - **Variants & Pricing**: Confirm every variant's `Price`, `Compare-at Price`, `SKU`, and `Variant Image` match cleanly with no duplicate or missing variants.
   - **Title, Vendor & Description**: Confirm formatted HTML renders cleanly with no broken inline images and zero competitor names/links.
   - **Status**: Keep as Draft until Phase 5 Visual QA passes (unless the merchant explicitly authorized immediate publishing).

---

### Phase 4: Pixozy Tools Export & Campaign (`营销活动`) Configuration
1. **Design Model Preparation & Tools ZIP Localization (`123456` Encrypted ZIPs Supported Natively!)**:
   - Export the customization model ZIP via **Pixozy Tools Chrome extension** (default WinZip AES-256 password is **`123456`**) or author/adapt one using `pixozy-pod-model-builder`.
   - **If the merchant's store operates in a non-English / minor language (`de`, `fr`, `es`, `it`, `pt`, `nl`, `pl`, `ja`, `ko`, `ar`, `he`, etc.)**, translate the exported Tools ZIP's buyer-facing contents safely BEFORE importing into Pixozy Admin using `localize_pixozy_zip.py` (automatically decrypts `123456`, extracts ONLY safe buyer labels/options/sample text while protecting IDs/hidden internal layers/AI tokens, applies translations + optional font replacement, and re-compresses with Pixozy-compatible WinZip AES-256 `123456`):
     ```bash
     python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py extract ./tools-export.zip --target-locale de --prefill-builtin --out ./translations-de.json
     # Fill remaining empty translations in translations-de.json, then apply & re-compress:
     python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py apply ./tools-export.zip --translations ./translations-de.json --target-locale de --out ./tools-export-de.zip
     ```
   - Always run `../pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py <model.zip> [--target-locale de] --fix --out <model-fixed.zip>` BEFORE importing into Pixozy Admin and check its **`📋 导出兼容性与风险评估`** (`READY` / `NEEDS_REVIEW` / `BLOCKED`) to catch:
     - **Minor-language font glyph gaps (`ÄÖÜß`, `éèçà`, `ñ`, `łśż`, CJK/RTL)** and untranslated English buyer-form labels/options when `--target-locale` is set (also enable the store's language in **Pixozy Admin → Settings → Storefront Languages** for Pixozy's 14 built-in UI languages!)
     - Extra leaked `Template` options (hidden-control slot mismatch) or exposed internal/variant-mapping fields (`Size (map theo variant)`, `Name Size (...)`) and duplicate visible buyer inputs
     - Broken `dependsOnLayerId` / option values or unwired color/visual options that fail to update the preview when switched
     - Overlapping text layers with identical conditions (text ghosting/doubling) or lost outer strokes (`strokeWidth: 0`)
     - Contradictory multi-variant `Size` default values across option layers (`Small` vs `Large`)
     - Full-canvas color/blanket image accidentally placed **above** editable `Custom Name` text (z-order occlusion!)
     - Editable text with `previewShow: false`, `opacity: 0`, off-canvas coordinates, or fragile third-party external fonts
     - Missing outer yellow/white border (`imageContourBorder` / `stroke`)
     - Picture-in-picture undersized `imported_previews` print rects
2. **Import into Pixozy Admin → Artworks (`定制模型`)** and verify both **Preview (`成品预览`)** and **Production (`生产稿`)** tabs, then save once.
3. **Configure Pixozy Campaign (`营销活动`)**:
   - Bind the store product and map EVERY store variant (`Color` / `Size` / `Style`) cleanly.
   - **Carefully verify Print Area (`打印区域尺寸大小与位置`)**:
     - Check print area `width`, `height`, `left`, `top`, `angle`, and aspect ratio against the physical printable/embroidery zone on the mockup!
     - Confirm **Mode A vs Mode B** single-source backdrop rule (never double-nest a product mockup inside another product photo!).
     - Confirm switching variants (e.g., pink blanket → beige blanket, or sock color) keeps the custom text/embroidery visible, crisp, and accurately placed!

---

### Phase 5: Mandatory Side-by-Side Visual QA vs Reference URL (最终放行门禁)
Open **both** the **original reference product URL** and **your live storefront preview** side-by-side in Chrome and verify all **6 gates** (do NOT mark complete until all 6 pass!):

| # | Gate | What to Verify |
| :-: | :--- | :--- |
| 1 | **Gallery & Hero Order** | Position 1 is a finished personalized hero showcase (NOT a blank preview base); detail images follow logical order. |
| 2 | **Default Customization Visible** | Without touching any input, the default custom name/design is clearly rendered on the preview (never blank!). |
| 3 | **Framing & Print-Area Scale** | Preview fills 100% cleanly; NO undersized floating "picture-in-picture" box; print/embroidery size matches real product proportions. |
| 4 | **Effects & Border Fidelity** | Every item in the Phase 1 Visual Ledger (outer yellow/white border, `imageContourBorder`, text stroke, embroidery stitch texture, acrylic glow) matches the reference. |
| 5 | **Live Interactive Sync** | Editing the custom name, changing thread/font/color/style, and switching store variants updates the preview immediately with 0px drift and no covered text. |
| 6 | **Production Output Purity** | Pixozy Admin `生产稿` tab outputs pure print/embroidery artwork with zero background mockup or preview-only sheen, and matches each size variant's physical dimensions (plus front/back for double-sided items). |

> **Multi-Variant Matrix & No-Login Error Feedback Collection**: For multi-size/multi-color exports (e.g. Gossby Building Block Name Signs, Flexi Name Keychains, Couple Keychain Sets), run the **Size × Color × Text-Length (`A / EMMA / LUCAS / BENJAMIN`) Matrix QA** and **4-Stage Attribution Triage** in [`references/03-export-compatibility-and-bug-triage.md`](./references/03-export-compatibility-and-bug-triage.md). Whenever a raw export, import, CSV, or live preview defect needs to be reported (even if the merchant has **no GitHub account**), ask for confirmation and run `python3 ../pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py --zip <model.zip> [--csv <import.csv>] --category <cat> --source-platform <site> --target-platform <platform> --summary "<desc>" --submit-pixozy` to submit a **privacy-redacted report to Pixozy's official Feishu relay** (returning a receipt ID) + emit a **WeChat/Feishu support copy card** + local `--stats` log.

---

## Companion Tools & References

| File | What's Inside |
| :--- | :--- |
| [`references/01-universal-store-csv-contract.md`](./references/01-universal-store-csv-contract.md) | Universal Shopify-compatible CSV schema for Shopify, Shoplazza (店匠) & Shopline, copy/image optimization rules, gallery ordering, competitor leak checks |
| [`references/02-pixozy-tools-campaign-and-visual-qa.md`](./references/02-pixozy-tools-campaign-and-visual-qa.md) | Pixozy Tools Chrome export workflow, Campaign print-area sizing & Mode A/B anti-PiP rules, visual effects ledger, and 6-point side-by-side QA checklist |
| [`references/03-export-compatibility-and-bug-triage.md`](./references/03-export-compatibility-and-bug-triage.md) | Export Compatibility Risk Gate, 3×3×4 Size×Color×Length Matrix QA, complex nested/character-slot & couple-set checklists, 4-stage attribution triage, and privacy-redacted Bug Report template |
| [`references/04-multilingual-localization-guide.md`](./references/04-multilingual-localization-guide.md) | Cross-language & minor-language launch playbook (`EN → DE/FR/ES/IT/PT/NL/PL/JA/KO/AR/HE`), Pixozy 14-language storefront packs, safe-vs-forbidden JSON translation table, bundled font diacritic checks, and metric/price rules |
| [`scripts/validate_store_csv.py`](./scripts/validate_store_csv.py) | Zero-dependency CSV pre-flight validator (hero image Position 1 guard, blank-base leak detection, gallery sequence, variants/pricing, `--target-locale` translation/metric/comma-decimal checks, competitor leak scan, optional `--check-images`) |
| `../pixozy-pod-model-builder/` | Companion skill for building, diagnosing, and auto-fixing Pixozy customization model ZIPs |
