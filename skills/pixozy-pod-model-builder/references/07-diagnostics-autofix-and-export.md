# 07 · Model Diagnostics, Buyer Simulation, Auto-Fix & Admin Export Format

Pixozy Skills (`v1.3.0+`) acts as both a **POD Model Builder** and an **AI Diagnostics & Repair Assistant** for existing Pixozy customization ZIPs.

---

## 1. Supported ZIP Manifest Formats

Both `scripts/validate_pixozy_zip.py` and `scripts/diagnose_and_fix_pixozy_zip.py` automatically detect and support all three Pixozy manifest layouts:

| Format | Entry Path | Typical Source |
| :--- | :--- | :--- |
| **`pixozy_artwork_template_export`** | `artwork.json` (`{ type, version, artwork, pixozy: { schema } }`) | Exported directly from **Pixozy Admin → Artworks → Export** |
| **`shoppaas_info_txt`** | `uploads/custom/export/info.txt` | AI-generated or Shoppaas-compatible self-contained ZIPs with `/uploads/...` assets |
| **`canonical_pixozy_schema`** | `*.json` (`{ version: 1, mockup, printArea, layers }`) | Direct canonical Pixozy Artwork Schema JSON |

> Note: Admin-exported `artwork.json` files often store deduplicated CDN image URLs in `artwork.img_pool[]` and reference them by integer index (e.g. `"image_url": 407`). The validator checks every integer reference against `len(img_pool)` to prevent out-of-bounds broken images.

---

## 2. Hidden Control Slot Rules (Prevents Extra `Template` Options on Storefront!)

Every layer type only owns specific buyer control slots:

| Layer `type` | Valid `hiddenControls` / `controlGroups.slot` / `multiple_control.type` | Primary Buyer Slot |
| :--- | :--- | :---: |
| `option` | `"option"` | `"option"` |
| `product` | `"product"` | `"product"` |
| `image` | `"image"` | `"image"` |
| `color` | `"color"` | `"color"` |
| `text`, `paragraph`, `neon`, `calendar` | `"text"`, `"font"`, `"color"` | `"text"` |

### Common Failure Pattern: Hidden Control Type Mismatch
Legacy or migrated exports sometimes put `multiple_control: [{ "group_id": 900100, "type": "image", "visible": false }]` and `hiddenControls: ["image"]` onto an **`option`** layer (for example, an internal `Template` layer with a single `"Custom"` option).
- Because an `option` layer checks for `"option"` in `hiddenControls` (NOT `"image"`), `"Template"` leaks onto the storefront buyer form as a confusing mandatory single-choice field!
- **Never delete** an internal `Template` option layer blindly (downstream conditions or default bindings may depend on it). Instead, fix its hidden slot from `"image"` → `"option"` across **both** `artwork.templates[].layers[]` (`multiple_control` + `property.pixozy`) and `pixozy.schema.layers[]` (`hiddenControls` + `controlGroups`), while preserving `defaultOptionId`.

---

## 3. One-Command Diagnostics, Buyer Simulation & Non-Destructive Auto-Fix

### Step 1: Diagnose & Simulate the Storefront Buyer View
```bash
python3 scripts/diagnose_and_fix_pixozy_zip.py path/to/merchant-model.zip
```
This checks:
1. **ZIP & Manifest Structure**: `artwork.json` / `info.txt`, canvas dimensions, `img_pool` bounds, missing `/uploads/...` assets, case-insensitive ZIP path collisions, and `imported_previews` 1:1 scaling.
2. **Hidden Control Mismatches (`[ERROR]`)**: Flags any layer hiding the wrong control slot (e.g. `option` hiding `"image"`).
3. **Form Sanity (`[WARN]` / `[ERROR]`)**: Flags redundant visible single-option `option` layers (e.g. `Template: Custom` with no fee/toggle) and hidden required layers lacking a default value.
4. **Font Compatibility (`[WARN]` / `[ERROR]`)**: Validates bundled SFNT/TTC/WOFF/WOFF2 binaries, warns on external third-party CDN fonts (expiry/CORS risk), and with `--check-remote-fonts` sends HTTP `HEAD` checks to detect dead URLs.
5. **Production Consistency (`[WARN]` / `[ERROR]`)**: Catches customizable buyer layers accidentally marked `renderToCanvas: false` (visible in preview but missing in factory print).
6. **Buyer View Simulation**: Lists the exact always-visible fields, conditional fields (grouped cleanly by `controlGroups` and trigger dependencies), hidden internal layers, and any fields leaked by slot mismatches.

### Step 2: Non-Destructively Auto-Fix & Emit a New Import-Ready ZIP
```bash
python3 scripts/diagnose_and_fix_pixozy_zip.py path/to/merchant-model.zip \
  --fix --out path/to/merchant-model-fixed.zip
```
- **Preserves the original ZIP untouched** (refuses to overwrite in place).
- Preserves all other archive files, default option values (`defaultOptionId`), conditional rules, and production flags.
- Add `--hide-single-option` if you also want to hide redundant visible single-option `option` layers that have a valid `defaultOptionId` and no paid fee or toggle.
- Automatically re-validates and re-simulates the buyer form on the generated fixed ZIP.

---

## 4. Keeping Pixozy Skills Up to Date

Pixozy regularly ships new customization features and compatibility checks. Always check your local skill version when starting a major product build or diagnosing an unfamiliar export:

```bash
# Show installed version
python3 scripts/diagnose_and_fix_pixozy_zip.py --version

# Check GitHub for a newer release
python3 scripts/diagnose_and_fix_pixozy_zip.py --check-update
```

If a newer version is available, remind the merchant to update:
- **Skills CLI**: `npx skills add lmafwo/pixozy-skills`
- **Git clone**: `git pull` inside the `pixozy-skills` repository and re-copy `skills/pixozy-pod-model-builder/`
