---
name: pixozy-pod-model-builder
metadata:
  version: "2.7.4"
  repository: "https://github.com/lmafwo/pixozy-skills"
description: >-
  Official Pixozy AI Model Builder, Diagnostics & Auto-Fix Assistant. Design,
  generate, diagnose, repair, and package import-ready Pixozy POD customization
  model ZIPs (`uploads/custom/export/info.txt` OR Admin-exported `artwork.json`)
  without needing access to Pixozy's source code. Use when creating, auditing, or
  fixing personalized POD products for Shopify, Shopline, or Shoplazza in Pixozy
  — including diagnosing extra/leaked buyer form fields (e.g. hidden control type
  mismatches like `Template`), simulating buyer storefront forms, checking font &
  production consistency, modular part-replacement cliparts (swappable eyes, hats,
  hair, outfits, linked `clipartGroup` & `categoryFollow`), AI image generation
  (photo + clipart style reference, text-to-image, dynamic `promptInputs` &
  `orderedProcessing`), acrylic/glass light effects, 3D embroidery, custom
  jewelry chains, paid add-on fees & quantities, curved text, calendars, and maps.
---

# Pixozy POD Model Builder & Diagnostics Assistant (`v2.7.4`)

Create, diagnose, repair, validate, and package **Pixozy-compatible customization model ZIPs** that merchants can drag directly into Pixozy Admin (`Artworks → Import`, password left blank) and publish on **Shopify, Shopline, and Shoplazza**.

> **Companion Launch Skill**: When the merchant also needs to take a **reference product URL → generate & validate a Shopify/Shoplazza/Shopline CSV → control Chrome (single-window `2+2` tab reuse & auto-close after QA passes) to import & polish price/variants/copy/images → configure Pixozy Campaign (`营销活动`) print areas → run visual QA against the reference URL**, pair this skill with **`pixozy-storefront-launch-qa`** (`../pixozy-storefront-launch-qa/SKILL.md`).

> **Codex / Sandbox Zero-Friction Rules, Version Check & Error Feedback**:
> - **Session-Entry Version Check (24h Cached, Non-Blocking)**: At the start of a new task (at most **once per task**), run `python3 scripts/check_skill_update.py --quiet`. It caches the result for **24 hours** in workspace-local `./.pixozy-update-check.json` (0 network calls & 0ms when cached; 30-min negative cache if offline/sandbox-blocked; always exits `0`; set `PIXOZY_SKILLS_NO_UPDATE_CHECK=1` to disable). If a newer release exists, show a 1-line update notice (current vs latest + `npx skills add lmafwo/pixozy-skills`) in your reply and **continue the task immediately — NEVER auto-overwrite skills or block work**.
> - **Workspace-Only & Offline-First**: Save all generated files (`./translations-de.json`, `./model-de.zip`, `./model-fixed.zip`, `./.pixozy-feedback/`) inside the **current working directory** — NEVER write to `~/` or outside the workspace unless the user explicitly gives that path. Keep all validation/localization/fix runs **100% offline** by default (do NOT run `--check-remote-fonts` or `git pull` unless the user explicitly asks!).
> - **Error Feedback (Only When Issues Occur & User Confirms)**: Run `python3 scripts/collect_pixozy_feedback.py --zip <file.zip> --category <cat> --summary "<short summary>" --submit-pixozy` to send a **privacy-redacted report straight to Pixozy's no-login Feishu relay** (returns a receipt ID, zero GitHub account needed) AND emit a **WeChat/Feishu support copy card** + local `./.pixozy-feedback/feedback-log.jsonl` (`--stats` aggregates recurring bugs; zero silent telemetry).

## Two Core Workflows

1. **Workflow A — Build a New POD Model ZIP from Scratch / Reference** (Steps 1–5 below).
2. **Workflow B — Diagnose, Translate (`123456` Encrypted Tools ZIPs) & Auto-Fix an Existing Pixozy ZIP** (Pixozy Tools WinZip AES-256 `123456` exports, Admin-exported `artwork.json`, OR AI-generated `info.txt`):
   - **Automatic `123456` WinZip AES Decryption & Re-Compression**: All scripts (`validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`) natively decrypt Pixozy Tools's `123456` WinZip AES-256 ZIPs with zero external dependencies (`--password 123456` by default) and re-compress cleanly for Pixozy Admin import (`--encrypt-password auto` preserves `123456` WinZip AES-256 when input was encrypted; NEVER use legacy ZipCrypto `zip -P 123456`, which Pixozy Admin rejects!).
   - **Translate an Exported Tools ZIP into Any Minor Language (`de / fr / es / it / pt / nl / pl / ja / ko / ar / he ...`)**:
     ```bash
     # 1. Extract ONLY safe buyer-facing strings (labels, visible options, sample text) from 123456 ZIP
     python3 scripts/localize_pixozy_zip.py extract ./tools-export.zip \
       --target-locale de --prefill-builtin --out ./translations-de.json
     # 2. Fill remaining empty 'translation' entries in translations-de.json
     # 3. Apply translations (+ optional --replace-font), re-compress with 123456 WinZip AES-256 & validate
     python3 scripts/localize_pixozy_zip.py apply ./tools-export.zip \
       --translations ./translations-de.json --target-locale de --out ./tools-export-de.zip
     ```
   - Run `python3 scripts/diagnose_and_fix_pixozy_zip.py <input.zip> [--target-locale de]` to inspect templates/layers, print the **Export Compatibility & Risk Assessment (`READY` / `NEEDS_REVIEW` / `BLOCKED`)**, catch hidden-control mismatches (`Template` leak), exposed internal/variant-mapping fields (`Size (map theo variant)`, `Name Size (...)`), duplicate buyer inputs, broken `dependsOnLayerId` / unwired color options, simultaneous overlapping text layers (text ghosting) & lost strokes (`strokeWidth: 0`), contradictory multi-variant `Size` defaults, external font risks, **bundled TTF/OTF/WOFF missing glyphs for minor-language stores (`ÄÖÜß`, `éèçà`, `ñ`, `łśż`, CJK/RTL)** & untranslated English buyer labels, preview-vs-production consistency, and simulate the exact **Buyer Storefront View**.
   - Run `python3 scripts/diagnose_and_fix_pixozy_zip.py <input.zip> --fix --out <fixed.zip>` to non-destructively generate a repaired, import-ready ZIP while preserving original files, default values, conditions, and production settings.
   - Details in [`references/07-diagnostics-autofix-and-export.md`](./references/07-diagnostics-autofix-and-export.md).

## Core Philosophy

Every Pixozy model ZIP is a **self-contained product package**:
1. **Visual Assets** under `uploads/pixozy/<product>/...` (clean mockups, transparent cutouts, masks, overlays, cover thumbnail).
2. **Bundled Fonts** under `uploads/pixozy/fonts/*.ttf|otf` (never rely solely on unbundled system fonts).
3. **Model Manifest** at `uploads/custom/export/info.txt` (UTF-8 JSON defining canvas, options, fees, layers, conditions, AI steps, materials, and `imported_previews`).
4. **Preview vs Production Separation**: Storefront realism (car interior, wooden base, LED glow, glass reflections) MUST stay preview-only (`renderToCanvas: false, previewShow: true`), while factory print artwork stays pure (`renderToCanvas: true`, transparent background, mirror-ready).

---

## Standard End-to-End Workflow

Follow these 5 steps whenever a user asks to design or adapt a POD product for Pixozy:

### Step 1: Plan the Product & Select Pixozy Capabilities
Map the product brief to Pixozy's native capabilities before generating assets:
- **Modular Part-Replacement Cliparts (局部替换剪贴画)**: Mix-and-match swappable eyes, hats, hair, glasses, poses, and pet outfits using single clipart (`option: 1`), multi-level clipart groups (`option: 2`, `clipartGroup`), automatic linked switching (`categoryFollow` + `grouped_reposition`), optional part toggles (`layerToggle`), and zoomed `thumb_image` swatches paired with pixel-aligned full-frame `origin_image` PNGs.
- **Cross-Language / Minor-Language Model Localization (`EN → DE / FR / ES / IT / PT / NL / PL / JA / KO / AR / HE`)**: Translate ONLY buyer-facing labels (`title`, `individuation_*.title`, `base_option.text`, `pixozy.schema.layers[].label`), visible option display names, and default sample canvas text (`tools.text`, `defaultValue`); **NEVER** translate layer/option IDs, engine enums (`option`/`image`/`show`/`warmLed`), ZIP asset paths, or Pixozy's AI upload token `{当前上传图片}` (keep AI image prompts in clear English). Always run `validate_pixozy_zip.py --target-locale <code|de|fr|...>` to verify bundled font glyph coverage (`ÄÖÜäöüß`, accents, CJK/RTL) and ensure +25% text-length room for European languages (full guide: `../pixozy-storefront-launch-qa/references/04-multilingual-localization-guide.md`).
- **Photo, 3D Perspective & AI Customization**: Buyer upload (`option: 3`), **non-AI real-time multi-photo 3D perspective frames** (`1` background + `N` independent `imageUpload` layers with `tools.imagePerspective` + matching `cropAspectRatio` + optional transparent foreground overlay for spokes/bezels — works live in BOTH Pixozy Admin & storefront!), fixed transparency masks (`customShape` / `imageMask`), transparent contour stickers (`tools.imageContourBorder`), deterministic AI pipelines (`orderedProcessing`), photo/text/option/clipart-driven AI (`aiProcessing` with `{当前上传图片}`, `promptInputs`, `referenceLayerId`, or pure `mode: "text-to-image"`), and multi-reference AI preview (`ai_preview`).
- **Material / Lighting Effects**: Acrylic LED/edge-glow (`base_text.acrylicPreset`), 3D embroidery (`tools.effects` + `tools.embroideryThreads`), metallic/laser engraving, ring inner-surface engraving (`tools.ringSurface`), night-light glow, optical glass reflection overlay.
- **Monetization & Upsells (附加费 / 阶梯多图加价)**: Paid option add-ons (`base_option.priceOn: true` + `price.value`), **tiered photo-count upsells** (e.g. `6 Photos` base/`+$X` vs `12 Photos +$4.99` by pairing a paid `option` layer with conditional `imageUpload` layers using `condition` + `clearOnHide: true` + `previewShow: false, renderToCanvas: true`), multi-select (`multiple: true`), per-option independent quantities (`quantity`), conditional layer visibility (`condition`).
- **Dynamic & Native Vector Engines**: Curved text (`ellipseArc` + `curveEnable: true`), 10-point text warp, `calendar` (heart/circle/rect highlight + per-part colors), `jewelry-chain`, `map`, `moon-phase`, `star-map`, `qrcode`, and 13+ native vector generators.

Read only the specific reference file(s) needed for the requested product:
- Always read: [`references/01-zip-contract-and-pitfalls.md`](./references/01-zip-contract-and-pitfalls.md)
- Modular cliparts (eyes/hats/hair), linked `clipartGroup`, AI combos & asset alignment: [`references/06-clipart-parts-and-ai-assets.md`](./references/06-clipart-parts-and-ai-assets.md)
- Text, acrylic, embroidery, laser, ring: [`references/02-text-acrylic-materials.md`](./references/02-text-acrylic-materials.md)
- Images, masks, contour borders, AI generation: [`references/03-images-ai-masks-borders.md`](./references/03-images-ai-masks-borders.md)
- Options, additional fees, quantities, conditions: [`references/04-options-fees-conditions.md`](./references/04-options-fees-conditions.md)
- Calendar, jewelry chain, map, moon/star, vectors: [`references/05-dynamic-vectors-calendar.md`](./references/05-dynamic-vectors-calendar.md)

### Step 2: Prepare Clean, Copyright-Safe Assets
- Generate or prepare **blank product mockups** (no hardcoded text on the plaque/mug/garment so text remains editable in Pixozy).
- Cut subject illustrations and replaceable local parts (eyes, hats, glasses, hairstyles) to **clean transparent PNGs** (no white fringe).
- For modular part-replacement products, use `scripts/prepare_clipart_part.py` to align parts onto a shared transparent master canvas (0px drift), auto-crop `256×256` zoomed swatch thumbnails (`thumb_image`), and render multi-part composite checks before packing.
- Measure exact printable bounding boxes (in canvas pixels, e.g. `1600×1600`) so every layer aligns cleanly inside the physical plaque/frame.
- Always include an `800×800` transparent PNG (`transparent-800x800.png`) for `plan_config.imported_previews` and an `800×800` cover image for `preview_image`.

### Step 3: Author `uploads/custom/export/info.txt`
Observe the **7 non-negotiable Pixozy rules** (full details in `references/01-zip-contract-and-pitfalls.md`):
1. **Standard unencrypted ZIP** containing `uploads/custom/export/info.txt` and all referenced `/uploads/...` files.
2. **Layer Z-Order**: Assign `index_layer` ascending (`1` = bottommost background mockup, `N` = topmost overlay), and store `templates[0].layers` in reverse (`top-to-bottom` array order).
3. **Admin Canvas Image Parity (`layer.url` + `tools.src` + `scaleX/scaleY: 1`)**: EVERY static (`option: 0`) and buyer-upload (`option: 3`) image layer MUST set **BOTH** top-level `"url": "/uploads/..."` AND `"tools": { "src": "/uploads/...", "scaleX": 1, "scaleY": 1, ... }`. Omitting top-level `layer.url` renders **100% blank in Pixozy Admin canvas & preview** even if Native V2 storefront falls back to `tools.src`! For real-time multi-photo frames (e.g. 6-photo Ferris Wheel), use **independent `imageUpload` (`option: 3`) layers with `tools.imagePerspective`** (NOT `multiImage.fixedTargetLayerIds`, which does not live-preview inside Pixozy Admin).
4. **`imported_previews` 1:1 Scale Rule**: `imported_previews.images[0].width/height` AND every print layer `rect.width/height` MUST equal the **exact natural pixel dimensions** of `image_url` (recommended: `transparent-800x800.png` with `width: 800, height: 800, rect: { left: 0, top: 0, width: 800, height: 800, angle: 0 }`). Mismatching `800` vs `1600` causes a 2× zoomed/cropped preview in Pixozy Admin!
5. **Curved Text (`ellipseArc`)**: MUST set `"curveEnable": true`. Angle `0°` is **12 o'clock (top center)**, `180°` is **6 o'clock (bottom center)**; the arc draws at `y = top - radiusY` (top arch) or `y = top + radiusY` (bottom smile arch).
6. **Preview vs Production Flags**: Set `renderToCanvas: false, renderToMirrorCanvas: false, previewShow: true` on all mockup backgrounds, glass sheens, and ambient preview overlays. Keep `renderToCanvas: true` on printable art, masked uploads, texts, and calendars.
7. **Every Relative Path Must Exist**: Every `/uploads/...` string in `info.txt` (including `preview_image`, `font[].url`, `layer.url`, `tools.src`, `tools.fontUrl`, `customShape.uploadShapeUrl`, `apidata[].origin_image/thumb_image`, `imported_previews`) must exist at the exact matching path inside the ZIP.

### Step 4: Pack & Run Automated Contract Validation
Use the bundled helper scripts (require Python 3; Pillow optional for pixel-dimension verification):

```bash
# Pack staged directory (must contain uploads/custom/export/info.txt), auto-create 800x800 transparent base if needed, and validate
python3 scripts/pack_pixozy_zip.py ./staged_dir ./out/my-product.zip \
  --ensure-transparent-base uploads/pixozy/my-product/transparent-800x800.png

# Or validate any existing Pixozy ZIP
python3 scripts/validate_pixozy_zip.py ./out/my-product.zip
```

Fix every `[ERROR]` and review every `[WARN]` before delivering the ZIP.

### Step 5: Visual Verification (Strongly Recommended)
Before handing a ZIP to the merchant:
1. Verify both **Buyer Preview** (with sample photo + edited text + toggled options) and **Factory Production Output** (confirm mockup backgrounds and preview-only sheens are excluded).
2. Remind the merchant of the Pixozy import flow:
   - Upload `.zip` in **Pixozy Admin → Artworks → Import** (leave password blank).
   - Open the imported artwork, check the preview & production tabs, and click **Save** once so validation status becomes verified (`已验证`).

---

## Reference Index

| File | What's Inside |
| :--- | :--- |
| [`references/01-zip-contract-and-pitfalls.md`](./references/01-zip-contract-and-pitfalls.md) | Top-level `info.txt` schema, z-order, `imported_previews` 1:1 scaling math, preview/production split, common pitfalls |
| [`references/02-text-acrylic-materials.md`](./references/02-text-acrylic-materials.md) | Text/paragraph, `ellipseArc` geometry formulas, `acrylicPreset` (4 native presets), 3D embroidery (5 crafts + 14 thread swatches), metallic/laser, `ringSurface` |
| [`references/03-images-ai-masks-borders.md`](./references/03-images-ai-masks-borders.md) | Image modes (`0/1/3/4`), `customShape` & `imageMask`, `imageContourBorder`, `aiProcessing`, `orderedProcessing`, `ai_preview`, `multi_image` |
| [`references/04-options-fees-conditions.md`](./references/04-options-fees-conditions.md) | Paid add-ons (`priceOn` + `price.value`), multi-select & per-item quantity limits, conditional display (`condition`), availability, color/clipart links |
| [`references/05-dynamic-vectors-calendar.md`](./references/05-dynamic-vectors-calendar.md) | `calendar` (heart/circle/rect + part colors + date rules), `jewelry-chain`, `map`, `moon-phase`, `star-map`, `qrcode`, 13 native vector engines |
| [`references/06-clipart-parts-and-ai-assets.md`](./references/06-clipart-parts-and-ai-assets.md) | Modular part-replacement cliparts (eyes/hats/hair), `clipartGroup` + `categoryFollow` + `grouped_reposition`, 5 runtime AI modes (`{当前上传图片}`, `promptInputs`, `referenceLayerId`, `text-to-image`), and Agent-side part alignment playbook |
| [`references/07-diagnostics-autofix-and-export.md`](./references/07-diagnostics-autofix-and-export.md) | Admin-exported `artwork.json` format, hidden control slot rules, form sanity & external font audits, buyer storefront simulation, non-destructive `--fix`, and Skills version update checks |
| [`examples/minimal-acrylic-nightlight-info.json`](./examples/minimal-acrylic-nightlight-info.json) | Copy-ready example: acrylic LED text + paid wooden base fee upsell + AI photo upload |
| [`examples/minimal-calendar-polaroid-info.json`](./examples/minimal-calendar-polaroid-info.json) | Copy-ready example: rounded photo mask + Valentine heart calendar + preview-only optical glass sheen |
| [`examples/modular-character-clipart-ai-info.json`](./examples/modular-character-clipart-ai-info.json) | Copy-ready example: grouped base character + swappable eyes + `categoryFollow` hats (`grouped_reposition` + `layerToggle`) + clipart-referenced AI photo generation |
