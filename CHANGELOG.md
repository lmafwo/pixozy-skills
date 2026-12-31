# Changelog

All notable changes to `pixozy-skills` will be documented in this file.

## [2.7.4] - 2026-12-31

### Added & Improved (Mandatory Select-All Sales Channels + 24h-Cached Multi-Transport Version Checker)
- **Phase 3 Mandatory All-Sales-Channel Selection (`skills/pixozy-storefront-launch-qa/SKILL.md`, `references/01-universal-store-csv-contract.md`, `references/02-pixozy-tools-campaign-and-visual-qa.md`, `references/06-autonomous-completion-and-checkpoint.md`)**:
  - Universal Shopify-compatible CSV imports default to Online Store only and leave external ad/catalog channels (`Facebook`, `Google`, `TikTok`, `Instagram`, `Pinterest`, `Shop`, etc.) unchecked.
  - Added a pre-authorized Phase 3 rule across **Shopline, Shoplazza (店匠), and Shopify**:
    - **Single product**: Immediately open **「管理销售渠道 / Manage sales channels」** → **「全选 / Select all」** → **「完成 / Done」** → **「保存 / Save」**.
    - **Batch import (`>= 2` products)**: Immediately run **Bulk Action (`批量操作 → 管理销售渠道 / Bulk include in sales channels`) → 「全选 / Select all」 → Save** across the newly imported batch right after CSV upload.
  - Incorporated **All Sales Channels Selected (`全部销售渠道已勾选`)** into Phase 5 Gate 1 visual/listing QA.
- **SQLite Batch Ledger Tracking (`scripts/launch_batch.py`)**:
  - Added `--sales-channels-all` flag to `csv done` (idempotent even after an earlier `csv done`), a dedicated `csv channels-all` action, and `--sales-channels-all` on `mark <slug> ...`, while protecting un-harvested `pending` backfill candidates and later `add` items from being falsely marked; `report` surfaces `sales_channels_unchecked` & `sales_channels_unchecked_completed`.
- **24h-Cached, Multi-Transport, Non-Blocking Skill Version Checker (`scripts/check_skill_update.py` in both skills, `SKILL.md`, `validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`, `validate_store_csv.py`)**:
  - Replaces legacy bare-`urllib` checks (which hung on macOS proxies / SOCKS5 / IPv6 blackholes) with a unified zero-dependency checker using **`curl` → `urllib` → `git ls-remote --tags`** multi-transport fallback, GitHub `raw VERSION` → `tags API` fallback, strict `X.Y.Z` SemVer validation (rejecting captive-portal HTML), workspace-local `./.pixozy-update-check.json` **24h positive cache + 30m offline negative cache** (zero repeated sandbox permission prompts), symlink protection, `PIXOZY_SKILLS_NO_UPDATE_CHECK=1` opt-out, and `--quiet` once-per-task non-blocking session-entry checks.
  - Added `--check-update` to `validate_pixozy_zip.py` and fixed dual-concatenated JSON output when `--check-update --json` is combined with a ZIP/CSV file in `diagnose_and_fix_pixozy_zip.py` and `validate_store_csv.py`.
- **Regression Coverage & Version Sync**: Added `test_v274_sales_channels_select_all_protocol_and_ledger` and `test_v274_cached_update_check_and_json_integrity` in `tests/test_skill.py`, ignored `.pixozy-update-check.json` & `.pixozy-launch.db` in `.gitignore`, and bumped dual-skill version to `2.7.4`.

## [2.7.3] - 2026-12-29

### Added & Hardened (Tiered Photo-Count Upsell Blueprint: 6 Photos vs 12 Photos +$4.99 + Deep-Review Guardrails)
- **Tiered Multi-Photo Pricing Blueprint (`references/04-options-fees-conditions.md`, `SKILL.md`)**:
  - Documented the complete copy-ready **6 Photos (Base / +$X) vs 12 Photos (+$4.99)** pattern pairing a paid `option` layer (`base_option.priceOn: true` + `price.value`) with conditional `imageUpload` (`option: 3`) layers (`condition`, `clearOnHide: true`, `previewShow: false, renderToCanvas: true` placed in zero-overlap canvas margins for factory production, plus the 2-SKU/2-side alternative for dual-side 3D preview).
- **Production Print Collision, Paid Option & Condition Contract Parity (`validate_pixozy_zip.py`)**:
  - **Production Upload Overlap Detection**: Pairwise checks all `renderToCanvas=true` `imageUpload` (`option: 3`) layers and warns when non-mutually-exclusive uploads overlap by ≥20% on the production canvas (while exempting mutually exclusive single-select layout alternatives).
  - **Paid Option Fee Guardrails**: Rejects duplicate `id` entries in `base_option.price.value` (`[ERROR]`), rejects non-zero `category.apidata[].price` omitted from `base_option.price.value` when `priceOn: true` (`[ERROR]`, since Pixozy checkout reads fees only from `price.value`), warns when `priceOn` is disabled while non-zero option prices are configured, and warns when `price.value` diverges from `apidata[].price`.
  - **`condition.scope` / `action` / Self-Watch / `clearOnHide` Parity**: Mirrors `packages/pod-schema/src/artwork.ts` hard validation (`condition.scope: "control"` requires an `imageUpload` layer with `clearOnHide: true` → `[ERROR]`; `condition.scope` must be `"layer"|"control"`), validates `condition.layers.action` in `("show", "hide")` (`[ERROR]`), rejects self-referencing `watch_option == layer.id` (`[ERROR]`), warns on empty `desired_value: []`, validates boolean `imageUpload.clearOnHide`, and warns on ordinary conditional `imageUpload` layers omitting `clearOnHide: true`.
- **Auto-Fix Parity (`diagnose_and_fix_pixozy_zip.py --fix`)**:
  - Automatically sets `imageUpload.clearOnHide: true` on conditional / control-scoped `imageUpload` layers and synchronizes `base_option.price.value` with `category.apidata[].price` (populating missing entries, removing exact duplicates, aligning stale `apidata` display prices without guessing conflicting fees).
- **Regression Coverage & Version Sync**: Added comprehensive `v2.7.3` unit tests in `tests/test_skill.py` and bumped dual-skill version to `2.7.3`.

## [2.7.2] - 2026-12-28

### Fixed (Adversarial Review: AI Clipart Reference Exemption, Empty Static Image Catch, `cropAspectRatio`, `fixedTargetLayerIds` & Buyer Form Ordering)
- **Eliminate False-Positive Warning on AI Style Reference Clipart Layers (`validate_pixozy_zip.py`)**:
  - Clipart / clipartGroup layers bound as `aiProcessing.referenceLayerId` (e.g. Pieceify-style multi-style AI puzzle preview switchers with `previewShow: true, renderToCanvas: false`) are now exempted from the "buyer-customizable image layer excluded from production" warning so clean models validate `READY` (`0 errors, 0 warnings`).
- **Complete Image Source & `cropAspectRatio` Validation (`validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`)**:
  - Raises `[ERROR]` when a visible static image layer (`option: 0`, non-dynamic vector, not targeted by `ai_preview.outputLayerIds` or `multi_image.fixedTargetLayerIds`) omits **both** `layer.url` and `tools.src`.
  - Warns when `layer.url` is set without `tools.src` (and extends `diagnose_and_fix_pixozy_zip.py --fix` to sync `layer.url -> tools.src` and check `scaleX/scaleY` whenever either `url` or `src` is present).
  - Raises `[ERROR]` on non-positive or non-numeric `imageUpload.cropAspectRatio`.
- **`multiImage.fixedTargetLayerIds` Real-Engine Uniqueness & Static Target Guard (`validate_pixozy_zip.py`)**:
  - Rejects duplicate `fixedTargetLayerIds` claimed by multiple `multiImage` layers on the same template (matching `packages/pod-schema/src/artwork.ts`) and warns when targeting a non-static image layer (e.g. `option: 3` upload).
- **Buyer Form Simulation `index_preview` Ordering (`validate_pixozy_zip.py`)**:
  - `simulate_buyer_form()` now sorts visible buyer fields ascending by `index_preview` (matching Pixozy Admin `useFormItems.ts`), fixing reversed field listings when `index_preview` differs from z-order.
- **Docs & Regression Tests**: Documented the Pieceify multi-style AI puzzle blueprint + subject-isolation prompt rule in `references/03-images-ai-masks-borders.md`, added full `v2.7.2` regression coverage in `tests/test_skill.py`, and synced dual-skill version to `2.7.2`.

## [2.7.1] - 2026-12-28

### Fixed (Pixozy Admin Blank-Canvas Parity, Real-Time 3D Perspective Multi-Photo Preview & `multiImage` Caveat)
- **Block Blank Image Layers in Pixozy Admin (`validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`)**:
  - `validate_pixozy_zip.py` now raises `[ERROR]` when a static (`option: 0`) or buyer-upload (`option: 3`) image layer defines `tools.src` without top-level `layer.url` (Pixozy Admin canvas & right-side preview read `layer.url` only, causing blank checkerboard previews even when Native V2 storefront falls back to `tools.src`), warns when `tools.scaleX` / `tools.scaleY` are omitted or static `layer.url` diverges from `tools.src`, and rejects non-finite or zero `scaleX` / `scaleY`.
  - `diagnose_and_fix_pixozy_zip.py --fix` now automatically repairs broken image layers by copying `tools.src` → top-level `layer.url` and setting missing `tools.scaleX/scaleY` to `1`.
- **Real-Engine `tools.imagePerspective` Validation & Non-AI Multi-Photo Frame Blueprint (`validate_pixozy_zip.py`, `references/03-images-ai-masks-borders.md`)**:
  - Added exact parity checks matching `packages/pod-schema/src/image-perspective.ts`: validates `sourceAspectRatio` in `(0, 100]`, 4 finite normalized corners (`tl`, `tr`, `br`, `bl`) in `[-100, 100]`, strict convex quad cross-product sign consistency, mutual exclusion with `tools.imageContourBorder`, and `cropAspectRatio` alignment on `type: 2` crop uploads; tracks `"imagePerspective"` in compatibility components.
  - Documented the **1 Background + N Independent `imageUpload (option: 3)` + `tools.imagePerspective` + Optional Transparent Foreground Overlay** blueprint for instant non-AI multi-photo 3D frames (e.g. 6-photo Ferris Wheel).
- **`multiImage.fixedTargetLayerIds` Validation & Admin Live Preview Caveat**:
  - Validates `minCount <= maxCount` and `fixedTargetLayerIds` references (non-empty unique existing `image` layer IDs) and emits an explicit warning that `multiImage.fixedTargetLayerIds` does not live-preview inside Pixozy Admin right-side preview (recommending independent `imageUpload` + `imagePerspective` layers when live Admin + storefront preview is needed).
- **Examples, Docs & Tests**:
  - Added explicit `scaleX: 1, scaleY: 1` to `examples/minimal-calendar-polaroid-info.json`, updated `SKILL.md` (7 non-negotiable rules), `references/01-zip-contract-and-pitfalls.md`, `references/03-images-ai-masks-borders.md`, and bumped dual-skill version to `2.7.1`.

## [2.7.0] - 2026-12-27

### Added
- **Zero-Dependency SQLite Single-Writer Batch Launch Ledger (`skills/pixozy-storefront-launch-qa/scripts/launch_batch.py`)**:
  - **Atomic Write-Intent Locks (`BEGIN IMMEDIATE`)**: Prevents duplicate merged CSV uploads (`csv intent` / `done`), duplicate Pixozy Artwork imports (`artwork_importing` → resume `lookup_artwork`), and duplicate Campaign creations (`campaign_creating` → resume `lookup_campaign`) across retries, disconnects, or concurrent processes, while rejecting duplicate `handle` / `store_product_id` / `pixozy_artwork_id` / `pixozy_campaign_id` assignments (`ERR_DUPLICATE_ID`).
  - **2-Strike Path Switch & 3rd-Strike Automatic Backfill**: `mark <slug> stuck --reason ...` transitions `1st → retry`, `2nd → switch`, and `3rd → blocked` (resetting batch progress so the fresh backfill candidate never starts `stale: true`) and immediately advances `next` to the next queued candidate (e.g. 12 candidates with 2 blocked auto-completing `10/10`); `qa_failed` caps closed-loop repair at 2 rounds before isolating the item and continuing; `add` appends extra backfill URLs on `refill` with tracking-param URL deduplication.
  - **Code-Enforced Chrome `2 Anchor + 2 Temp Slot` Tab Ledger (`tabs baseline/open/close/list`)**: Persists user baseline tabs (`ERR_BASELINE_TAB` protection), enforces tracking-param-stripped URL deduplication (`ERR_DUPLICATE_TAB_URL`) and `1 store_admin + 1 pixozy_admin + 1 ref + 1 preview` caps (`ERR_TAB_SLOT_FULL`), blocks `mark <slug> completed` and `finish` while any task-owned temp/popup tab remains open (`ERR_TEMP_TABS_OPEN`), and auto-generates the exact 1-line Chinese cleanup receipt.
  - **Audit Trail, Structured Error Codes & Auto-Cleanup**: Appends every state transition to an `events` SQLite table, emits structured non-sensitive stderr error codes, outputs full delivery summaries via `report`, and cleans up workspace-local `./.pixozy-launch.db` via `finish`.
- **Updated Launch Protocol Docs**: Upgraded `skills/pixozy-storefront-launch-qa/SKILL.md`, `references/05-chrome-tab-lifecycle-and-memory.md`, `references/06-autonomous-completion-and-checkpoint.md`, `README.md`, and dual-skill `VERSION` to `2.7.0`.

## [2.6.2] - 2026-12-25

### Fixed (`aiPreview` + `canvasImage` Contract Parity & Prompt `{Token}` Localization Sync)
- **Preserve `aiPreview` `{LayerLabel}` Prompt Bindings During Translation (`localize_pixozy_zip.py`)**:
  - Translating visible buyer labels (e.g. `Enter Name` → `Namen eingeben`) now automatically synchronizes matching `{OldLabel}` → `{NewLabel}` tokens inside `property.ai_preview.prompt`, `property.pixozy.config.aiPreview.prompt`, and `pixozy.schema.layers[].config.aiPreview.prompt` (while preserving numeric IDs like `{401}`, `[底图]`, `{当前上传图片}`, and English AI prompt prose).
  - `extract` and `apply` now also cover `ai_preview.title`, `ai_preview.remark`, `config.aiPreview.remark`, `multi_image.text`, and `multi_image.remark` across `info.txt`, Admin `artwork.json`, and standalone canonical schemas.
- **Full Real-Engine `aiPreview` / `canvasImage` / `textDepth` Validation & False-Positive Fix (`validate_pixozy_zip.py`)**:
  - Eliminated the false-positive `previewShow=false` warning (and z-order occlusion false positive) on editable text layers that exist solely as AI prompt inputs (`{LayerLabel}`, `promptInputs`, or `canvasImage.hideLayerIds`) with `previewShow: false` / `renderToCanvas: false`, matching Pixozy's official AI Preview setup rule.
  - Added real-engine checks for `ai_preview.baseImage` (required when `referenceInputs` is absent), `ai_preview.prompt` non-empty & `{token}` resolution against visible non-hidden buyer controls (`aiPreviewPrompt.ts` parity), `ai_preview.canvasImage` (`fit`, `alignment 0..8`, 4 visibility booleans, `hideLayerIds` target types, `tools.width`/`height` in `1..32768`, single `aiPreview` per template, mutual exclusion with `outputLayerIds`, and `allowPurchaseWithoutPreview` printable fallback), `ai_preview.outputLayerIds`, and `base_text.textDepth` bounds & incompatibilities (`text-depth.ts` parity).
  - Included `aiPreview` (`ai_preview.title`) in `--target-locale` untranslated English buyer-label auditing and tracked `canvasImage.renderToCanvas` accurately in production layer detection.
- **Reference Documentation Alignment**:
  - Expanded `references/03-images-ai-masks-borders.md` Section 5 with **5A (`ai_preview.canvasImage` for welded die-cut metal/wood signs)** alongside **5B (`referenceInputs` multi-reference modal)**.
  - Added **5A (`base_text.textDepth` 3D extruded metallic/gloss/matte text)** and replaced the remaining legacy `defaultText` snippet with `text` + `individuation_text.inputType: 1` in `references/02-text-acrylic-materials.md`.

## [2.6.1] - 2026-12-25

### Fixed (Real-Engine Deep Code Review Against Pixozy Importer & Admin UI)
- **Block Missing `individuation_text.inputType` (P0 Admin No-Input-Box Bug)**:
  - `validate_pixozy_zip.py` now raises `[ERROR]` when an editable `text` layer defines `property.individuation_text` without an integer `inputType` in `1..5` (matching Pixozy Admin `TextLayerForm.ts`, where missing `inputType` returns `null` and renders no text input box at all), and warns if `individuation_text` is omitted completely.
  - `diagnose_and_fix_pixozy_zip.py --fix` now automatically repairs missing `inputType` (`-> 1`, `inputParse -> 1`), migrates non-standard `maxLen`/`maxLength`/`minLength` to Pixozy's real `inputLimit`/`inputMinLength`, syncs `base_text.defaultText -> base_text.text`, and sets `tools.strokeEnable: true` when `stroke` + `strokeWidth > 0` are authored.
- **Complete Buyer-Text & 2D Resource Localization (`localize_pixozy_zip.py`, `validate_pixozy_zip.py`)**:
  - `extract` and `apply` now include `base_text.text` / `base_paragraph.text` (preventing Pixozy's importer from reverting translated `tools.text` back to English), `imageUpload.title`, `imageUpload.uploadRemark`, `individuation_text.remark` / `toggleTitle`, `individuation_image.toggleTitle`, `clipart.placeholder`, `clipartGroup.placeholder`, `calendar.title` / `toggleTitle`, and nested 2D `resource: [[{ category, list }]]` clipart trees.
  - `validate_pixozy_zip.py --target-locale` now also audits `imageUpload.title` and `calendar.title` for untranslated English labels.
- **Real-Engine Importer Contract Checks (`validate_pixozy_zip.py`)**:
  - Added warnings for `maxLen`/`maxLength`/`minLength` without `inputLimit`/`inputMinLength`, `base_text.defaultText` without `base_text.text`, ordinary text `stroke` + `strokeWidth > 0` without `tools.strokeEnable: true`, and non-empty `imageEffectSet.imageEffects` without matching `imageEffectList` metadata.
- **Examples & Reference Docs Alignment**:
  - Fixed all 3 official examples (`minimal-acrylic-nightlight-info.json`, `minimal-calendar-polaroid-info.json`, `modular-character-clipart-ai-info.json`) to include valid `base_text.text`/`option: 1` and `individuation_text.inputType: 1`/`inputLimit`/`inputMinLength`.
  - Updated `references/02-text-acrylic-materials.md`, `references/03-images-ai-masks-borders.md` (promoting standard `aiProcessing` + `{当前上传图片}` + `imageEffectSet` as Pattern A default), `references/02-pixozy-tools-campaign-and-visual-qa.md` (`tools.strokeEnable: true` and `tools.shadowEnabled`), and `references/04-multilingual-localization-guide.md`.

## [2.6.0] - 2026-12-25

### Added
- **Goal-Driven Autonomous Completion, 10+ Product Batch Pipeline & Checkpoint Resume (`skills/pixozy-storefront-launch-qa/references/06-autonomous-completion-and-checkpoint.md` & `SKILL.md`)**:
  - **Two Valid End States Only (`COMPLETED` vs `BLOCKED_WITH_CHECKPOINT`)**: Prohibits mid-pipeline handoffs and self-throttling stops (such as pausing at product 4 of 10 to ask whether to continue), enforcing a strict 5-blocker stop whitelist (auth/CAPTCHA, missing store URL or unapproved publish/delete/payment, unrecoverable account/plugin/5xx error, bounded retry/repair cap exhausted, user cancel) with automatic closed-loop QA repair (max 2 rounds).
  - **High-Throughput 10+ Product Batch Pipeline**: Switches `>= 2` product launches to slim JS DOM extraction (avoiding 50 KB full DOM trees), **single merged multi-product CSV** upload (1 import instead of 10), 1-shot batch ZIP fix/localization, and silent per-item Track 2 bind → QA → auto-close queue with **per-item failure isolation**.
  - **Unified Workspace Checkpoint (`./.pixozy-launch-state.json`) & Codex CLI Auto-Resume**: Merges batch queue progress, idempotent handle/artwork/campaign IDs, and Chrome `tab_ledger` into one workspace-local state file (zero outside-workspace prompts; auto-deleted upon batch completion) plus a Codex CLI auto-resume loop template.

### Fixed (v2.5.0 Deep Code Review & Adversarial Stress Self-Test)
- **Preserve Multi-Line `Body (HTML)` Newlines in CSV Validator (`skills/pixozy-storefront-launch-qa/scripts/validate_store_csv.py`)**: Replaced `csv.DictReader(text.splitlines())` with `csv.DictReader(io.StringIO(text, newline=""))` so multi-line quoted HTML descriptions preserve word boundaries (fixing false negatives on leaked competitor brand names and untranslated English phrases split across lines).
- **Detect Non-Contiguous / Interleaved `Handle` Rows in Batch CSVs (`validate_store_csv.py`)**: Flags interleaved product handles (`prod-1 → prod-2 → prod-1`) as `[ERROR]` before Shopify/Shoplazza/Shopline import splits or rejects them.
- **Workspace-Local Default `--out` Paths for Codex Sandbox (`diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`)**: Changed default `--out` targets from `<input_dir>/...` (which wrote outside the workspace into `~/Downloads/` and triggered Codex permission prompts) to `Path.cwd() / ...`.
- **Graceful Exit on Corrupt/Missing/Bad-Password/Self-Overwrite ZIPs (`diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`)**: Wrapped ZIP opening/fixing in structured error handling returning clean stderr/JSON errors and `exit 2` instead of crashing batch loops with raw Python tracebacks.
- **Arbitrary-Depth Nested `clipartGroup` Tree Expansion & `pixozy.name` Extraction (`localize_pixozy_zip.py`)**: Replaced single-level parent-child expansion with cycle-safe iterative `_expand_clipart_category_ids()` across both `extract` and `apply` so 3+ level nested clipart categories and choices are fully localized, and added `pixozy.name` extraction.
- **Phase 4 Fix-Before-Localize Order (`skills/pixozy-storefront-launch-qa/SKILL.md`)**: Reordered Phase 4 to run `diagnose_and_fix_pixozy_zip.py --fix` before `localize_pixozy_zip.py` so leaked hidden controls (`Template`) are hidden before translation.

## [2.5.0] - 2026-12-25

### Added
- **Chrome Single-Window Tab Lifecycle, Reuse & Memory Hygiene Protocol (`skills/pixozy-storefront-launch-qa/references/05-chrome-tab-lifecycle-and-memory.md` & `SKILL.md`)**:
  - **Zero New Windows / Zero Ad-Hoc Browser Launches**: Prohibits `open -a "Google Chrome"`, extra Playwright/Puppeteer launches, timeout retries via `new_page`, and OS AppleScript (`osascript`) so Codex stays zero-prompt and cross-platform.
  - **`2 Anchor + 2 Temp Slot` Cap**: Separates reusable logged-in anchors (`STORE_ADMIN_TAB` matched by store host/handle + `PIXOZY_ADMIN_TAB` matched by `platform`/store, merged on Shopify embedded iframe) from temporary high-memory POD slots (`REF_TAB` + `PREVIEW_TAB`, max 1 each, swapped 1-for-1 across batch products to release Canvas/SPA renderer memory).
  - **Tracking-Param-Only URL Normalization & Reuse Gate**: Strips only noise params (`utm_*`, `fbclid`, `gclid`, `ttclid`, `msclkid`, `st`, `spm`, `ref`, `shpxid`, `syclid`, `_pos`, `_sid`, `_ss`, trailing `/`, empty `#`) while strictly preserving routing/business params (`adminUiPath`, `platform`, `variant`, `id`, `preview_theme_id`, `shop`, `page`, `tab`).
  - **5 Pre-Close Safety Guards**: Baseline user-tab whitelist protection (`baseline_tabs`, persisted to workspace-local `./.pixozy-tab-ledger.json` for batches `>= 2` to survive context compaction), fresh `list_pages` anti-index-drift URL/title verification before every `close_page`, `total_tabs >= 2` window-preservation guard, active Pixozy Tools `.crdownload` export guard, and admin dirty-form save guard.
  - **Phase 5.5 Mandatory Post-QA Auto-Cleanup**: Once visual QA passes (`预览检查无问题`), automatically closes **BOTH `REF_TAB` AND `PREVIEW_TAB` plus all `target="_blank"` task popups** (leaving `0` temporary product tabs open while outputting the clickable preview URL and a 1-line cleanup receipt); on QA failure/block, keeps only the 1 failing/blocking tab open.
  - **Host Environment Setup Guide**: Documents single-MCP attachment (`--browserUrl` / `--autoConnect`) to prevent new Chrome windows and Chrome `Memory Saver` whitelisting for `app.getpixozy.com` & store admins.

### Fixed
- Replaced `"open both ... side-by-side"` wording in `pixozy-storefront-launch-qa/SKILL.md` and `references/02-pixozy-tools-campaign-and-visual-qa.md` with single-window alternating `REF_TAB` ↔ `PREVIEW_TAB` verification so agents do not spawn redundant tabs.
- Localize static text and paragraph defaults and embedded option names. Skip invisible standalone schema layers and protect machine choices and numeric values during apply.
- Reject translations that introduce new placeholders even when the source has none.

## [2.4.0] - 2026-12-24

### Added
- **Zero-Dependency `123456` WinZip AES-256 Pixozy Tools ZIP I/O (`skills/pixozy-pod-model-builder/scripts/pixozy_zip_io.py`)**:
  - Full WinZip AE-1/AE-2 (AES-128/192/256, `method=99`, extra `0x9901`, `PBKDF2-HMAC-SHA1(1000)` + little-endian CTR + `HMAC-SHA1-80`) decryption and AE-2 AES-256 re-compression (fast `openssl` AES-ECB when available + pure-Python FIPS-197 fallback; zero external `pip` packages).
  - Wired `--password` (default `123456`) and `--encrypt-password auto|none|<pwd>` into `validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`, and `pack_pixozy_zip.py`.
  - Explicitly rejects unsupported legacy ZipCrypto (`flags & 1 && method != 99`) and streaming data descriptors (`flags & 8`) to match Pixozy Admin's `readArtworkZipFile` importer.
- **Safe Tools/Admin Model ZIP Localization Tool (`skills/pixozy-pod-model-builder/scripts/localize_pixozy_zip.py`)**:
  - `extract`: Decrypts `123456` Tools ZIPs (or unencrypted ZIPs / Admin `artwork.json`) and extracts ONLY safe buyer-facing strings (model name, visible layer labels/hints, visible option/clipart display names, editable canvas default text) with optional `--prefill-builtin` POD starter glossary across 11 languages, while protecting IDs, engine enums, hidden internal variant-mapping layers, AI prompts & `{当前上传图片}` tokens, and `/uploads/...` paths.
  - `apply`: Atomically syncs translations across `artwork`, `property.pixozy`, `pixozy.schema`, and string-matched `condition.rules[].values`, validates `{placeholder}` preservation, supports `--replace-font` to swap missing-glyph fonts, re-compresses with Pixozy-compatible `123456` WinZip AES-256 (`--encrypt-password auto`), and auto-runs `validate_zip(..., target_locale=...)`.

### Fixed (v2.4.0 Deep Review & Codex Sandbox Zero-Friction Hardening)
- **Zero-Prompt Codex Sandbox Hardening**:
  - Wrapped `openssl` subprocess in `pixozy_zip_io.py` with `try/except OSError` so restricted sandboxes seamlessly fall back to pure-Python FIPS-197 AES without crashing or prompting.
  - Changed `collect_pixozy_feedback.py` default output directory from `~/.pixozy-skills/feedback` to workspace-local `./.pixozy-feedback` (eliminating outside-workspace directory permission prompts).
  - Removed routine unsolicited network flags (`--check-update`, `--check-images`, `--check-remote-fonts`) from default `SKILL.md` workflows so local runs are 100% offline unless explicitly requested.
- **Clear 2-Track Launch Boundary & Exact Scraped-Price Rule**:
  - Added an explicit **Track 1 (Store CSV from Reference Web Page) vs Track 2 (Pixozy Tools Model ZIP `123456`)** boundary table in `pixozy-storefront-launch-qa/SKILL.md` so agents never confuse Pixozy Tools with store product CSV generation.
  - Standardized pricing rule: **keep exact scraped numeric prices as-is without currency/exchange-rate conversion** (ASCII dot decimal, `Published = FALSE` Draft) — eliminating FX lookups and confirmation stalls.
- **Machine-Slug Filtering, Static Canvas Text & Schema Sync in `localize_pixozy_zip.py`**:
  - Automatically skips machine-generated layer/swatch slugs (`ver-1-skin-1`, `Skin-tone-1`, `From_selection-001`, `Layer_3-002`) and numeric/symbol-only strings while preserving human hyphenated options (`Pack-2`, `Gift-Box-1`, `Style-1`).
  - Extracts and translates rendered static canvas text layers (`individuation_text.option == 0`, e.g. plaque headlines like `BEST MOM EVER` / `DRIVE SAFE`) as `canvas_static_text` without touching internal layer titles.
  - Synchronizes `property.pixozy.config.text.defaultValue` and `pixozy.schema.layers[].config.text.defaultValue` alongside `tools.text` and `individuation_text.defaultValue` on Admin-exported `artwork.json` ZIPs.

## [2.3.0] - 2026-12-24

### Added
- **Cross-Language & Minor-Language Localization Playbook (`skills/pixozy-storefront-launch-qa/references/04-multilingual-localization-guide.md`)**:
  - End-to-end guide for adapting English reference products (Gossby, Duckbe, Macorner, etc.) to non-English/minor-language stores (**German `de`, French `fr`, Spanish `es`, Italian `it`, Portuguese `pt`, Dutch `nl`, Polish `pl`, Japanese `ja`, Korean `ko`, `zh-CN`/`zh-TW`, Arabic `ar` RTL, Hebrew `he` RTL**), aligned with Pixozy's 14 native storefront language packs (`Settings → Storefront Languages`).
  - Safe-vs-Forbidden translation matrix for Pixozy model JSON (translate buyer labels/options/sample text; NEVER touch IDs, engine enums, ASCII asset paths, or `{当前上传图片}` AI tokens), +25–35% European text-expansion layout buffer, and locale-specific storefront QA test strings (`MÜLLER`, `STRAẞE`, `CHLOÉ`, `MICHAŁ`, etc.).
- **Automated `--target-locale` Localization Audits in Both Validators**:
  - `skills/pixozy-pod-model-builder/scripts/validate_pixozy_zip.py` & `diagnose_and_fix_pixozy_zip.py`: Added zero-dependency binary **SFNT/WOFF `cmap` (Format 4 + Format 12) Unicode glyph coverage checker** (`check_font_locale_glyphs`) to catch bundled TTF/OTF/WOFF fonts missing required target-locale diacritics/scripts (e.g. `ÄÖÜäöüß` for `de`, `ąćęłńóśźż` for `pl`) BEFORE merchants hit `□□` tofu boxes, plus untranslated English buyer-label/option checks and compatibility risk counters (`missing_locale_glyphs`, `untranslated_buyer_labels`).
  - `skills/pixozy-storefront-launch-qa/scripts/validate_store_csv.py`: Added `--target-locale` checks for untranslated English copy/option names/option values, imperial-only inches without metric `cm` on EU/JP/CN markets, and explicit error diagnostics for European comma-decimal prices (`29,99` → must use `29.99` in CSV).

### Fixed (v2.3.0 Deep Review Hardening)
- Audited all buyer-rendered label fields (`individuation_text.title`, `base_option.text`, `clipart.title`, `pixozy.schema.layers[].label`, etc.) in addition to `layer.title`, plus added `--target-locale` support and full `risk_counts` keys to standalone `canonical_pixozy_schema` exports.
- Excluded legitimate native European cognates (`Beige`, `Orange`, DE/NL `Gold`/`Pink`, FR/DE/NL `Style`/`Type`) from English-leftover false positives across both CSV and ZIP validators.
- Added language-name alias normalization (`german`/`deutsch` → `de`, `french`/`français` → `fr`, `japanese`/`日本語` → `ja`, etc.) and explicit warnings on unrecognized `--target-locale` values so checks never silently skip.

## [2.2.0] - 2026-12-23

### Added
- **No-GitHub-Account Pixozy Official Feedback Relay & Native Feishu Bot Support (`scripts/collect_pixozy_feedback.py`)**:
  - Added `--submit-pixozy` to submit privacy-redacted feedback JSON directly to Pixozy's public relay (`https://app.getpixozy.com/api/public/skills-feedback`, overridable via `PIXOZY_FEEDBACK_ENDPOINT`), forwarding formatted cards to Pixozy's Feishu engineering group and returning a receipt ID (`FB-YYYYMMDD-XXXXXX`) with zero GitHub account required.
  - Added native **Feishu Bot interactive card formatting** (`build_feishu_card_payload`, auto-detected for `open.feishu.cn` / `open.larksuite.com` webhook URLs + `--webhook-format auto|feishu|raw`), Feishu JSON response error-code verification (`code != 0`), and optional `PIXOZY_FEISHU_SECRET` HMAC-SHA256 signing.
  - Added compact **8-line WeChat / Feishu customer-support copy card** (`support-copy-card.txt` + CLI printout) so merchants without GitHub can copy-paste anonymized diagnostics directly to customer support.

## [2.1.0] - 2026-12-23

### Added
- **Gossby / Third-Party Export Defect Detectors in `skills/pixozy-pod-model-builder/scripts/validate_pixozy_zip.py`**:
  - **Bug 1 (Internal Control Leaks & Duplicate Buyer Inputs)**: Flags visible internal/variant-mapping control layers (e.g. `Size (map theo variant)`, `Name Size (Red/Blue/Pink/white)`) and duplicate visible unconditional buyer inputs on the same template.
  - **Bug 2 (Broken Color/Condition Switching)**: Validates canonical `pixozy.schema.layers[].condition` `dependsOnLayerId` targets and option values, and flags visible multi-choice visual/color option layers not referenced by any condition, color link, or selection binding.
  - **Bug 3 (Text Ghosting & Lost Outer Stroke)**: Detects overlapping visible text layers sharing an identical condition signature (or both unconditional with the same source/title) that cause doubled/ghosted text rendering, and warns when `stroke` color is set with `strokeWidth <= 0`.
  - **Bug 4 (Multi-Variant Size Default Mismatch)**: Flags contradictory default sizes across multiple size-option layers on the same template (e.g. `Size (map theo variant)` defaulting to `Large` while `Name Size (white)` defaults to `Small`).
  - **Structured Export Compatibility & Risk Summary (`summary["compatibility"]`)**: Computes `status` (`READY` / `NEEDS_REVIEW` / `BLOCKED`), `production_ready`, `detected_components`, and `risk_counts`; rendered directly in `scripts/diagnose_and_fix_pixozy_zip.py` reports.
- **Matrix Regression QA & 4-Stage Bug Triage Playbook (`skills/pixozy-storefront-launch-qa/references/03-export-compatibility-and-bug-triage.md`)**:
  - Adds the **3×3×4 Size × Color × Text-Length (`A / EMMA / LUCAS / BENJAMIN`) Matrix Regression Protocol** and 8 acceptance criteria.
  - Adds **Complex Export Checklists** for 3+ level nested conditions / per-character `imageText` / `clipartFrame` designs (e.g. Flexi Name Keychains) and dual-object couple sets (e.g. Split Heart Couple Keychains).
  - Adds the **4-Stage Root-Cause Attribution Table** (Source Site → Chrome Collector → Pixozy Tools Export ZIP → Pixozy Admin Imported JSON) and a **Privacy-Redacted Bug Report Collection Template** for escalating export/import bugs without leaking store secrets or private assets.
- **Closed-Loop Error Feedback & Optimization Collector (`skills/pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py` & `.github/ISSUE_TEMPLATE/pixozy-feedback.md`)**:
  - Zero-dependency, zero-silent-telemetry collector that auto-diagnoses ZIPs/CSVs, scrubs PII/emails/local paths/store subdomains/query tokens/API secrets, computes deterministic dedup fingerprints, emits `feedback-record.json` + `github-issue-draft.md` + pre-filled GitHub Issue URLs, supports explicit opt-in `--submit-webhook`, and aggregates recurring patterns via `--stats`.

### Fixed (Deep Review Hardening)
- Included `operator`, `negate`, `literalValues`, `textLength`, `textAt`, `grouped`, and `constant` in `_extract_condition_signature` so mutually exclusive rules (e.g. `negate: true` vs `false`, or by-length `textLength` text layers) never trigger false-positive text ghosting warnings.
- Replaced manual binding lookup with recursive `_collect_layer_references` covering all Pixozy schema bindings (`paintBindings`, `selectionBindings`, `activationBindings`, `filterBindings`, `sharedSourceLayerId`, `medztClipartFrame`, `jewelryChain.mounts`, `wordInput`, etc.) to prevent false-positive unwired-option warnings.
- Excluded static non-editable text layers (`individuation_text.option == 0`) from duplicate buyer input detection, skipped disabled (`visible: false`) layers in ghosting/duplicate/leak/unwired-option checks, added `sharedSourceLayerId` support in text ghosting, normalized string/int default IDs with schema fallback in multi-variant Size checks, and added compatibility summary output for standalone `canonical_pixozy_schema` exports.
- Hardened `collect_pixozy_feedback.py` privacy redaction (`admin.shopify.com/store/<shop>`, `*.shoplazza.com` / `*.myshoplazza.com` / `*.shoplineapp.com`, `github_pat_`/`gho_`/`xoxb-`, `user:pass@` URL auth, preserving closing `)` around query URLs), added strict input path checks (`exit 2`), non-zero exit code on webhook delivery failure (`exit 1`), same-second bundle collision suffixing, `--stage-note` CLI option, and Markdown title/table escaping.

## [2.0.0] - 2026-12-23

### Added
- **New Companion Skill: `skills/pixozy-storefront-launch-qa` (`v2.0.0`)** — End-to-end launch, universal store CSV validation, Chrome admin import, Pixozy Tools export, Campaign (`营销活动`) print-area sizing, and side-by-side visual QA across **Shopify, Shoplazza (店匠), and Shopline**:
  - `SKILL.md`: 5-phase workflow from reference URL visual ledger → copy/image optimization & CSV → Chrome import & admin polish → Pixozy Tools + Campaign print-area configuration (Mode A vs Mode B single-source backdrop rule) → mandatory 6-point side-by-side visual QA gate.
  - `references/01-universal-store-csv-contract.md`: Universal Shopify-compatible CSV schema, strict Hero Position 1 & detail-image ordering rules, multi-platform gotchas (Shopify / Shoplazza / Shopline), and copy/pricing hygiene.
  - `references/02-pixozy-tools-campaign-and-visual-qa.md`: Visual effects fidelity ledger (outer yellow/white `imageContourBorder` / text `stroke` / embroidery / acrylic), Campaign print-area sizing anti-PiP rules, and 6-point storefront comparison gate.
  - `scripts/validate_store_csv.py`: Zero-dependency CSV validator checking missing/blank/template hero images at `Image Position = 1`, non-contiguous or duplicated gallery positions, low-res thumbnails, invalid `Variant Price` / `Variant Compare At Price`, duplicate variant combos, leaked competitor domains/brands, and optional `--check-images` HTTP HEAD checks.
- **New Model-Builder Preview Defect Guards (`skills/pixozy-pod-model-builder` `v2.0.0`)**:
  - **Z-Order Text Occlusion Check**: Warns when a full-canvas opaque image layer (e.g. `Blanket Color` clipart) is placed above an editable `text`/`paragraph` layer (`Custom Name`), catching hidden custom names.
  - **Invisible / Off-Canvas Editable Text Check**: Warns on buyer-editable text with `previewShow: false`, `opacity <= 0`, or coordinates outside canvas bounds.
  - **Picture-in-Picture & Aspect-Ratio Preview Check**: Warns when `imported_previews` print `rect` covers `< 85%` of `image_url` while the artwork already embeds a full-canvas preview mockup (preventing undersized inner-box previews) or mismatches artwork canvas aspect ratio by `> 15%`.

## [1.3.0] - 2026-12-18

### Added
- **Admin Export (`artwork.json`) Support**: `scripts/validate_pixozy_zip.py` and `scripts/diagnose_and_fix_pixozy_zip.py` now automatically recognize and validate Pixozy Admin export ZIPs (`type: "pixozy_artwork_template_export"`, with `artwork` + `pixozy.schema` + `img_pool` bounds checks) alongside `uploads/custom/export/info.txt` and standalone canonical schemas.
- **Hidden Control Mismatch, Form Sanity, Font & Production Consistency Audits**:
  - Detects hidden-control slot mismatches (e.g. `option` layer with `multiple_control.type: "image"` / `hiddenControls: ["image"]` causing redundant `Template` options to leak onto the buyer form).
  - Detects redundant visible single-option `option` layers (e.g. `Template: Custom` with no fee/toggle) and hidden required option layers missing a default value.
  - Flags third-party external font URLs (expiry/CORS risk), insecure `http://` fonts, and supports `--check-remote-fonts` HTTP `HEAD` reachability checks.
  - Flags customizable buyer-facing layers accidentally excluded from production (`previewShow: true, renderToCanvas: false`).
- **Smart Diagnostics, Buyer View Simulator & Non-Destructive Auto-Fix (`scripts/diagnose_and_fix_pixozy_zip.py`)**:
  - Simulates the exact storefront buyer form (always-visible fields, grouped conditional fields, hidden internal layers, and fields leaked by slot mismatches).
  - `--fix --out <fixed.zip>` preserves the original ZIP untouched, fixes hidden-control & controlGroup slot mismatches across both `artwork` and `pixozy.schema` while retaining `defaultOptionId`, conditions, and production settings, and re-validates the fixed archive.
- **Version Metadata & Update Reminder**: Added `skills/pixozy-pod-model-builder/VERSION` (`1.3.0`), `--version`, and `--check-update` (queries GitHub raw `VERSION` with graceful offline fallback) plus `references/07-diagnostics-autofix-and-export.md`.

## [1.2.1] - 2026-12-15

### Fixed
- **Strict AI config primitive checks (P1)**: `scripts/validate_pixozy_zip.py` now validates `aiProcessing.enabled` and `aiProcessing.allowRegenerate` as strict booleans (rejecting strings like `"false"`), validates `prompt`/`baseImage`/`referenceImage` as strings, and checks `ai_preview` boolean fields to match Pixozy's `assertArtworkSchema`.
- **PNG `tRNS` & indexed palette transparency + premultiplied resize (P1)**: Upgraded `scripts/prepare_clipart_part.py`'s zero-dependency PNG decoder to handle `tRNS` transparency for RGB (`color_type=2`), Grayscale (`color_type=0`), and Indexed Palette (`color_type=3`, `PLTE` + `tRNS`, 1/2/4/8-bit), and switched `_SimpleRGBA.resize()` to premultiplied-alpha bilinear interpolation to prevent dark edge halos on transparent cutouts.
- **Cross-category clipart default validation (P2)**: `scripts/validate_pixozy_zip.py` now checks category ownership for `clipart.category.valueDefault`, `clipartGroup.group.valueDefaultGroup`, `clipartGroup.group.valueDefault`, and `clipartGroup.defaultOptionIdsByCategoryId`.
- **Defensive type guards against malformed configs (P2)**: Guarded `clipartGroup.group` (both target and `categoryFollow` source layers) and nested option/calendar/condition/layer dicts so non-object JSON values emit clean `[ERROR]` reports instead of raising `AttributeError`.
- **Regressions**: Added 4 regression tests in `tests/test_skill.py` covering all findings above.

## [1.2.0] - 2026-12-15

### Added
- **Modular Part-Replacement Clipart & AI Asset Playbook (`references/06-clipart-parts-and-ai-assets.md`)**: Complete authoring guide for external AI agents covering swappable local parts (eyes, hats, glasses, hairstyles, outfits), shared-canvas vs sub-box alignment, zoomed swatch thumbnails (`thumb_image` vs `origin_image`), optional `layerToggle`, grouped cliparts (`option: 2`, `clipartGroup`), pose-linked switching (`categoryFollow` + `grouped_reposition`), all 5 Pixozy runtime AI patterns, and a step-by-step part generation & alignment workflow.
- **Modular Clipart + AI Example (`examples/modular-character-clipart-ai-info.json`)**: Copy-ready end-to-end example combining grouped pet poses (`clipartGroup`), swappable eyes (`clipart` with zoomed swatches), pose-linked hats (`categoryFollow` + `grouped_reposition` + `layerToggle`), custom text, and clipart-referenced AI photo generation (`referenceLayerId` + `promptInputs` + `{当前上传图片}`).
- **Clipart Alignment & Verification CLI (`scripts/prepare_clipart_part.py`)**: Helper with `align`, `thumb`, and `composite` subcommands so agents can snap raw transparent parts onto a shared canvas with 0px drift, emit zoomed `256×256` swatch thumbnails, and composite visual alignment checks before packing.
- **Strict ClipartGroup & AI Contract Validation in `scripts/validate_pixozy_zip.py`**: Added zero-dependency validation for `clipartGroup` (`categoryFollow` source/child category checks, `grouped_reposition`, `defaultOptionIdsByCategoryId`), `clipart_reposition`, and `aiProcessing` (`mode: "text-to-image"`, `{当前上传图片}` token, `promptInputs` 1-to-1 template/layer binding, `referenceLayerId` clipart target checks, and HTTPS/`/uploads/...` reference validation).

### Fixed
- Corrected `references/03-images-ai-masks-borders.md` AI photo token documentation from `{{photoToken}}` to Pixozy's exact single-brace `{当前上传图片}` token and documented all 7 `individuation_image.option` modes (`0..6`).

## [1.1.1] - 2026-12-13

### Fixed
- **Multi-template validation (P1)**: `scripts/validate_pixozy_zip.py` now validates every template in `templates[]` independently rather than only `templates[0]`.
- **AI ordered processing strictness (P1)**: Enforced rejection of unknown `orderedProcessing` keys, explicit `false`/non-`true` values for `trimTransparentBounds` / `removeSolidBlackBackdrop`, and conflict with `imageEffectSet.imageEffects` / `effectSet.imageEffects`.
- **Case-insensitive duplicate ZIP path detection (P2)**: Normalized ZIP entry paths are now checked for case-only collisions and Windows drive prefixes, matching Pixozy's `readArtworkZipFile`.
- **Binary font structure validation (P2)**: Upgraded font checks in `validate_pixozy_zip.py` from 4-byte magic prefix to real zero-dependency SFNT/TTC/WOFF/WOFF2 table directory, `head.magicNumber`, and `head.unitsPerEm` parsing; updated `tests/test_skill.py` to generate a real 400-byte fontkit-verified TrueType font and added regressions for all 5 failure cases.

## [1.1.0] - 2026-12-13

### Fixed
- Fixed `imageUpload.containAlign` in `examples/minimal-acrylic-nightlight-info.json` and `references/03-images-ai-masks-borders.md` from invalid `"bottom"` to schema-valid `"bottom-center"` (caught by real Pixozy `assertArtworkSchema` audit).

### Added
- Hardened `scripts/validate_pixozy_zip.py` (still zero external dependencies):
  - Added GIF and WebP pixel dimension readers alongside PNG/JPEG.
  - Added binary font header validation (TTF/OTF/WOFF/WOFF2) to catch corrupt/HTML-404 font files.
  - Added ZIP path traversal & backslash path security checks.
  - Added exact `containAlign` enum & `initialFit="contain"` validation.
  - Added `acrylicPreset` numeric range checks (`edgeWidth`, `edgeOpacity`, `glowOpacity`, `glowBlur`) and straight-text conflict detection.
  - Added `fillGradient`, `imageMask`, `imageContourBorder` (`fit`/`line`), `anotherLayer`, `ai_preview`, `multi-select`/`quantity` bounds, duplicate layer/option ID checks, real ISO calendar date validation, and unreferenced-file warnings.
- Added `--ensure-transparent-base` flag to `scripts/pack_pixozy_zip.py` to auto-generate an exact `800×800` transparent RGBA PNG using Python stdlib only.
- Added exact copy-paste JSON snippets for `fillGradient`, `imageMask`, clipart (`option: 1`), shared image consumers (`option: 4`), `imageQrCode`, and exact `tools.image*` keys for all 16 dynamic/vector engines.
- Added automated unit test suite (`tests/test_skill.py`).

## [1.0.0] - 2026-12-13

### Added
- Initial release of `pixozy-pod-model-builder` skill for Codex, Claude Code, Antigravity, Cursor, and Gemini CLI.
- Complete Pixozy ZIP contract documentation (`01-zip-contract-and-pitfalls.md`), including z-order, preview/production separation, and `imported_previews` 1:1 natural dimension matching.
- Material & typography specs (`02-text-acrylic-materials.md`): `ellipseArc` curved text math, 4 native `acrylicPreset` light modes, 5 native embroidery crafts & 14 thread swatches, metallic/laser engraving, and `ringSurface`.
- Image & AI processing specs (`03-images-ai-masks-borders.md`): `customShape`/`imageMask`, `imageContourBorder`, `aiProcessing`, `orderedProcessing`, `ai_preview`, and `multi_image` fixed slots.
- Monetization & logic specs (`04-options-fees-conditions.md`): additional paid options (`priceOn` + `price.value`), multi-select & independent quantity limits, conditional rules, and option availability.
- Dynamic & native vector specs (`05-dynamic-vectors-calendar.md`): `calendar` (heart/circle/rect + part colors), `jewelry-chain`, `map`, `moon-phase`, `star-map`, `qrcode`, and 13 native vector engines.
- Standalone Python validator (`scripts/validate_pixozy_zip.py`) and packer (`scripts/pack_pixozy_zip.py`).
- Copy-ready example `info.txt` manifests in `examples/`.
