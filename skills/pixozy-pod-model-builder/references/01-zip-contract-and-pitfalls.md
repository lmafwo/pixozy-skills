# 01 · Pixozy ZIP Contract & Critical Pitfalls

## 1. Required Archive Layout

Create a **standard unencrypted `.zip`** (DEFLATE or STORE). Pixozy's importer accepts unencrypted ZIPs directly — merchants leave the password field blank when uploading in **Pixozy Admin → Artworks → Import**.

```text
my-product.zip
└── uploads/
    ├── custom/
    │   └── export/
    │       └── info.txt               # Required UTF-8 JSON model manifest
    └── pixozy/
        ├── fonts/
        │   ├── primary-serif.otf      # Bundled TTF/OTF fonts (recommended)
        │   └── primary-sans.ttf
        └── <product-slug>/
            ├── cover.jpg              # 800x800 finished product thumbnail
            ├── transparent-800x800.png # 800x800 transparent base for imported_previews
            ├── mockup-bg.jpg          # Preview-only product mockup (renderToCanvas: false)
            ├── mask-frame.png         # Optional alpha mask (opaque white = visible)
            └── ...                    # Clipart, sample uploads, overlays
```

## 2. Top-Level `info.txt` JSON Skeleton

```json
{
  "name": "Product Name - Pixozy Model",
  "width": 1600,
  "high": 1600,
  "style": "PNG-RGB",
  "status": "normal",
  "preview_image": "/uploads/pixozy/my-product/cover.jpg",
  "font": [
    { "id": 501, "name": "My Serif", "url": "/uploads/pixozy/fonts/primary-serif.otf" }
  ],
  "resource": [],
  "additional_options": [],
  "clipart_categories": [],
  "resourceOther": [
    "/uploads/pixozy/my-product/cover.jpg",
    "/uploads/pixozy/my-product/transparent-800x800.png",
    "/uploads/pixozy/my-product/mockup-bg.jpg"
  ],
  "templates": [
    {
      "id": 1,
      "tid": 1,
      "name": "Default",
      "layers": []
    }
  ],
  "plan_config": {
    "title": "Default",
    "type": 1,
    "imported_previews": {
      "version": 1,
      "images": [
        {
          "key": "main_preview",
          "image_url": "/uploads/pixozy/my-product/transparent-800x800.png",
          "width": 800,
          "height": 800,
          "layers": [
            {
              "type": "print",
              "artwork_ref": "self",
              "visible": true,
              "opacity": 1,
              "rect": { "left": 0, "top": 0, "width": 800, "height": 800, "angle": 0 }
            }
          ]
        }
      ]
    }
  }
}
```

### Important Path Rule
- Use leading-slash relative paths like `"/uploads/pixozy/..."` in `info.txt` (matching the ZIP entry `uploads/pixozy/...`).
- List every image/mask/background asset in `resourceOther` so Pixozy's importer rewrites and uploads all assets cleanly.
- Supported resource extensions: `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.svg`, `.ttf`, `.otf`, `.woff`, `.woff2`.

---

## 3. Layer Stack Order (Z-Order)

Pixozy / Shoppaas layers follow **two coupled rules**:
1. Assign `index_layer` (and `index_preview`) **ascending from bottom to top**:
   - `index_layer: 1` = **bottommost** background mockup.
   - `index_layer: N` = **topmost** foreground text or optical sheen.
2. Store the `templates[0].layers` array in **top-to-bottom order** (index `0` has `index_layer: N`, last item has `index_layer: 1`).

```ts
// Build bottom-to-top, then assign index_layer and reverse:
layersBottomToTop.forEach((layer, idx) => {
  layer.index_layer = idx + 1;
  layer.index_preview = idx + 1;
});
const layersTopToBottom = [...layersBottomToTop].reverse();
```

---

## 4. `imported_previews` 1:1 Scaling Rule (Prevents 2× Zoom Bug!)

Pixozy Admin's **Finished Preview (`成品预览`)** computes zoom from the **actual natural pixel dimensions** of `imported_previews.images[i].image_url`:

```text
zoom = containerWidth / naturalWidth(image_url)
renderedPrintWidth = rect.width * zoom
```

**CRITICAL PITFALL**:
- If `image_url` is an `800×800` image, and `rect.width` is `1600`, Pixozy renders the artwork at **200% zoom** (cropping to only the top-left quarter)!
- If `image_url` is a finished mockup with a specific pose baked in, switching poses can leave ghost artifacts underneath.

**GOLD STANDARD SOLUTION**:
- Always bundle `transparent-800x800.png` (exact `800×800` transparent RGBA PNG).
- Set `imported_previews.images[0]`:
  - `image_url`: `"/uploads/pixozy/<slug>/transparent-800x800.png"`
  - `width: 800, height: 800`
  - `layers[0].rect`: `{ "left": 0, "top": 0, "width": 800, "height": 800, "angle": 0 }`
- Keep your `800×800` finished product photo (`cover.jpg`) in top-level `preview_image` for the library thumbnail.
- Regardless of whether the artwork canvas (`width × high`) is `1600×1600`, `2400×2400`, or `2835×2835`, `<use href="#artwork_..." />` scales the artwork `viewBox` cleanly into `800×800` at exact **1:1 full-frame fit**.

---

## 5. Preview vs Production Isolation

Always separate storefront presentation layers from factory-printable layers:

| Layer Role | `previewShow` | `renderToCanvas` | `renderToMirrorCanvas` |
| :--- | :---: | :---: | :---: |
| Car interior / desk / garment mockup background | `true` | `false` | `false` |
| Acrylic optical reflection sheen / smoked glass backing | `true` | `false` | `false` |
| Printable illustration / clipart / masked buyer upload | `true` | `true` | `true` |
| Printable text / curved text / calendar / vectors | `true` | `true` | `true` |
| Production-only cut guide or factory-only layer | `false` | `true` | `true` |

Where these flags live:
- On **image** layers: `property.individuation_image.{ previewShow, renderToCanvas, renderToMirrorCanvas }`
- On **text / paragraph** layers: `property.base_text.{ previewShow, renderToCanvas, renderToMirrorCanvas }` (or `property.base_paragraph`)
- On **neon** layers: `property.neon.renderToCanvas`

---

## 6. Pixozy Admin Image Layer Parity (Prevents Blank Canvas in Admin!)

Pixozy's Native V2 storefront falls back to `tools.src`, **but Pixozy Admin Editor (both center canvas and right-side `成品预览`) ONLY reads top-level `layer.url`**!

**CRITICAL PITFALL**:
- Writing `tools.src: "/uploads/..."` WITHOUT top-level `"url": "/uploads/..."` on static (`option: 0`) or buyer-upload (`option: 3`) image layers makes the entire artwork render as a **100% blank checkerboard** after importing into Pixozy Admin!
- Always author **both** top-level `url` AND `tools.src`, plus explicit `"scaleX": 1, "scaleY": 1`:

```json
{
  "id": 101,
  "layer_id": 101,
  "type": "image",
  "url": "/uploads/pixozy/my-product/mockup-bg.jpg",
  "tools": {
    "type": "image",
    "left": 0,
    "top": 0,
    "width": 1600,
    "height": 1600,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "src": "/uploads/pixozy/my-product/mockup-bg.jpg",
    "strokeWidth": 0
  }
}
```
> Both `validate_pixozy_zip.py` (raises `[ERROR]`) and `diagnose_and_fix_pixozy_zip.py --fix` (auto-syncs `layer.url` from `tools.src` and restores `scaleX/scaleY = 1`) enforce this contract.

---

## 7. Supported Layer Types (`layer.type`)

`text`, `paragraph`, `image`, `color`, `calendar`, `music`, `video`, `neon`, `scrabble`, `aiPreview`, `multiImage`, `option`, `product`.
