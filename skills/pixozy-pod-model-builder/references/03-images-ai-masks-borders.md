# 03 · Images, Masks, Contour Borders & AI Image Processing

## 1. Image Layer Modes (`property.individuation_image.option`)

| `option` | Mode | Key Properties |
| :---: | :--- | :--- |
| `0` | Static image (mockup bg, decoration, sheen) | top-level `url` + `tools.src` + `scaleX/scaleY: 1`, `renderToCanvas`, `previewShow` |
| `1` | Single Clipart selector (e.g., eyes, glasses, icons) | `property.clipart` + `clipart_categories[]` |
| `2` | Grouped Clipart selector (`clipartGroup` + `categoryFollow`) | `property.clipartGroup` + top-level `resource` parent/child tree (see `06-clipart-parts-and-ai-assets.md`) |
| `3` | Buyer Photo Upload / AI Generation (with optional mask / AI) | `property.imageUpload` |
| `4` | Shared Image Consumer (reuses another upload) | `property.anotherLayer.layer` (source layer ID string) |
| `5` | Map layer | `property.map` (see `05-dynamic-vectors-calendar.md`) |
| `6` | Image Text / Picture Letters (Scrabble / floral alphabet) | `property.imageText` + `clipartCategoryId` |

### Clipart Layer Snippet (`option: 1`)
```json
{
  "id": 301, "layer_id": 301, "pid": 0, "type": "image", "title": "Choose Icon",
  "index_layer": 3, "index_preview": 3, "visible": 1, "selectable": 1, "open": 1,
  "tools": { "type": "image", "left": 500, "top": 500, "width": 600, "height": 600, "originX": "left", "originY": "top", "src": "/uploads/pixozy/demo/icon-1.png" },
  "property": {
    "individuation_image": { "option": 1, "renderToCanvas": true, "renderToMirrorCanvas": true, "previewShow": true },
    "clipart": {
      "title": "Choose Icon",
      "requiredOn": true,
      "category": {
        "valueCategoryId": 101,
        "valueDefault": 1001,
        "showType": 1,
        "apidata": [
          { "id": 1001, "relation_id": 101, "name": "Heart", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/demo/icon-1.png", "thumb_image": "/uploads/pixozy/demo/icon-1.png" }
        ]
      }
    }
  }
}
```
> Display styles (`showType`): thumbnail grid, text buttons, image dropdown, text-only dropdown. Layer-level display settings override category defaults.

### Shared Image Consumer Snippet (`option: 4`)
Reuses a buyer's uploaded photo (e.g., for a second side or separate print panel) without asking them to upload twice:
```json
"property": {
  "individuation_image": { "option": 4, "renderToCanvas": true, "renderToMirrorCanvas": true, "previewShow": true },
  "anotherLayer": { "layer": "201" },
  "imageUpload": {
    "type": 3,
    "initialFit": "contain",
    "sharedPositionBasis": "frame",
    "sharedPositionMode": "affine-frame"
  }
}
```

---

## 2. Buyer Photo Upload + Fixed Mask (`customShape` / `imageMask`)

Use a transparent PNG mask where **opaque white = visible photo** and **transparent = cropped out**.

```json
{
  "id": 201,
  "layer_id": 201,
  "pid": 0,
  "type": "image",
  "title": "Upload Couple Photo",
  "index_layer": 3,
  "index_preview": 3,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "url": "/uploads/pixozy/polaroid/sample-couple.jpg",
  "tools": {
    "type": "image",
    "left": 432,
    "top": 544,
    "width": 736,
    "height": 486,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "src": "/uploads/pixozy/polaroid/sample-couple.jpg",
    "strokeWidth": 0
  },
  "property": {
    "individuation_image": {
      "option": 3,
      "renderToCanvas": true,
      "renderToMirrorCanvas": true,
      "previewShow": true
    },
    "imageUpload": {
      "type": 3,
      "title": "Upload Your Favorite Photo",
      "uploadRemark": "Upload a clear, bright photo. You can zoom, rotate, and reposition.",
      "requiredOn": true,
      "initialFit": "cover",
      "cropEnabled": true,
      "cropMode": "fixed",
      "allowRotate": true,
      "allowZoomOut": true,
      "repositionEnabled": true,
      "customShape": {
        "enabled": true,
        "type": 2,
        "uploadShapeUrl": "/uploads/pixozy/polaroid/mask-polaroid-rounded.png"
      }
    }
  }
}
```

### Fixed Alpha Mask (`tools.imageMask`)
For image, text, or paragraph layers needing a non-moving alpha mask anchored to design coordinates (so buyer repositioning moves the photo *behind* the stationary mask):
```json
"tools": {
  "imageMask": {
    "url": "/uploads/pixozy/polaroid/mask-polaroid-rounded.png",
    "x": 0,
    "y": 0,
    "width": 1,
    "height": 1
  }
}
```
- `x`, `y`, `width`, `height` are normalized to the consumer layer's authored frame (`width > 0`, `height > 0`).
- Shared image layers do **not** inherit their source layer's mask; configure each consumer independently.

---

### 2B. Real-Time 3D Perspective Multi-Photo Preview (Non-AI — e.g. 6-Photo Ferris Wheel / Tilted Frames)

For physical products with **angled/tilted photo windows** (rotating Ferris wheel frames, desk cubes, angled wall frames, mug panels) that need **instant real-time buyer photo preview with ZERO AI latency**, use **1 clean background mockup (`option: 0`, preview-only) + N independent `imageUpload` (`option: 3`) layers with `tools.imagePerspective`** (+ an optional locked transparent foreground PNG overlay for metal spokes/bezels/glass reflections that pass *in front of* the uploaded photos):

```json
{
  "id": 201,
  "layer_id": 201,
  "pid": 0,
  "type": "image",
  "title": "Photo (1/6) - Top Center",
  "index_layer": 7,
  "index_preview": 1,
  "visible": 1,
  "selectable": 1,
  "open": 0,
  "url": "/uploads/pixozy/ferris-wheel/sample-1.jpg",
  "tools": {
    "type": "image",
    "left": 655.6,
    "top": 261.9,
    "width": 266.8,
    "height": 206.4,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "src": "/uploads/pixozy/ferris-wheel/sample-1.jpg",
    "strokeWidth": 0,
    "imagePerspective": {
      "sourceAspectRatio": 1.3333,
      "corners": {
        "tl": { "x": 0.0, "y": 0.030523 },
        "tr": { "x": 0.999625, "y": 0.0 },
        "br": { "x": 1.0, "y": 1.0 },
        "bl": { "x": 0.0, "y": 1.0 }
      }
    }
  },
  "property": {
    "individuation_image": {
      "option": 3,
      "renderToCanvas": true,
      "renderToMirrorCanvas": true,
      "previewShow": true
    },
    "imageUpload": {
      "type": 2,
      "title": "Photo (1/6) - Top Center",
      "uploadRemark": "Upload photo 1 (Top Center frame). Auto-crops 4:3 and previews live.",
      "requiredOn": true,
      "cropMode": "fixed",
      "cropAspectRatio": 1.3333,
      "initialFit": "cover",
      "allowZoomOut": true,
      "allowRotate": true,
      "minimumSize": { "enabled": false }
    }
  }
}
```

**Real-Engine `tools.imagePerspective` Rules (Strict)**:
1. **Always Include Both `layer.url` AND `tools.src` (Plus `scaleX: 1, scaleY: 1`)**: Pre-populate each photo slot with a crisp default sample image whose aspect ratio matches `sourceAspectRatio` (e.g. `800×600` for `1.3333`), so merchants immediately see the finished 3D result upon importing into Pixozy Admin AND buyers see instant live replacement on upload.
2. **Coordinate System**: Set `tools.{left, top, width, height}` to the bounding box of the 4 frame corners in canvas pixels, then normalize each corner into `[0, 1]` relative to that box (`x = (px - left) / width`, `y = (py - top) / height`).
3. **Convex Quad Order**: `corners` MUST have keys `tl`, `tr`, `br`, `bl` forming a strictly non-degenerate convex quad (all 4 edge cross-products strictly positive or strictly negative) with finite coordinates in `[-100, 100]` and `sourceAspectRatio` in `(0, 100]`.
4. **Match `cropAspectRatio` to `sourceAspectRatio`**: On `type: 2` crop uploads, set `imageUpload.cropAspectRatio` equal to `imagePerspective.sourceAspectRatio` (e.g. `1.3333` for 4:3 frames) and `initialFit: "cover"` so uploaded photos never stretch.
5. **Mutual Exclusion**: Do NOT combine `tools.imagePerspective` with `tools.imageContourBorder`.
6. **Why Independent `option: 3` Layers Instead of `multiImage.fixedTargetLayerIds`**: Independent `option: 3` upload layers live-preview in **BOTH Pixozy Admin (center canvas + right-side `成品预览`) AND the live storefront**, whereas `multiImage.fixedTargetLayerIds` currently only live-previews on the storefront.

---

## 3. Transparent Contour Border (`tools.imageContourBorder`)

Creates crisp die-cut sticker / double-layer acrylic / wooden outline borders around transparent PNGs or clipart.

```json
"tools": {
  "imageContourBorder": {
    "algorithm": "teeinblue-alpha-v1",
    "size": 18,
    "color": "#ffffff",
    "line": false,
    "fit": "contain"
  }
}
```

**Strict Schema Rules**:
- `algorithm` MUST be `"teeinblue-alpha-v1"`.
- `size`: positive finite number (design pixels).
- `color`: `#rrggbb` or `#rrggbbaa`.
- `line`: boolean (`true` = thin outline stroke, `false` = solid contour halo).
- `fit`: `"fill" | "cover" | "contain"`.
- **Forbidden combinations**: Do NOT place `imageContourBorder` on layers that also use `upload`, `filter`, `filterBindings`, `imageText`, `map`, `qrCode`, `moonPhase`, or `perspective`.

---

## 4. AI Image Processing on Buyer Uploads

Pixozy supports **two** clean AI upload patterns inside `property.imageUpload`:

### `imageUpload.type` Modes (Critical!)
In `info.txt`, `property.imageUpload.type` controls crop vs reposition mode:
- `type: 1` — Plain upload (`cropEnabled: false`, `repositionEnabled: false`)
- `type: 2` — Crop editor (`cropEnabled: true`, `repositionEnabled: false`)
- `type: 3` — Interactive reposition on canvas (`cropEnabled: false`, `repositionEnabled: true`; supports `allowRotate: true`, `allowZoomOut: true`)

### Pattern A: Standard Merchant AI Processing (`aiProcessing` + Optional Auto Cutout — Recommended Default!)
Matches Pixozy Admin's built-in **「上传照片后使用 AI 处理」** switch + magic photo token **`{当前上传图片}`** + reference image + optional automatic background removal (`imageEffectSet.imageEffects: ["background.remove_background"]` with matching `imageEffectList`). Works across Shopify, Shoplazza, and Shopline AND supports free canvas drag/zoom (`type: 3`)!

Supports **three** flexible sub-modes (see [`references/06-clipart-parts-and-ai-assets.md`](./06-clipart-parts-and-ai-assets.md) for full multi-layer examples):
1. **Photo + Fixed Style Reference + Optional Cutout & Variables**: Use exact photo token `{当前上传图片}` (single braces, NOT `{{...}}`!) + bundled `referenceImage` (on a clean solid white `#FFFFFF` background when pairing with `remove_background`) + optional `promptInputs` + optional `imageEffectSet`.
2. **Photo + Dynamic Clipart Style Reference (`referenceLayerId`)**: Bind an independent `clipart` (`option: 1`) or `clipartGroup` (`option: 2`) layer so the buyer's chosen clipart becomes the AI reference image (cannot combine with fixed `referenceImage`/`baseImage`).
   - **Multi-Style AI Puzzle / Portrait Blueprint (Pieceify Pattern)**: Put the clipart style selector (`option: 1`, `previewShow: true, renderToCanvas: false`, `index_preview: 1`) directly underneath the buyer `imageUpload` layer (`option: 3`, `url: transparent-1280x1280.png`, `renderToCanvas: true`, `index_preview: 2`) and place any preview-only jigsaw cut-lines / glass overlay (`renderToCanvas: false`) on top! Before upload, clicking any style card switches the live preview immediately; after upload, the opaque AI artwork covers the sample while keeping the overlay on top, and production outputs ONLY the pure AI print art. **Prompt Subject-Isolation Rule**: Always explicitly tell the AI to preserve ONLY the exact subject(s) and count of people/pets from `{当前上传图片}` and NEVER copy faces or extra people from the reference image!
3. **Pure Text-to-Image (`mode: "text-to-image"`)**: No buyer upload needed; drives generation solely from `promptInputs` (buyer text/option layers). Must NOT set `referenceImage`, `baseImage`, `referenceLayerId`, or `{当前上传图片}`.

```json
"imageUpload": {
  "type": 3,
  "title": "Upload Photo",
  "uploadRemark": "1. Upload a clear front-facing photo. 2. AI converts your photo and removes the background automatically (1-2 min).",
  "requiredOn": true,
  "initialFit": "contain",
  "containAlign": "bottom-center",
  "repositionEnabled": true,
  "allowRotate": true,
  "allowZoomOut": true,
  "aiProcessing": {
    "enabled": true,
    "prompt": "Transform the couple in {当前上传图片} into a warm 3D hand-carved wooden caricature bust matching the reference image, isolated on a pure solid white background, no text",
    "referenceImage": "/uploads/pixozy/my-product/style-ref.png",
    "allowRegenerate": true
  },
  "imageEffectSet": {
    "imageEffects": ["background.remove_background"],
    "imageEffectList": [
      {
        "id": "remove-background",
        "name": "Remove background",
        "action": "remove_background",
        "status": 1,
        "price": 0,
        "typeCode": "cutout",
        "loadTime": 30
      }
    ],
    "original_img_url": ""
  }
}
```
**Strict Validation Rules for `aiProcessing` & `imageEffectSet`**:
- Every single-brace `{token}` in `prompt` (other than `{当前上传图片}`) MUST be declared in `promptInputs`, and every declared `promptInputs[].token` MUST appear in `prompt` (double braces `{{...}}` are literal text).
- `promptInputs[].kind`: `"text"` (or omitted) must reference an independent `text`/`paragraph` layer; `"option"` must reference an independent `option` layer with non-empty options.
- `referenceImage` / `baseImage` must be either a bundled `/uploads/...` path inside the ZIP (rewritten to HTTPS on import) or an `https://` URL; `referenceImage`, `baseImage`, and `referenceLayerId` are mutually exclusive.
- Whenever `imageEffectSet.imageEffects` is non-empty, ALWAYS include the matching `imageEffectList` entry so Pixozy Admin's effect selector renders properly.
- Cannot combine `orderedProcessing` with `aiProcessing.enabled: true` or `imageEffectSet.imageEffects`.

### Pattern B: Ordered Image Processing (`orderedProcessing` — Specialized Crop / Solid-Black-Backdrop LED Pipelines)
Use ONLY when you specifically need a deterministic step-by-step pipeline with `removeSolidBlackBackdrop: true` / `trimTransparentBounds: true` (e.g., glowing LED acrylic line-art on solid black backdrop). Note that `orderedProcessing` leaves Pixozy Admin's standard `aiProcessing` magic-token switch OFF and cannot combine with `type: 3` reposition or `imageEffectSet`.

Allowed `order` values (ONLY these 4 combinations are valid!):
1. `["generate"]` — AI style transfer / generation only
2. `["crop", "generate"]` — buyer crops first, then AI generates
3. `["generate", "crop"]` — AI generates first, then buyer crops
4. `["generate", "remove-background"]` — AI generates, then removes background

```json
"imageUpload": {
  "type": 2,
  "title": "Upload Pet / Couple Photo",
  "requiredOn": true,
  "initialFit": "contain",
  "containAlign": "bottom-center",
  "orderedProcessing": {
    "order": ["crop", "generate"],
    "prompt": "Cute 3D Pixar-style Valentine portrait figurine on pure solid black background, soft studio lighting, crisp edges, no text",
    "referenceImage": "/uploads/pixozy/my-product/style-ref.png",
    "removeSolidBlackBackdrop": true,
    "trimTransparentBounds": true
  }
}
```

**Strict Validation Rules for `orderedProcessing` & `containAlign`**:
- `prompt` must be a non-empty string.
- **`imageUpload.type` MUST match `order`**:
  - `["crop", "generate"]` or `["generate", "crop"]` → MUST use **`type: 2`** (crop enabled).
  - `["generate"]` or `["generate", "remove-background"]` → MUST use **`type: 1`** (plain upload, no crop).
  - **`type: 3` (reposition) CANNOT be combined with `orderedProcessing`**!
- Cannot combine `orderedProcessing` with `aiProcessing.enabled: true` or `imageEffectSet.imageEffects`.
- `containAlign` (requires `initialFit: "contain"`) ONLY accepts: `"center"`, `"bottom-center"`, `"bottom-left"`, `"bottom-right"`, `"left-center"`, `"right-center"`.
- `removeSolidBlackBackdrop: true` is ONLY valid when `order[0] === "crop"` (i.e. `["crop", "generate"]`).
- `trimTransparentBounds: true` requires `removeSolidBlackBackdrop: true`, `initialFit: "contain"`, AND an explicit valid `containAlign` (e.g. `"bottom-center"`).

---

## 5. AI Preview & Canvas Output Layer (`type: "aiPreview"`)

Pixozy's `type: "aiPreview"` layer supports **two core architectures**:

### 5A. AI Canvas Output (`ai_preview.canvasImage`) — Welded Die-Cut Metal/Wood Signs & Scene Replacement

Use **`ai_preview.canvasImage`** whenever custom text or elements must be **physically welded/merged** into the product geometry (e.g., laser-cut metal wall signs, carved name frames, cast bronze/wood monograms) so the AI-generated transparent PNG **directly replaces the sample artwork on both the storefront preview canvas AND factory production output**:

```json
{
  "id": 601,
  "layer_id": 601,
  "pid": 0,
  "type": "aiPreview",
  "title": "Generate AI Metal Sign Preview",
  "index_layer": 6,
  "index_preview": 6,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "tools": {
    "type": "aiPreview",
    "left": 210,
    "top": 120,
    "width": 1180,
    "height": 1280,
    "originX": "left",
    "originY": "top",
    "angle": 0,
    "opacity": 1
  },
  "property": {
    "ai_preview": {
      "title": "Generate AI Metal Sign Preview",
      "remark": "Enter your custom name above, then click Preview to generate your welded metallic name sign.",
      "requiredOn": true,
      "baseImage": "/uploads/pixozy/metal-sign/ref-sample-sign.png",
      "prompt": "Using [底图] as exact layout/style reference, keep the entire ornate gold frame intact and replace ONLY the bottom name with \"{Enter Name}\" in physically welded 3D brushed gold metal script fused to the inner oval rim. Output on a clean transparent background.",
      "allowRegenerate": true,
      "allowPurchaseWithoutPreview": false,
      "canvasImage": {
        "fit": "contain",
        "alignment": 4,
        "trimTransparent": true,
        "previewShow": true,
        "renderToCanvas": true,
        "renderToMirrorCanvas": true,
        "hideLayerIds": ["201", "401"]
      }
    }
  }
}
```

**Real-Engine `ai_preview` & `canvasImage` Contract Rules (Strict)**:
1. **Single `aiPreview` Owner**: A template using `canvasImage` MUST contain **exactly 1** `type: "aiPreview"` layer (`compile-pod-experience.ts` rejects multiple `aiPreview` layers).
2. **`baseImage` Required (Unless `referenceInputs` Is Set)**: Pixozy Admin rejects an empty `baseImage` in standard `aiPreview` mode. Always bundle a clean `/uploads/...` reference PNG/JPG (or valid `https://...` URL) and reference `[底图]` in `prompt`.
3. **Variable Text Layers (`{LayerLabel}`) — Disable Canvas Output, NEVER Hide the Control**:
   - Reference buyer inputs in `prompt` via `{LayerLabel}` (matching `individuation_text.title` / `base_option.text` / `layer.title`) or numeric `{layerId}` (e.g. `{401}`). Single-photo upload layers (`option: 3`) are NOT substituted via `{token}` — bind those via `referenceInputs`.
   - For text layers that exist ONLY to feed `{Enter Name}` into AI (so plain floating letters never double-print on top of the welded AI sign), **keep `visible: 1` (do NOT hide via `visible: 0` or `hiddenControls`)** and set `base_text.previewShow: false`, `renderToCanvas: false`, `renderToMirrorCanvas: false`.
   - When localizing the ZIP (`localize_pixozy_zip.py apply`), `{OldLabel}` tokens in `ai_preview.prompt` are automatically updated to `{NewLabel}` while keeping English AI prompt prose intact.
4. **`canvasImage` Fields**:
   - `fit`: `"contain"` or `"cover"`.
   - `alignment`: integer `0..8` (`0`=top-left, `1`=top-center, `2`=top-right, `3`=mid-left, **`4`=center**, `5`=mid-right, `6`=bottom-left, `7`=bottom-center, `8`=bottom-right).
   - `trimTransparent`, `previewShow`, `renderToCanvas`, `renderToMirrorCanvas`: ALL 4 must be booleans, and at least one of the 3 visibility flags must be `true`.
   - `hideLayerIds`: array of unique existing `text`, `paragraph`, or `image` layer ID strings to hide once the AI canvas image is applied (e.g. initial sample sign `["201", "401"]`).
   - `tools.width` & `tools.height`: finite numbers in `1..32768` defining the exact placement box on the canvas.
   - **Mutual Exclusion**: `canvasImage` CANNOT be combined with `outputLayerIds`.
   - **Checkout Guard**: Prefer `allowPurchaseWithoutPreview: false` so buyers must generate/approve their AI artwork before checkout (and editing `{Enter Name}` automatically invalidates stale AI previews). Setting `allowPurchaseWithoutPreview: true` with `canvasImage.renderToCanvas: true` requires at least one unconditional, non-toggled printable fallback image/text layer.

---

### 5B. Multi-Reference AI Preview Modal (`referenceInputs`)

Combines multiple uploaded photos/slots in a fixed order to generate a unified AI preview (optional `outputLayerIds` writes the generated image into existing `image` layers instead of `canvasImage`):

```json
{
  "id": 701,
  "layer_id": 701,
  "pid": 0,
  "type": "aiPreview",
  "title": "AI Couple Scene Preview",
  "index_layer": 7,
  "index_preview": 7,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "tools": {
    "type": "aiPreview",
    "left": 300,
    "top": 300,
    "width": 1000,
    "height": 1000
  },
  "property": {
    "ai_preview": {
      "title": "Generate AI Scene Preview",
      "requiredOn": true,
      "referenceIdSpace": "editor",
      "referenceInputs": [
        { "layerId": "201", "index": 0 },
        { "layerId": "202", "index": 1 }
      ],
      "prompt": "Combine both portraits into a romantic sunset beach couple illustration",
      "allowRegenerate": true,
      "allowPurchaseWithoutPreview": false
    }
  }
}
```

## 6. Multi-Image Fixed Slots (`type: "multiImage"`)

`multi_image.fixedTargetLayerIds` binds a single multi-file uploader to independent static image layers on the same template (empty slots stay hidden on storefront, dragging swaps slot contents).

> **⚠️ Pixozy Admin Preview Limitation**: `multi_image.fixedTargetLayerIds` currently **only live-previews on the Native V2 storefront** — uploading inside **Pixozy Admin Editor's right-side `成品预览`** does NOT populate the target image layers. Whenever merchants expect to test live multi-photo replacement right inside Pixozy Admin (e.g. 6-photo Ferris wheel frames, multi-window photo plaques), **prefer independent `imageUpload` (`option: 3`) layers with `tools.imagePerspective`** (Section 2B above) instead of `multiImage.fixedTargetLayerIds`.
