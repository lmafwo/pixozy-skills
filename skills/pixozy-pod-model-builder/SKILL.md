---
name: pixozy-pod-model-builder
description: >-
  Design, generate, configure, and package import-ready Pixozy POD customization
  model ZIPs (`uploads/custom/export/info.txt` + assets + fonts) without needing
  access to Pixozy's source code. Use when creating or iterating personalized POD
  products for Shopify, Shopline, or Shoplazza in Pixozy — including acrylic/glass
  light effects, 3D embroidery, custom jewelry chains, AI image generation &
  ordered photo processing, additional paid options (add-on fees & quantities),
  curved text, calendars, maps, and preview-vs-production separation.
---

# Pixozy POD Model Builder

Create, modify, validate, and package **Pixozy-compatible customization model ZIPs** that merchants can drag directly into Pixozy Admin (`Artworks → Import`, password left blank) and publish on **Shopify, Shopline, and Shoplazza**.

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
- **Material / Lighting Effects**: Acrylic LED/edge-glow (`base_text.acrylicPreset`), 3D embroidery (`tools.effects` + `tools.embroideryThreads`), metallic/laser engraving, ring inner-surface engraving (`tools.ringSurface`), night-light glow, optical glass reflection overlay.
- **Photo & AI Customization**: Buyer upload (`option: 3`), fixed transparency masks (`customShape` / `imageMask`), transparent contour stickers (`tools.imageContourBorder`), AI image processing (`imageUpload.aiProcessing` or `imageUpload.orderedProcessing`), multi-reference AI preview (`ai_preview`).
- **Monetization & Upsells (附加费)**: Paid option add-ons (`base_option.priceOn: true` + `price.value`), multi-select (`multiple: true`), per-option independent quantities (`quantity`), conditional layer visibility (`condition`).
- **Dynamic & Native Vector Engines**: Curved text (`ellipseArc` + `curveEnable: true`), 10-point text warp, `calendar` (heart/circle/rect highlight + per-part colors), `jewelry-chain`, `map`, `moon-phase`, `star-map`, `qrcode`, and 13+ native vector generators.

Read only the specific reference file(s) needed for the requested product:
- Always read: [`references/01-zip-contract-and-pitfalls.md`](./references/01-zip-contract-and-pitfalls.md)
- Text, acrylic, embroidery, laser, ring: [`references/02-text-acrylic-materials.md`](./references/02-text-acrylic-materials.md)
- Images, masks, contour borders, AI generation: [`references/03-images-ai-masks-borders.md`](./references/03-images-ai-masks-borders.md)
- Options, additional fees, quantities, conditions: [`references/04-options-fees-conditions.md`](./references/04-options-fees-conditions.md)
- Calendar, jewelry chain, map, moon/star, vectors: [`references/05-dynamic-vectors-calendar.md`](./references/05-dynamic-vectors-calendar.md)

### Step 2: Prepare Clean, Copyright-Safe Assets
- Generate or prepare **blank product mockups** (no hardcoded text on the plaque/mug/garment so text remains editable in Pixozy).
- Cut subject illustrations to **clean transparent PNGs** (no white fringe).
- Measure exact printable bounding boxes (in canvas pixels, e.g. `1600×1600`) so every layer aligns cleanly inside the physical plaque/frame.
- Always include an `800×800` transparent PNG (`transparent-800x800.png`) for `plan_config.imported_previews` and an `800×800` cover image for `preview_image`.

### Step 3: Author `uploads/custom/export/info.txt`
Observe the **6 non-negotiable Pixozy rules** (full details in `references/01-zip-contract-and-pitfalls.md`):
1. **Standard unencrypted ZIP** containing `uploads/custom/export/info.txt` and all referenced `/uploads/...` files.
2. **Layer Z-Order**: Assign `index_layer` ascending (`1` = bottommost background mockup, `N` = topmost overlay), and store `templates[0].layers` in reverse (`top-to-bottom` array order).
3. **`imported_previews` 1:1 Scale Rule**: `imported_previews.images[0].width/height` AND every print layer `rect.width/height` MUST equal the **exact natural pixel dimensions** of `image_url` (recommended: `transparent-800x800.png` with `width: 800, height: 800, rect: { left: 0, top: 0, width: 800, height: 800, angle: 0 }`). Mismatching `800` vs `1600` causes a 2× zoomed/cropped preview in Pixozy Admin!
4. **Curved Text (`ellipseArc`)**: MUST set `"curveEnable": true`. Angle `0°` is **12 o'clock (top center)**, `180°` is **6 o'clock (bottom center)**; the arc draws at `y = top - radiusY` (top arch) or `y = top + radiusY` (bottom smile arch).
5. **Preview vs Production Flags**: Set `renderToCanvas: false, renderToMirrorCanvas: false, previewShow: true` on all mockup backgrounds, glass sheens, and ambient preview overlays. Keep `renderToCanvas: true` on printable art, masked uploads, texts, and calendars.
6. **Every Relative Path Must Exist**: Every `/uploads/...` string in `info.txt` (including `preview_image`, `font[].url`, `tools.src`, `tools.fontUrl`, `customShape.uploadShapeUrl`, `apidata[].origin_image/thumb_image`, `imported_previews`) must exist at the exact matching path inside the ZIP.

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
| [`examples/minimal-acrylic-nightlight-info.json`](./examples/minimal-acrylic-nightlight-info.json) | Copy-ready example: acrylic LED text + paid wooden base fee upsell + AI photo upload |
| [`examples/minimal-calendar-polaroid-info.json`](./examples/minimal-calendar-polaroid-info.json) | Copy-ready example: rounded photo mask + Valentine heart calendar + preview-only optical glass sheen |
