# 06 · Modular Part-Replacement Clipart & AI Asset Playbook

This guide explains **two coupled superpowers** that let an Agent design and ship complete, commercially competitive POD products (e.g., mix-and-match cartoon characters, pet portraits with swappable hats/eyes/outfits, or AI-styled custom gifts) directly into Pixozy via ZIP import:

1. **Pixozy's Exact Clipart & Linked-Group JSON Contracts** (`option: 1` single clipart, `option: 2` `clipartGroup`, `categoryFollow`, `grouped_reposition`, `layerToggle`, and `option: 6` `imageText`).
2. **Pixozy's 5 Runtime AI Patterns** (including binding buyer-chosen **clipart** as an AI style/costume reference via `referenceLayerId` and injecting buyer **text/options** via `promptInputs`).
3. **Agent-Side AI Asset Generation & Pixel-Alignment Workflow** — how to generate local replaceable parts (eyes, hats, glasses, hairstyles, bodies) with zero coordinate drift and crisp zoomed swatch thumbnails.

---

## 1. Two Ways to Build Replaceable Local Parts (Eyes, Hats, Hair, Outfits)

When buyers customize parts like **eyes**, **glasses**, **hats**, **hairstyles**, or **accessories**, pick one of these two coordinate strategies:

### Strategy A: Shared-Canvas Full-Frame Transparent PNG (Recommended — 0px Drift!)
- Author **every** interchangeable part (`base-body.png`, `eyes-smile.png`, `eyes-wink.png`, `hat-santa.png`, `hat-beret.png`) at the **exact same canvas pixel dimensions** (e.g. `1000×1000` transparent RGBA PNG), with each part painted at its exact final position on the character.
- Every layer uses the **exact same** `tools.{ left, top, width, height }` rectangle on the artwork canvas.
- **Critical UX detail**: Because eyes or small hats occupy only a small area of a `1000×1000` PNG, ALWAYS generate a **tightly cropped `256×256` zoomed swatch image** for `thumb_image` while keeping the full-frame `1000×1000` PNG as `origin_image`!
  - `origin_image` → drawn on canvas (perfect 0px alignment with base head/body).
  - `thumb_image` → shown in buyer's option picker (large, readable close-up of just the eyes or hat).

### Strategy B: Local Sub-Box Anchor + Optional Per-Category Reposition
- Give each part layer its own smaller bounding box (e.g., Eyes box `left: 620, top: 520, width: 360, height: 140`; Hat box `left: 520, top: 210, width: 560, height: 320`).
- Crop each part PNG to fit that local anchor box cleanly.
- If different character poses put the head at different coordinates, use **`option: 2` (`clipartGroup`) + `categoryFollow` + `tools.grouped_reposition`** so Pixozy moves and rotates the Hat/Eyes layer automatically per pose!

### Recommended Layer Z-Order (Bottom → Top)
Assign `index_layer` ascending from bottom (`1`) to top (`N`), then reverse the `templates[0].layers` array (`top-to-bottom`):
1. `index_layer: 1` — Preview-only mockup background (`option: 0`, `renderToCanvas: false, previewShow: true`)
2. `index_layer: 2` — Printable backdrop / frame (`option: 0` or `option: 1`)
3. `index_layer: 3` — Base Character / Body / Pose (`option: 1` or `option: 2`)
4. `index_layer: 4` — Eyes / Facial Expression (`option: 1` or `option: 2`)
5. `index_layer: 5` — Hairstyle (`option: 1` or `option: 2`)
6. `index_layer: 6` — Glasses / Blush / Small Face Accessories (`option: 1`, optional `layerToggle: true`)
7. `index_layer: 7` — Hat / Crown / Headwear (`option: 1` or `option: 2` with `categoryFollow`, optional `layerToggle: true`)
8. `index_layer: 8` — Custom Text / Name (`type: "text"`)
9. `index_layer: 9` — Preview-only glass sheen / acrylic reflection (`option: 0`, `renderToCanvas: false, previewShow: true`)

---

## 2. Single Clipart Layer (`option: 1`) — e.g., Swappable Eyes or Glasses

```json
{
  "id": 302,
  "layer_id": 302,
  "pid": 0,
  "type": "image",
  "title": "Choose Eyes",
  "index_layer": 4,
  "index_preview": 4,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "url": "/uploads/pixozy/char-demo/eyes-smile.png",
  "tools": {
    "type": "image",
    "left": 300,
    "top": 240,
    "width": 1000,
    "height": 1000,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "src": "/uploads/pixozy/char-demo/eyes-smile.png",
    "strokeWidth": 0
  },
  "property": {
    "individuation_image": {
      "option": 1,
      "renderToCanvas": true,
      "renderToMirrorCanvas": true,
      "previewShow": true
    },
    "clipart": {
      "title": "Choose Eyes",
      "requiredOn": true,
      "category": {
        "valueCategoryId": 201,
        "valueDefault": 2011,
        "showType": 1,
        "apidata": [
          {
            "id": 2011,
            "relation_id": 201,
            "name": "Happy Smile",
            "type": "image",
            "order": 1,
            "origin_image": "/uploads/pixozy/char-demo/eyes-smile.png",
            "thumb_image": "/uploads/pixozy/char-demo/thumb-eyes-smile.png"
          },
          {
            "id": 2012,
            "relation_id": 201,
            "name": "Playful Wink",
            "type": "image",
            "order": 2,
            "origin_image": "/uploads/pixozy/char-demo/eyes-wink.png",
            "thumb_image": "/uploads/pixozy/char-demo/thumb-eyes-wink.png"
          }
        ]
      }
    }
  }
}
```

### Display Modes (`showType`)
| `showType` | Storefront UI | Best For |
| :---: | :--- | :--- |
| `1` | Image thumbnail grid (`image`) | Eyes, hats, hair, poses, breeds, icons (use zoomed `thumb_image`!) |
| `2` | Dropdown select (`dropdown`) | Long lists (20+ breeds, states, zodiac signs) |
| `0` or `3` | Text buttons (`button`) | Short text labels ("Classic", "Wink", "Heart Eyes") |

### Optional Accessories ("No Hat" / "Add Glasses")
You have two clean ways to make a part optional:
1. **Built-in Layer Toggle Checkbox** (adds an on/off toggle switch directly above the picker):
   ```json
   "individuation_image": {
     "option": 1,
     "layerToggle": true,
     "toggleTitle": "Add Hat",
     "layerDefaultEnable": true,
     "renderToCanvas": true,
     "renderToMirrorCanvas": true,
     "previewShow": true
   }
   ```
2. **Explicit `"None"` Clipart Option**: Add an entry in `apidata[]` whose `origin_image` is a transparent PNG (e.g., `transparent-800x800.png`) and whose `thumb_image` is a clean `"None"` icon.

---

## 3. Grouped Clipart (`option: 2`) & Linked Part Follow (`categoryFollow`)

Use **`option: 2` (`property.clipartGroup`)** when a part has **two levels** (e.g., `Character Style → Poses`, `Pet Type → Breeds`, or `Hair Style → Hair Colors`).

Use **`categoryFollow`** when choosing a category on **Layer A** (e.g., Cat vs Dog, or Front Pose vs Side Pose) should **automatically switch the child category** of **Layer B** (e.g., Cat Hats vs Dog Hats, or Front-View Eyes vs Side-View Eyes) — buyers only pick the hat inside the matching category!

### Top-Level `resource` Tree Format (Required for `clipartGroup`)
Place the parent category (`pid: 0, list: []`) and each child category (`pid: <parentId>, list: [...]`) inside top-level `resource: [[ ... ]]`:

```json
"resource": [
  [
    {
      "type": "clipart",
      "category": { "id": 100, "pid": 0, "name": "Character Pose", "category_type": "clipart_category", "children_type": 1 },
      "list": []
    },
    {
      "type": "clipart",
      "category": { "id": 101, "pid": 100, "name": "Cat Pose", "category_type": "clipart_category", "children_type": 1 },
      "list": [
        { "id": 1011, "relation_id": 101, "name": "Orange Tabby", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/demo/cat-orange.png", "thumb_image": "/uploads/pixozy/demo/thumb-cat-orange.png" },
        { "id": 1012, "relation_id": 101, "name": "Tuxedo Cat", "type": "image", "order": 2, "origin_image": "/uploads/pixozy/demo/cat-tuxedo.png", "thumb_image": "/uploads/pixozy/demo/thumb-cat-tuxedo.png" }
      ]
    },
    {
      "type": "clipart",
      "category": { "id": 102, "pid": 100, "name": "Dog Pose", "category_type": "clipart_category", "children_type": 1 },
      "list": [
        { "id": 1021, "relation_id": 102, "name": "Golden Puppy", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/demo/dog-golden.png", "thumb_image": "/uploads/pixozy/demo/thumb-dog-golden.png" }
      ]
    },
    {
      "type": "clipart",
      "category": { "id": 300, "pid": 0, "name": "Hats", "category_type": "clipart_category", "children_type": 1 },
      "list": []
    },
    {
      "type": "clipart",
      "category": { "id": 301, "pid": 300, "name": "Cat Hats", "category_type": "clipart_category", "children_type": 1 },
      "list": [
        { "id": 3011, "relation_id": 301, "name": "Santa Hat", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/demo/hat-cat-santa.png", "thumb_image": "/uploads/pixozy/demo/thumb-hat-santa.png" },
        { "id": 3012, "relation_id": 301, "name": "Beret Hat", "type": "image", "order": 2, "origin_image": "/uploads/pixozy/demo/hat-cat-beret.png", "thumb_image": "/uploads/pixozy/demo/thumb-hat-beret.png" }
      ]
    },
    {
      "type": "clipart",
      "category": { "id": 302, "pid": 300, "name": "Dog Hats", "category_type": "clipart_category", "children_type": 1 },
      "list": [
        { "id": 3021, "relation_id": 302, "name": "Santa Hat", "type": "image", "order": 1, "origin_image": "/uploads/pixozy/demo/hat-dog-santa.png", "thumb_image": "/uploads/pixozy/demo/thumb-hat-santa.png" },
        { "id": 3022, "relation_id": 302, "name": "Cowboy Hat", "type": "image", "order": 2, "origin_image": "/uploads/pixozy/demo/hat-dog-cowboy.png", "thumb_image": "/uploads/pixozy/demo/thumb-hat-cowboy.png" }
      ]
    }
  ]
]
```

### Follower Layer Snippet (`categoryFollow` + `grouped_reposition`)
```json
{
  "id": 303,
  "layer_id": 303,
  "pid": 0,
  "type": "image",
  "title": "Choose Hat",
  "index_layer": 5,
  "index_preview": 5,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "url": "/uploads/pixozy/demo/hat-cat-santa.png",
  "tools": {
    "type": "image",
    "left": 500,
    "top": 220,
    "width": 600,
    "height": 340,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "src": "/uploads/pixozy/demo/hat-cat-santa.png",
    "strokeWidth": 0,
    "grouped_reposition": {
      "301": { "left": 500, "top": 220, "width": 600, "height": 340, "angle": 0 },
      "302": { "left": 540, "top": 180, "width": 640, "height": 360, "angle": -4 }
    }
  },
  "property": {
    "individuation_image": {
      "option": 2,
      "layerToggle": true,
      "toggleTitle": "Add Hat",
      "layerDefaultEnable": true,
      "renderToCanvas": true,
      "renderToMirrorCanvas": true,
      "previewShow": true
    },
    "clipartGroup": {
      "title": "Choose Hat",
      "requiredOn": false,
      "selectFirstChildOnGroupChange": true,
      "defaultOptionIdsByCategoryId": { "301": 3011, "302": 3021 },
      "categoryFollow": {
        "sourceLayerId": "301",
        "categoryIdsBySourceCategoryId": { "101": 301, "102": 302 }
      },
      "group": {
        "valueCategoryId": 300,
        "valueDefaultGroup": 301,
        "valueDefault": 3011,
        "showType": 1
      }
    }
  }
}
```

### Strict `categoryFollow` Schema Rules
- `sourceLayerId` MUST reference another independent `image` layer on the **same template** with `option: 2` (`clipartGroup`) that does **not** itself have `categoryFollow` (no chained follows).
- Every key in `categoryIdsBySourceCategoryId` must be a valid child category ID of the source layer's root category, and every value must be a valid positive integer child category ID of this follower layer's root category.
- `grouped_reposition` keys must be numeric child category IDs, each with finite `left`, `top`, `angle`, and positive `width > 0`, `height > 0`.

---

## 4. Pixozy's 5 Runtime AI Generation Patterns

Choose the exact AI pattern that matches your product experience:

| Pattern | Buyer Inputs | JSON Config | Best Product Ideas |
| :--- | :--- | :--- | :--- |
| **1. Ordered Photo AI** | Photo + optional Crop | `imageUpload.orderedProcessing` | 3D acrylic figurines, die-cut pet/couple standees (with auto black-backdrop removal + tight trim) |
| **2. Photo + Text/Option AI** | Photo + Text/Option layers | `imageUpload.aiProcessing` + `{当前上传图片}` + `promptInputs` | Travel tote bag ("draw landmarks for `{City}`"), custom pet jersey with `{PetName}` + `{JerseyColor}` |
| **3. Photo + Clipart Style AI** | Photo + Clipart/ClipartGroup layer | `imageUpload.aiProcessing` + `{当前上传图片}` + `referenceLayerId` | Pick a costume / hat / pose / art-style clipart → AI merges buyer's face into that exact selected clipart! |
| **4. Pure Text-to-Image AI** | Text / Option layers only (NO photo upload!) | `imageUpload.aiProcessing` with `mode: "text-to-image"` + `promptInputs` | Custom family crest, fantasy pet portrait from breed + hat option + name, zodiac art |
| **5. Multi-Photo Scene Preview** | 2+ uploaded photos | `type: "aiPreview"` + `ai_preview.referenceInputs` | Couple / family / multi-pet merged scene illustrations |

### Critical Prompt Token Rules (Enforced by Pixozy Schema!)
1. **Buyer's uploaded photo token**: MUST be the exact single-brace token **`{当前上传图片}`** (NOT `{{photoToken}}`!).
2. **Dynamic buyer text/option variables**:
   - Declare each variable in `promptInputs`:
     ```json
     "promptInputs": [
       { "token": "City", "layerId": "501", "kind": "text" },
       { "token": "Hat Style", "layerId": "502", "kind": "option" }
     ]
     ```
   - Use single braces in `prompt`: `"Draw the person from {当前上传图片} visiting {City} wearing a {Hat Style}."`
   - **Exact 1-to-1 rule**: Every single-brace `{token}` in `prompt` (except `{当前上传图片}`) MUST exist in `promptInputs`, AND every item in `promptInputs` MUST appear at least once in `prompt`!
   - Double braces `{{literal}}` are treated as literal text, NOT variables.
   - `kind`: `"text"` (or omitted) must target an independent `text` or `paragraph` layer (with plain text input); `"option"` must target an independent `option` layer with non-empty options.
3. **Dynamic Clipart Reference (`referenceLayerId`)**:
   - Points to an independent `image` layer on the same template configured as `clipart` (`option: 1`) or `clipartGroup` (`option: 2`).
   - Cannot combine `referenceLayerId` with fixed `referenceImage` or `baseImage`.
   - When `referenceLayerId` is set, `promptInputs` allows up to **31** text/option inputs (32 without `referenceLayerId`).
   - Tip: If the clipart layer is ONLY a style/costume selector for AI and shouldn't also stamp on top of the canvas, set `previewShow: false, renderToCanvas: false, renderToMirrorCanvas: false` on that clipart layer while keeping `visible: 1`!
4. **Pure Text-to-Image (`mode: "text-to-image"`)**:
   - MUST NOT set `referenceImage`, `baseImage`, or `referenceLayerId`.
   - `prompt` MUST NOT contain `{当前上传图片}`.
   - Use `imageUpload.type: 1` and provide a nice sample artwork in `tools.src` so the canvas preview looks great before the buyer clicks "Generate image".

### Example: Photo + Clipart Style Reference + Text Variable (`aiProcessing`)
```json
"imageUpload": {
  "type": 2,
  "title": "Upload Face Photo",
  "requiredOn": true,
  "initialFit": "cover",
  "cropEnabled": true,
  "cropMode": "fixed",
  "aiProcessing": {
    "enabled": true,
    "prompt": "Transform the person from {当前上传图片} into the exact costume, hat, and watercolor style of the reference image, holding a small banner reading {Name}. Clean studio background.",
    "referenceLayerId": "301",
    "promptInputs": [
      { "token": "Name", "layerId": "401", "kind": "text" }
    ],
    "allowRegenerate": true
  }
}
```

### Example: Pure Text-to-Image Driven by Options & Text (`mode: "text-to-image"`)
```json
"imageUpload": {
  "type": 1,
  "title": "Generate Custom Illustration",
  "requiredOn": true,
  "initialFit": "contain",
  "containAlign": "center",
  "aiProcessing": {
    "mode": "text-to-image",
    "enabled": true,
    "prompt": "Cute storybook illustration of a {Breed} wearing a {HatStyle}, pastel colors, transparent-friendly pure white background, no text",
    "promptInputs": [
      { "token": "Breed", "layerId": "201", "kind": "option" },
      { "token": "HatStyle", "layerId": "202", "kind": "option" }
    ],
    "allowRegenerate": true
  }
}
```

---

## 5. Agent-Side Playbook: Generating Pixel-Aligned Replaceable Clipart Parts

When a merchant asks you to **create a brand-new POD product with swappable parts** (e.g., eyes, hats, glasses, hairstyles, pet outfits) using your image generator + Python/Pillow:

### Step 1: Lock the Master Anchor Grid First
Before generating any images, write down exact pixel landmarks on a shared square transparent canvas (e.g., `1000×1000`):
- **Head center**: `(500, 440)`, head width `~320px`
- **Eyes anchor box**: `x=370..630, y=405..485` (`260×80`)
- **Glasses anchor box**: `x=340..660, y=395..500` (`320×105`)
- **Hat anchor box**: `x=270..730, y=130..355` (`460×225`, brim sits cleanly at `y=340`)
- **Body / Torso**: `x=240..760, y=540..940`

### Step 2: Generate the Clean Base Character First
- Prompt your image generator for a **clean, front-facing (or fixed 3/4) character on a pure solid background** (`#FFFFFF` or `#00FF00` / `#000000` with zero cast shadow), with **NO hat**, **NO glasses**, and if eyes will be replaced, either a blank face area or neutral eyes that replacement eye patches cleanly cover.
- Remove the background cleanly (alpha matting / flood-fill + edge despill — zero white halo!), scale/center the character to match your Step 1 landmarks, and save as `base-character.png` (`1000×1000` RGBA).

### Step 3: Generate Local Replacement Parts (2 Proven Methods)
- **Method 1 (Isolated Part Generation + `prepare_clipart_part.py align`) — Best for Hats, Glasses, Bows, Badges, Props**:
  1. Generate each hat/eye/glasses asset **isolated** on a pure solid background using the **exact same art style, outline weight, and lighting direction** as the base character (pass `base-character.png` as style reference and explicitly say: *"Draw ONLY the standalone Santa hat matching this illustration's line weight and shading, centered on pure solid white background, no head, no face, no shadow"*).
  2. Remove the solid background to clean RGBA transparency.
  3. Run the bundled helper script to snap the part cleanly into the exact anchor box on the `1000×1000` master canvas AND auto-generate its zoomed `256×256` swatch thumbnail:
     ```bash
     python3 scripts/prepare_clipart_part.py align \
       raw_hat_santa.png \
       uploads/pixozy/my-char/hat-santa.png \
       --canvas 1000x1000 --anchor 270,130,460,225 --align bottom-center \
       --thumb uploads/pixozy/my-char/thumb-hat-santa.png --thumb-size 256
     ```
- **Method 2 (Reference-Locked Edit on Base + Region Mask Extraction) — Best for Tight-Fitting Hairstyles & Facial Expressions**:
  1. Feed `base-character.png` into an image-edit model with strict freeze instructions: *"Keep the exact head shape, pose, body, and lighting 100% identical. Only change the eyes to happy winking eyes."*
  2. Compute the pixel difference against `base-character.png` (inside the eyes/hair bounding mask), keep only the changed pixels + soft anti-aliased edge on a `1000×1000` transparent canvas, and generate the zoomed `256×256` `thumb_image` using:
     ```bash
     python3 scripts/prepare_clipart_part.py thumb \
       uploads/pixozy/my-char/eyes-wink.png \
       uploads/pixozy/my-char/thumb-eyes-wink.png --size 256 --bg "#f8f9fb"
     ```

### Step 4: Visually Smoke-Test Multi-Part Combinations Before Packing
Never ship modular cliparts blind! Composite at least 2–3 combinations with the bundled helper script and visually inspect the output PNGs:
```bash
python3 scripts/prepare_clipart_part.py composite \
  uploads/pixozy/my-char/base-cat.png \
  uploads/pixozy/my-char/eyes-wink.png \
  uploads/pixozy/my-char/hat-santa.png \
  --out ./check-combo-1.png --bg "#ffffff"
```
Verify:
- Eyes sit cleanly inside the face with zero floating gap or clipped cheeks.
- Hat brim hugs the top of the head naturally (no hover gap, no covering the eyes).
- Switching from Option 1 → Option 2 keeps identical scale and registration.
- Zoomed `thumb_image` swatches are clear and legible even at `48×48` mobile display size.
- Pack with `scripts/pack_pixozy_zip.py` and confirm **0 errors** from `scripts/validate_pixozy_zip.py`!
