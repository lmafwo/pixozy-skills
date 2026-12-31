# 02 · Pixozy Tools Export, Campaign Print-Area Sizing & Live Visual QA

Most merchants using Pixozy have the **Pixozy Tools Chrome Extension (Pixozy 插件)** installed to export customization designs, import them into **Pixozy Admin**, and bind them to products in **Campaigns (`营销活动`)**.

This guide prevents the **4 highest-frequency real-world launch defects**:
1. Missing outer yellow/white border or craft effect vs reference URL.
2. Custom text (`Custom Name`) invisible on storefront preview.
3. Undersized "picture-in-picture" preview backdrop (small inner mockup pasted inside a larger photo).
4. Wrong detail-image order / blank preview base shown at Position 1.

---

## 1. Visual Effects & Border Fidelity Ledger (Prevents Missing Outer Yellow Border!)

Before importing or approving a design exported via **Pixozy Tools** (or generated with `pixozy-pod-model-builder`), verify every visual effect present on the reference URL:

| Reference Effect | Where It Lives in Pixozy | Common Miss to Check |
| :--- | :--- | :--- |
| **Outer yellow / white die-cut rim or sticker border** | `tools.imageContourBorder` (`algorithm: "teeinblue-alpha-v1"`, `size`, `color: "#ffd84d"`, `line: false`) OR dedicated border/frame PNG layer | Export dropped contour border or put border layer *behind* opaque background! |
| **Text outer stroke / block outline / 3D shadow** | `tools.strokeEnable: true` + `tools.stroke` + `tools.strokeWidth`, `tools.shadowEnabled` (`shadowColor`/`shadowX`/`shadowY`/`shadowBlur`), or `tools.effects` | `strokeEnable: true` omitted (importer silently drops stroke!), or `strokeWidth: 0` |
| **Embroidery stitch texture** | `tools.effects` (`embroidery` craft) + `tools.embroideryThreads` (14 swatches) | Left as flat plain text without embroidery texture/thread swatches |
| **Acrylic / LED edge glow** | `base_text.acrylicPreset` (`warmLed`, `coolLed`, `mountedWarmLed`, `noLight`) | Missing `backgroundEnabled: true` or wrong preset |
| **Shaped photo crop (heart / arch / polaroid)** | `customShape.uploadShapeUrl` or `tools.imageMask` | Mask missing from ZIP or white/transparent inverted |

---

## 2. Pixozy Tools Export → Pre-Import Diagnostics

After exporting a design ZIP using **Pixozy Tools** (or downloading from Pixozy Admin):
```bash
python3 ../pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py \
  ./exported-design.zip --fix --out ./exported-design-fixed.zip
```
Always inspect the diagnostic output for:
- **Hidden control type mismatches** (e.g., `Template` option layer with `hiddenControls: ["image"]` leaking onto buyer form → auto-fixed to `["option"]`).
- **Z-order occlusion warnings**: A full-canvas opaque image layer (like `Blanket Color` or `Sock Color` clipart) placed **ABOVE** an editable `text` layer (`Custom Name`) — this literally hides the buyer's name behind the blanket photo! Fix `index_layer` so the text/embroidery layer sits strictly **above** all base product color layers.
- **Invisible / off-canvas text warnings**: Check `previewShow: true`, `renderToCanvas: true`, `opacity > 0`, valid coordinates inside canvas, and non-broken font URLs.
- **Picture-in-picture warnings**: Check whether the artwork already embeds a full-canvas background mockup before configuring the Campaign mockup!

---

## 3. Campaign (`营销活动`) Print-Area Sizing & Anti-PiP Rules

When configuring **Pixozy Admin → Campaigns (`营销活动`) → Mockups / Print Area (`效果图与打印区域`)**, strictly obey the **Single-Source Backdrop Rule**:

### Mode A: Self-Contained Artwork Preview (Artwork Contains Full-Canvas Product Mockup)
- Use when the artwork itself switches full-frame product backgrounds (e.g., `Blanket Color` or `Car Visor` layers inside the artwork).
- **Campaign Mockup Configuration**:
  - Background image MUST be a clean 1:1 matching full-frame base (e.g., `transparent-800x800.png` or exact-size aligned canvas).
  - **Print Area `rect` MUST fill 100% of the mockup frame** (`left: 0, top: 0, width = mockupWidth, height = mockupHeight`, matching artwork aspect ratio `width / high`).
  - **NEVER shrink the print area to 50%–70% inside another lifestyle photo!** Doing so pastes a tiny mockup box inside a bigger photo ("picture-in-picture" bug).

### Mode B: Campaign Mockup Projection (Campaign Holds the Real Product Photo)
- Use when the Campaign holds clean blank lifestyle photos (e.g., blank fuzzy socks, blank mug, blank blanket) and projects only the buyer's embroidery/print artwork onto a localized region.
- **Artwork Requirement**: The artwork MUST have a **100% transparent background** (NO baked-in lifestyle photo or full-frame product image inside the artwork!).
- **Campaign Print Area (`打印区域尺寸大小`) Checklist**:
  1. Match the physical print/embroidery bounding box on the product photo (e.g., ankle embroidery cuff on the sock, corner embroidery zone on the bubble blanket).
  2. Match **aspect ratio** closely (`|artWidth/artHeight - rectWidth/rectHeight| <= 15%`) so text and icons never shrink tiny or distort.
  3. Match **rotation angle (`angle`)** to the physical surface tilt (e.g., tilted sock ankle or angled wooden sign).
  4. Verify across **EVERY variant mockup** (each color/size variant in Shopify / Shoplazza / Shopline must map to the right mockup & print area!).

---

## 4. The 6-Point Live Visual QA Gate & Post-QA Tab Cleanup (与原链接逐项对比，验完自动关标签)

After saving the Campaign and binding it to your Shopify / Shoplazza / Shopline product, alternate between the **existing `REF_TAB`** (original reference URL) and a **single `PREVIEW_TAB`** (live storefront preview) inside the same Chrome window — **do NOT spawn duplicate reference/preview tabs or a new Chrome window**! (Prefer reading the admin preview button's `href` into `PREVIEW_TAB`; if `target="_blank"` opens a popup, register it immediately as `task_owned` per [`05-chrome-tab-lifecycle-and-memory.md`](./05-chrome-tab-lifecycle-and-memory.md)):

1. **Gallery Order, Position 1 & All Sales Channels**:
   - Is `Position 1` a finished personalized hero showcase photo?
   - Are detail/lifestyle/size images in the planned order?
   - Is any blank preview base accidentally sitting at Position 1? (If yes → fix in Store Admin immediately!)
   - Are **ALL store sales channels** (`在线商店`, `Facebook`, `Google`, `TikTok`, etc.) checked and saved via `管理销售渠道 → 全选 → 完成 → 保存`? (If any channel was left unchecked after CSV import → fix in Store Admin immediately!)
2. **Initial Render — Default Text & Design Visible**:
   - On initial page load, is the default custom name/text/design visibly rendered on the preview?
   - If custom text is missing → check (a) text layer z-order above `Blanket/Sock Color` layer, (b) `previewShow: true`, (c) satisfied `condition`, (d) font loaded without 404/CORS error, (e) Campaign print area bound and inside viewport.
3. **Preview Scale & Print-Area Proportion**:
   - Does the preview fill the product image container cleanly at 100% with **zero "picture-in-picture" inner box**?
   - Does the printed/embroidered name size relative to the blanket/socks/sign match the reference product's real-world proportions?
4. **Visual Effects & Outer Border Fidelity**:
   - Compare directly against the reference URL: is the **outer yellow/white border**, **text stroke**, **embroidery stitch texture**, **bow/icon alignment**, and **acrylic/glass lighting** present and faithful?
5. **Interactive Buyer Controls & Variant Switching**:
   - Type a new name (e.g., `"AMELIA"` → `"CHRISTOPHER"` to test longer text fit/overflow!).
   - Click different thread colors, fonts, styles, and store variants (`Color` / `Size`).
   - Confirm preview updates immediately, no extra `Template` single-option field appears, and switching variants doesn't break text position or hide the name.
6. **Production Output Check (`生产稿`)**:
   - Open the artwork/order production preview in Pixozy Admin (`PIXOZY_ADMIN_TAB`) and confirm background lifestyle photos and preview-only sheens are **excluded**, leaving crisp transparent print/embroidery output ready for factory fulfillment.
7. **Post-QA Automatic Tab Cleanup (Phase 5.5)**:
   - **When all 6 points PASS (`预览检查无问题`)**: Re-query `list_pages` (never use stale numeric indices!), confirm `total_tabs >= 2` and no active `.crdownload` export, and **close BOTH `REF_TAB` AND `PREVIEW_TAB` plus every `task_owned` popup** (NEVER close pre-existing user `baseline_tabs`), leaving `0` temporary product tabs open while printing the clickable preview URL and the 1-line Chrome cleanup receipt in the final summary.
   - **When any point FAILS**: Keep ONLY the single failing `PREVIEW_TAB` open for inspection/repair and close unneeded temporary tabs.
