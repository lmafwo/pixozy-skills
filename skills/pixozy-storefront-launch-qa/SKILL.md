---
name: pixozy-storefront-launch-qa
metadata:
  version: "2.7.4"
  repository: "https://github.com/lmafwo/pixozy-skills"
description: >-
  Goal-driven end-to-end POD product launch (single or 10+ product batch with
  checkpoint resume), universal store CSV generation/validation, single-window
  Chrome admin import with strict tab reuse & auto-cleanup, Pixozy Tools design
  export, Pixozy Campaign (营销活动) print-area configuration, and competitor
  visual QA for Shopify, Shoplazza (店匠), and Shopline. Use whenever a merchant
  shares one or multiple reference/competitor product URLs to launch similar
  personalized products in their own store without stopping halfway, generate
  and validate a universal Shopify-compatible CSV, control Chrome to import and
  polish price/variants/copy/images in store admin without spawning duplicate
  windows/tabs, configure Pixozy Campaign mockups & print areas, or audit why a
  live preview differs from the reference (missing outer yellow/white border,
  blank mockup at Position 1, wrong detail-image order, custom text not
  showing, or undersized picture-in-picture preview).
---

# Pixozy Storefront Launch & Visual QA (`v2.7.4`)

Launch personalized POD products from a **reference product URL** to a **verified live storefront** across **Shopify, Shoplazza (店匠), and Shopline** — pairing seamlessly with **`pixozy-pod-model-builder`** and the **Pixozy Tools** Chrome extension.

> **Codex / Sandbox Zero-Friction Rules (避免反复弹权限、拒绝无谓卡顿)**:
> 1. **Workspace-Only File I/O**: Save ALL outputs inside the **current working directory** (`./product-import.csv`, `./translations-de.json`, `./model-de.zip`, `./.pixozy-feedback/`). NEVER write to `~/`, `/tmp`, or parent directories outside the workspace unless the user explicitly gives that path.
> 2. **24h-Cached Non-Blocking Update Check + Offline Validation**: At the start of a new task (at most **once per task**), run `python3 scripts/check_skill_update.py --quiet` (workspace-local `./.pixozy-update-check.json`, 24h TTL = 0 network calls when cached, 30m negative cache if offline/sandbox-blocked, always exits `0`, respects `PIXOZY_SKILLS_NO_UPDATE_CHECK=1`). If a newer version exists, show a 1-line update notice (`current → latest` + `npx skills add lmafwo/pixozy-skills`) and **continue immediately without blocking or auto-overwriting**. Keep all CSV/ZIP validation, fix, and localization scripts **100% offline** by default (NEVER run `--check-images`, `--check-remote-fonts`, `git pull`, or live exchange-rate lookups unless the user explicitly asks!). Only visit the exact reference URL and store admin URL provided by the user.
> 3. **Keep Scraped Prices As-Is (价格按抓取原值，不做汇率换算)**: NEVER convert currencies, NEVER look up FX rates, and NEVER pause to ask about exchange rates! Take the exact scraped numeric price from the reference page, strip currency symbols (`$`/`€`/`£`), format with ASCII decimal dot (`29.99`, NEVER `29,99`), set `Published = FALSE` (Draft), and proceed directly without stalling.
> 4. **Goal-Driven Autonomous Completion — NEVER Stop Halfway (以终态完成为目标，严禁半途交差)**:
>    - Drive straight through **Phase 1 → Phase 5.5** without pausing between phases or stopping at item 4 of a 10-product batch to ask *"should I continue the remaining 6?"*. Apply routine defaults directly (`Published = FALSE` in CSV, **all sales channels selected immediately after import via `管理销售渠道 → 全选`**, scraped prices, auto `--fix`, localized copy/SKU/Campaign title).
>    - **ONLY 5 valid stop conditions**: (1) login/2FA/CAPTCHA, (2) missing store URL or unapproved publish/delete/payment, (3) unrecoverable account/plugin/5xx failure, (4) same step failed after 3 distinct retries (`retry` → `switch` → auto-`blocked` & backfill!) OR Phase 5 QA failed after 2 closed-loop repair rounds, (5) user cancels. Wait cleanly through async imports/exports, auto-repair validator & QA defects, isolate per-item failures in batches so remaining items still finish, and persist progress + write-intent locks + Chrome `tab_ledger` via the **zero-dependency SQLite ledger `scripts/launch_batch.py`** (`./.pixozy-launch.db`, auto-deleted via `finish` once `COMPLETED`). Full protocol: [`references/06-autonomous-completion-and-checkpoint.md`](./references/06-autonomous-completion-and-checkpoint.md).
> 5. **Single-Window Chrome Tab Budget & Auto-Close (零新窗口、防重复开页、验完必关)**: Use ONLY native browser-tool calls (`list_pages` / `select_page` / `navigate` / `close_page` — NEVER AppleScript `osascript`, NEVER `open -a "Google Chrome"`, NEVER extra Playwright launches!). Follow the strict **`2 Anchor + 2 Temp Slot`** lifecycle below so Chrome RAM stays low and zero temporary product tabs remain after QA passes.
> 6. **10+ Product Batch Optimization (多品提效，单轮扛完 10 品)**: For `>= 2` products, harvest all reference URLs via **slim JS extraction** (never flood context with 50 KB full DOM trees!) while exporting Tools ZIPs on the single `REF_TAB` → merge ALL products into **ONE** contiguous `./batch-products-import.csv` (1 validation + 1 store upload instead of 10!) → batch-fix/localize all ZIPs in 1 shell pass → run Track 2 Campaign + QA + auto-close silently through `1..N`.

---

## Chrome Single-Window Tab & Memory Protocol (强制执行：不新开窗口、不重复开页、验完自动关)

Full rules & host MCP/Memory Saver setup: [`references/05-chrome-tab-lifecycle-and-memory.md`](./references/05-chrome-tab-lifecycle-and-memory.md). Every browser step MUST obey these 6 iron rules:

1. **Snapshot Baseline First**: Before opening any URL, run `list_pages` and record all pre-existing tabs into `scripts/launch_batch.py tabs baseline <tab_id> --url <url>` (read-only whitelist — **NEVER auto-close user baseline tabs**; persisted in workspace-local `./.pixozy-launch.db` to survive context compaction & session interrupts).
2. **`2 Anchor + 2 Temp Slot` Cap (并发封顶)**:
   - **Anchors (≤ 2, reuse in-place, never duplicate, keep at end)**: `STORE_ADMIN_TAB` (matched strictly by store host/handle — never cross-store!) + `PIXOZY_ADMIN_TAB` (`app.getpixozy.com` matched by `platform`/store; merged into `STORE_ADMIN_TAB` on Shopify embedded iframe). Confirm saved state before navigating in-place.
   - **Temp Slots (≤ 2, auto-close when done)**: `REF_TAB` (max 1 competitor URL) + `PREVIEW_TAB` (max 1 live storefront preview). When switching to a different product, swap **1-for-1** (close old temp tab → open next) to free heavy Canvas/SPA renderer memory!
3. **`List → Normalize → Dedup → Reuse` Before Opening**: Always call `list_pages` first. Strip **ONLY** tracking noise params (`utm_*`, `fbclid`, `gclid`, `ttclid`, `msclkid`, `st`, `spm`, `ref`, `shpxid`, `syclid`, `_pos`, `_sid`, `_ss`, trailing `/`, empty `#`) — **NEVER strip business/route params** (`adminUiPath`, `platform`, `variant`, `id`, `preview_theme_id`, `shop`, `page`, `tab`). Exact match → `select_page` immediately (never `new_page`); slow/timed-out pages → retry in-place (`reload` / `navigate`), NEVER `new_page`!
4. **Capture `target="_blank"` Popups**: Prefer reading preview button `href` into `PREVIEW_TAB`. If a click spawns a popup tab, immediately diff `list_pages` and register it as `task_owned` so it is closed after QA.
5. **Pre-Close Anti-Drift & Safety Guards**: NEVER close tabs by cached numeric indices (closing index `2` shifts `3 → 2`!). Always call fresh `list_pages`, verify target `URL + title` is `task_owned` (not `baseline_tabs`), verify `total_tabs >= 2` (never close the last tab in the window), and verify no active Pixozy Tools ZIP export / `.crdownload` is running before closing `REF_TAB`.
6. **Mandatory Auto-Close When Preview QA Passes (`预览检查无问题 → 必须关闭`)**: Once Phase 5 visual QA passes, **close BOTH `REF_TAB` AND `PREVIEW_TAB` plus ALL task-owned popups** (leaving `0` temporary product tabs open; put the clickable storefront preview URL in the final text report). Keep ONLY a single failing/blocking tab open if QA fails or pauses on login. Print the 1-line cleanup receipt at the end.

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
First call `list_pages` to capture `baseline_tabs` and check if the reference URL is already open (tracking-param normalized). Reuse the matching tab as `REF_TAB` — or open a single `REF_TAB` in the existing Chrome window (NEVER open a new Chrome window) — and write a concise **Visual & Merchandising Ledger**:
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
- Single-window Chrome tab lifecycle, `2+2` slot reuse, anti-index-drift guards & auto-cleanup: [`references/05-chrome-tab-lifecycle-and-memory.md`](./references/05-chrome-tab-lifecycle-and-memory.md)
- Goal-driven autonomous completion, 10+ product batch pipeline & SQLite `./.pixozy-launch.db` (`scripts/launch_batch.py`) checkpoint resume: [`references/06-autonomous-completion-and-checkpoint.md`](./references/06-autonomous-completion-and-checkpoint.md)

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
1. Reuse the single matching **`STORE_ADMIN_TAB`** for the target store host/handle (never open a 2nd admin tab for the same store, never hijack a different store's tab, and confirm unsaved changes are saved before navigating in-place). Never invent credentials; if the store admin requires login, pause and let the merchant sign in.
2. Import the validated CSV through the platform's standard Product Import UI.
3. **Immediately inspect the imported product(s) in Store Admin** and verify all **5 areas** (fix inline if the platform altered anything during import):
   - **Sales Channels — Select ALL (`管理销售渠道 → 全选`, MANDATORY)**: Universal Shopify CSV does **not** enable non-default sales channels (`Facebook`, `Google`, `TikTok`, `Instagram`, `Pinterest`, `Shop`, etc.). Right after import, **ALWAYS select ALL available sales channels** so ad catalogs/feeds sync properly:
     - **Single product**: Open **「管理销售渠道 / Manage sales channels / 销售渠道」** modal → click **「全选 / Select all」** (verify `selected == total` channels checked) → click **「完成 / Done」** → click **「保存 / Save」**.
     - **Batch import (`>= 2` products)**: Select all newly imported products in the Store Admin product list → run **Bulk Action (`批量操作 → 管理销售渠道 / 批量修改销售渠道 / Bulk include in sales channels`) → 「全选 / Select all」 → Save** in one pass (fall back to per-item modal only if the platform lacks bulk channel editing), then record `launch_batch.py csv done --sales-channels-all`.
   - **Media Gallery Order**: Confirm Position 1 is the finished hero showcase (NOT a blank preview base!) and detail/lifestyle/size images are in the exact intended order. Drag-reorder if needed.
   - **Variants & Pricing**: Confirm every variant's `Price`, `Compare-at Price`, `SKU`, and `Variant Image` match cleanly with no duplicate or missing variants.
   - **Title, Vendor & Description**: Confirm formatted HTML renders cleanly with no broken inline images and zero competitor names/links.
   - **Status**: Where the platform supports an independent Draft/Unlisted status alongside pre-checked sales channels, keep Draft until Phase 5 Visual QA passes; where selecting channels in the modal directly governs publication without a separate Draft state, still check ALL sales channels immediately in Phase 3 and proceed directly to Phase 4 & 5.

---

### Phase 4: Pixozy Tools Export & Campaign (`营销活动`) Configuration
1. **Design Model Preparation — Fix First, Then Localize (`123456` Encrypted ZIPs Supported Natively!)**:
   - Export the customization model ZIP via **Pixozy Tools Chrome extension** directly from the existing `REF_TAB` (default WinZip AES-256 password is **`123456`**; do **NOT** close `REF_TAB` until export finishes and no `.crdownload` remains!) or author/adapt one using `pixozy-pod-model-builder`.
   - **Step 4.1 — Run Diagnostics & Auto-Fix FIRST** (`diagnose_and_fix_pixozy_zip.py` writes `./<name>-fixed.zip` inside the current workspace by default and hides leaked controls like `Template` BEFORE localization so you never waste steps translating hidden fields!):
     ```bash
     python3 ../pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py ./tools-export.zip \
       --fix --out ./tools-export-fixed.zip
     ```
     Inspect its **`📋 导出兼容性与风险评估`** (`READY` / `NEEDS_REVIEW` / `BLOCKED`) to catch:
     - Extra leaked `Template` options (hidden-control slot mismatch) or exposed internal/variant-mapping fields (`Size (map theo variant)`, `Name Size (...)`) and duplicate visible buyer inputs
     - Broken `dependsOnLayerId` / option values or unwired color/visual options that fail to update the preview when switched
     - Overlapping text layers with identical conditions (text ghosting/doubling) or lost outer strokes (`strokeWidth: 0`)
     - Contradictory multi-variant `Size` default values across option layers (`Small` vs `Large`)
     - Full-canvas color/blanket image accidentally placed **above** editable `Custom Name` text (z-order occlusion!)
     - Editable text with `previewShow: false`, `opacity: 0`, off-canvas coordinates, or fragile third-party external fonts
     - Missing outer yellow/white border (`imageContourBorder` / `stroke`)
     - Picture-in-picture undersized `imported_previews` print rects
   - **Step 4.2 — Localize for Non-English / Minor-Language Stores (`de`, `fr`, `es`, `it`, `pt`, `nl`, `pl`, `ja`, `ko`, `ar`, `he`, etc.)**:
     Translate buyer-facing contents safely on `./tools-export-fixed.zip` using `localize_pixozy_zip.py` (automatically decrypts `123456`, extracts ONLY safe buyer labels/options/sample text across arbitrarily nested `clipartGroup` trees while protecting IDs/hidden internal layers/AI tokens, applies translations + optional `--replace-font`, re-compresses with Pixozy-compatible WinZip AES-256 `123456`, and runs `--target-locale` font glyph & label validation — also enable the store's language in **Pixozy Admin → Settings → Storefront Languages** for Pixozy's 14 built-in UI languages!):
     ```bash
     python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py extract ./tools-export-fixed.zip --target-locale de --prefill-builtin --out ./translations-de.json
     # Fill remaining empty translations in translations-de.json, then apply, re-compress & validate:
     python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py apply ./tools-export-fixed.zip --translations ./translations-de.json --target-locale de --out ./tools-export-de.zip
     ```
2. **Import into Pixozy Admin → Artworks (`定制模型`)** using the single matching **`PIXOZY_ADMIN_TAB`** (`app.getpixozy.com` matched by `platform`/store; merged with `STORE_ADMIN_TAB` on Shopify embedded iframe — never open a 2nd Pixozy tab!), verify both **Preview (`成品预览`)** and **Production (`生产稿`)** tabs, then save once before navigating in-place.
3. **Configure Pixozy Campaign (`营销活动`)**:
   - Bind the store product and map EVERY store variant (`Color` / `Size` / `Style`) cleanly.
   - **Carefully verify Print Area (`打印区域尺寸大小与位置`)**:
     - Check print area `width`, `height`, `left`, `top`, `angle`, and aspect ratio against the physical printable/embroidery zone on the mockup!
     - Confirm **Mode A vs Mode B** single-source backdrop rule (never double-nest a product mockup inside another product photo!).
     - Confirm switching variants (e.g., pink blanket → beige blanket, or sock color) keeps the custom text/embroidery visible, crisp, and accurately placed!

---

### Phase 5: Mandatory Visual QA vs Reference URL & Auto-Cleanup Gate (最终放行与自动清扫门禁)
Compare the **original reference product URL** and **your live storefront preview** by alternating between the **single `REF_TAB` and single `PREVIEW_TAB`** in the existing Chrome window (prefer reading the admin preview button's `href` into `PREVIEW_TAB`; if `target="_blank"` spawns a popup, register it immediately as `task_owned`; **NEVER open duplicate reference/preview tabs or a new Chrome window**!) and verify all **6 gates** (do NOT mark complete until all 6 pass!):

| # | Gate | What to Verify |
| :-: | :--- | :--- |
| 1 | **Gallery Order & All Sales Channels** | Position 1 is a finished personalized hero showcase (NOT a blank preview base); detail images follow logical order; **ALL store sales channels (`在线商店` + `Facebook` + `Google` + `TikTok` + etc.) are checked and saved**. |
| 2 | **Default Customization Visible** | Without touching any input, the default custom name/design is clearly rendered on the preview (never blank!). |
| 3 | **Framing & Print-Area Scale** | Preview fills 100% cleanly; NO undersized floating "picture-in-picture" box; print/embroidery size matches real product proportions. |
| 4 | **Effects & Border Fidelity** | Every item in the Phase 1 Visual Ledger (outer yellow/white border, `imageContourBorder`, text stroke, embroidery stitch texture, acrylic glow) matches the reference. |
| 5 | **Live Interactive Sync** | Editing the custom name, changing thread/font/color/style, and switching store variants updates the preview immediately with 0px drift and no covered text. |
| 6 | **Production Output Purity** | Pixozy Admin `生产稿` tab outputs pure print/embroidery artwork with zero background mockup or preview-only sheen, and matches each size variant's physical dimensions (plus front/back for double-sided items). |

#### Phase 5.5: Mandatory Post-QA Chrome Tab Auto-Cleanup (验收通过即关临时标签)
- **All 6 Gates PASSED (`预览检查无问题`)**: Call a fresh `list_pages`, verify each target URL/title is `task_owned` (NEVER in `baseline_tabs`) and `total_tabs >= 2`, then **`close_page` BOTH `REF_TAB` AND `PREVIEW_TAB` plus ALL task-owned popups** and run `launch_batch.py tabs close <id>` before `launch_batch.py mark <slug> completed` (the SQLite ledger refuses `completed` while any task-owned temp tab for that item is still open!). Put the clickable storefront preview URL in your text summary. For multi-product batches, run this cleanup after **every single completed product**, continue straight to the next product until `target/target` finish, and run `launch_batch.py finish` to emit the final report and delete `./.pixozy-launch.db`.
- **QA FAILED or Task BLOCKED**: First attempt up to **2 closed-loop repair rounds** (`launch_batch.py mark <slug> qa_failed --reason <desc>`) for fixable defects (gallery order, print area, model z-order/border). On the 3rd failure (or item-specific blocker), `launch_batch.py` automatically marks ONLY that item `blocked` and advances `next` to the next backfill candidate! Only on a global blocker (login/CAPTCHA) run `launch_batch.py global-block --reason <desc>`, close unneeded temp/retry tabs, and keep ONLY the single blocking tab open.
- **Cleanup Receipt (Required in Final Report)**: Always include:
  `Chrome 标签清理：本次新建/弹出 X 个临时标签，已自动关闭 Y 个（含竞品页与已通过验收的成品预览页），保留 Z 个（零误关原有标签）。`

> **Multi-Variant Matrix & No-Login Error Feedback Collection**: For multi-size/multi-color exports (e.g. Gossby Building Block Name Signs, Flexi Name Keychains, Couple Keychain Sets), run the **Size × Color × Text-Length (`A / EMMA / LUCAS / BENJAMIN`) Matrix QA** and **4-Stage Attribution Triage** in [`references/03-export-compatibility-and-bug-triage.md`](./references/03-export-compatibility-and-bug-triage.md). Whenever a raw export, import, CSV, or live preview defect needs to be reported (even if the merchant has **no GitHub account**), ask for confirmation and run `python3 ../pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py --zip <model.zip> [--csv <import.csv>] --category <cat> --source-platform <site> --target-platform <platform> --summary "<desc>" --submit-pixozy` to submit a **privacy-redacted report to Pixozy's official Feishu relay** (returning a receipt ID) + emit a **WeChat/Feishu support copy card** + local `--stats` log.

---

## Companion Tools & References

| File | What's Inside |
| :--- | :--- |
| [`references/01-universal-store-csv-contract.md`](./references/01-universal-store-csv-contract.md) | Universal Shopify-compatible CSV schema for Shopify, Shoplazza (店匠) & Shopline, copy/image optimization rules, gallery ordering, competitor leak checks |
| [`references/02-pixozy-tools-campaign-and-visual-qa.md`](./references/02-pixozy-tools-campaign-and-visual-qa.md) | Pixozy Tools Chrome export workflow, Campaign print-area sizing & Mode A/B anti-PiP rules, visual effects ledger, and 6-point visual QA + post-QA auto-cleanup checklist |
| [`references/03-export-compatibility-and-bug-triage.md`](./references/03-export-compatibility-and-bug-triage.md) | Export Compatibility Risk Gate, 3×3×4 Size×Color×Length Matrix QA, complex nested/character-slot & couple-set checklists, 4-stage attribution triage, and privacy-redacted Bug Report template |
| [`references/04-multilingual-localization-guide.md`](./references/04-multilingual-localization-guide.md) | Cross-language & minor-language launch playbook (`EN → DE/FR/ES/IT/PT/NL/PL/JA/KO/AR/HE`), Pixozy 14-language storefront packs, safe-vs-forbidden JSON translation table, bundled font diacritic checks, and metric/price rules |
| [`references/05-chrome-tab-lifecycle-and-memory.md`](./references/05-chrome-tab-lifecycle-and-memory.md) | Single-window Chrome tab lifecycle, `2 Anchor + 2 Temp` slot reuse, tracking-param-only URL normalization, anti-index-drift & `.crdownload` guards, auto-close `REF_TAB` + `PREVIEW_TAB` on QA pass, and host Codex MCP / Chrome Memory Saver setup |
| [`references/06-autonomous-completion-and-checkpoint.md`](./references/06-autonomous-completion-and-checkpoint.md) | Goal-driven autonomous completion (`COMPLETED` vs `BLOCKED_WITH_CHECKPOINT`), 5-blocker stop whitelist, 10+ product batch pipeline (single merged CSV + slim JS extraction + 1-shot ZIP batch), per-item failure isolation, SQLite batch ledger (`scripts/launch_batch.py`) & Codex CLI auto-resume loop |
| [`scripts/check_skill_update.py`](./scripts/check_skill_update.py) | Zero-dependency 24h-cached non-blocking release checker (`--quiet` for once-per-task session entry, `--force` for manual refresh; `curl` → `urllib` → `git ls-remote` fallback, strict SemVer validation) |
| [`scripts/launch_batch.py`](./scripts/launch_batch.py) | Zero-dependency SQLite single-writer batch state machine (`./.pixozy-launch.db`): atomic `BEGIN IMMEDIATE` write-intent locks (CSV/Artwork/Campaign), bulk/per-item `--sales-channels-all` tracking, 2-strike `retry→switch` & 3rd-strike auto-backfill, persisted Chrome `2+2` tab ledger + URL dedup + baseline guard, `report` & `finish` cleanup |
| [`scripts/validate_store_csv.py`](./scripts/validate_store_csv.py) | Zero-dependency CSV pre-flight validator (hero image Position 1 guard, blank-base leak detection, gallery sequence, variants/pricing, `--target-locale` translation/metric/comma-decimal checks, competitor leak scan, optional `--check-images`) |
| `../pixozy-pod-model-builder/` | Companion skill for building, diagnosing, and auto-fixing Pixozy customization model ZIPs |
