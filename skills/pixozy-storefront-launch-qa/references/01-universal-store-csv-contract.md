# 01 · Universal Store Product CSV Contract (Shopify / Shoplazza 店匠 / Shopline)

Shopify's standard Product CSV format is the **universal SaaS independent-store import format** supported across **Shopify**, **Shoplazza (店匠)**, and **Shopline** (via their built-in "Import Shopify CSV" / Shopify 格式商品导入 tools).

---

## 1. Required & Recommended CSV Columns

Save as **UTF-8** (standard RFC 4180 CSV, comma-separated, double-quoted fields containing commas/newlines/HTML):

| Column | Required | Rules & Best Practices |
| :--- | :---: | :--- |
| `Handle` | Yes | Lowercase URL slug (`a-z`, `0-9`, `-`), consistent across all rows of the same product; never include competitor product IDs or brand names. |
| `Title` | First row | Clean SEO title (`<= 120` chars recommended); remove competitor brand names. |
| `Body (HTML)` | First row | Clean, original, conversion-focused HTML (hook + personalization steps + specs + care/shipping); zero competitor links, emails, or brand mentions. |
| `Vendor` | First row | Merchant's own store/brand name — **NEVER** a competitor's domain or brand! |
| `Type` / `Product Category` | Recommended | Clean category (e.g., `Personalized Blankets`, `Custom Home Decor`). |
| `Tags` | Recommended | Comma-separated discovery tags (no competitor brand tags). |
| `Published` | First row | `FALSE` (Draft) in CSV during upload (note: universal CSV cannot check external sales channels like `Facebook`/`Google`/`TikTok` — **Phase 3 Store Admin import MUST immediately check ALL sales channels via `管理销售渠道 → 全选 → 完成 → 保存`**). |
| `Option1 Name` / `Option1 Value` | Yes | E.g., `Size` / `50 x 60 in` or `Color` / `Pink`. Max 3 options (`Option1..3`); Option names must match Pixozy Campaign variant mapping cleanly. |
| `Variant SKU` | Recommended | Merchant's own clean SKU pattern (unique per variant). |
| `Variant Price` | Yes | **Keep the exact scraped price number from the reference product page — NO currency / exchange-rate conversion!** Strip currency symbols (`$`/`€`/`£`), use ASCII decimal dot (`> 0`, e.g., `42.99`, NEVER `42,99`). |
| `Variant Compare At Price` | Optional | Exact scraped compare-at price number (no FX conversion); if present, MUST be `>= Variant Price`. |
| `Image Src` | Gallery rows | Clean `https://` high-resolution image URLs (never local file paths, never low-res thumbnails like `_small` or `width=200`). |
| `Image Position` | Gallery rows | Strictly `1, 2, 3, ...` contiguous integers per product with **NO duplicates and NO gaps**. |
| `Image Alt Text` | Recommended | Descriptive SEO alt text (no competitor brand names). |
| `Variant Image` | Variant rows | Exact `https://` image matching that specific color/style variant (must also appear in the product's `Image Src` gallery on Shopify/Shoplazza). |

---

## 2. Gallery Image Ordering Rules (Prevents "Blank Mockup at Position 1"!)

A recurring AI launch mistake is putting a **blank preview base mockup** (no custom name/design, or a raw flat template) at `Image Position = 1`, or scrambling the detail images.

Follow this exact merchandising sequence:
1. **`Image Position = 1` (Hero Card — NON-NEGOTIABLE)**:
   - MUST be a **finished personalized hero lifestyle showcase** showing the completed custom product (e.g., finished embroidered blanket with sample name, finished building-block name sign with yellow rim).
   - **FORBIDDEN at Position 1**: blank mockups (`blank`, `mockup-bg`, `template`, `base`, `preview-base`), transparent canvases (`transparent-800x800`), raw flat cutouts, or plain size charts.
2. **`Image Position = 2` (Craft & Special-Effect Close-Up)**:
   - Zoomed detail highlighting the key selling point (e.g., 3D embroidery thread texture, outer yellow border & thickness, acrylic warm-LED glow, bow detail).
3. **`Image Position = 3..4` (Lifestyle / Gift / Scale Context)**:
   - Product in real use (on sofa, wearing socks, on desk/car visor) so buyers immediately feel scale and quality.
4. **`Image Position = 5..N` (Color / Style Matrix & Size Chart)**:
   - All available colors, thread/font options, and clean dimension/size chart.
5. **Where do Blank Preview Mockups go?**
   - Put them inside the **Pixozy Artwork ZIP** (`renderToCanvas: false, previewShow: true`) OR upload them directly inside **Pixozy Admin → Campaign → Mockup Configuration** — NEVER pollute `Image Position = 1` of the store CSV!

---

## 3. Platform-Specific Import Gotchas (Shopify vs Shoplazza 店匠 vs Shopline)

| Check | Shopify | Shoplazza (店匠) | Shopline |
| :--- | :--- | :--- | :--- |
| **Max Options** | 3 (`Option1..3`) | 3 (`Option1..3`) | 3 (`Option1..3`) |
| **Max Variants / Product** | 100 (classic CSV limit) | 100–250 (keep `<= 100` for universal safety) | Keep `<= 100` for universal safety |
| **Image URLs** | Must be public `https://` | Must be public `https://` (watch hotlink-protected CDNs!) | Must be public `https://` |
| **Gallery Order on Import** | Uses `Image Position` | Sometimes reorders when `Variant Image` is added first — **always verify & drag-reorder in Admin after import!** | Always verify gallery order in Admin after import! |
| **Encoding** | UTF-8 | UTF-8 (avoid broken smart quotes / unescaped HTML) | UTF-8 |
| **Sales Channels on CSV Import** | Defaults to Online Store only — open `Publishing / Sales channels → Manage → Select all → Done → Save` (or Bulk `Include in sales channels`) | Defaults to Online Store only — open `销售渠道 / 管理销售渠道 → 全选 → 完成 → 保存` (or list Bulk Action) | Defaults to `在线商店` only (leaves `Facebook` etc. unchecked!) — open `管理销售渠道 → 全选 → 完成 → 保存` (or list Bulk Action) |

---

## 4. Copywriting & Pricing Polish Checklist (After Chrome Import)

After importing the CSV into Store Admin via Chrome, open the product editor and check every item before moving to Pixozy Campaign configuration:
1. **Title**: Crisp, benefit-driven, zero competitor names or messy SKU suffixes.
2. **Price & Compare-At Price**: Margin checked; every variant has the right tier (e.g., larger blanket size priced higher than smaller size).
3. **Variant Names & Order**: Clean, consistent capitalization (`Pink`, `Beige`, `Blue` — not `pink_01`), matching what Pixozy Campaign expects.
4. **Description (`Body (HTML)`)**:
   - Clear opening emotional hook (gift occasion: anniversary, birthday, Valentine's Day, baby shower).
   - Bullet specs: material, craft (e.g., high-density embroidery / UV print / solid acrylic), dimensions, care instructions.
   - Short **"How to Personalize"** note matching the exact Pixozy fields.
   - Zero leaked competitor links, competitor brand names, or broken `<img>` tags.
5. **Gallery Media**: Confirm Position 1 is the finished hero photo and detail images are in exact logical order.
6. **Sales Channels — Select ALL (`管理销售渠道 → 全选`, MANDATORY)**:
   - CSV imports leave external channels (`Facebook`, `Google`, `TikTok`, `Instagram`, `Pinterest`, `Shop`, etc.) **unchecked** by default.
   - Open **「管理销售渠道 / Manage sales channels」** → click **「全选 / Select all」** (verify every listed channel is checked, e.g. `已选择 N 个` = total channels) → click **「完成 / Done」** → click **「保存 / Save」**.
   - For multi-product batches (`>= 2` products), select all newly imported rows in the Store Admin product list and apply **Bulk Action → Manage Sales Channels → Select all** in one step instead of opening each product one by one!
   - If the platform has an independent Draft status, keep Draft while pre-checking all channels until Phase 5 QA passes; if the platform ties channel selection directly to visibility, still check all channels immediately in Phase 3 per standard launch policy.
