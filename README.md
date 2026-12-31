# Pixozy Agent Skills (`pixozy-skills`)

Official agent skills for building, customizing, and validating **Pixozy POD (Print-on-Demand) customization model ZIPs** using any AI coding agent (**Codex, Claude Code, Antigravity, Cursor, Gemini CLI**), without requiring access to Pixozy's private source code.

## What's Included (`v2.7.4` Dual-Skill Suite)

### 1. `skills/pixozy-pod-model-builder` (`v2.7.4`)
Official **Pixozy AI Model Builder, Diagnostics & Repair Assistant**. Teaches any AI agent how to build new **import-ready Pixozy `.zip` models** AND diagnose/auto-fix existing **Pixozy Admin exports (`artwork.json`)** or **Shoppaas/AI ZIPs (`info.txt`)**:
- **ZIP Smart Diagnostics, Export Compatibility Report & Non-Destructive Auto-Fix (`scripts/diagnose_and_fix_pixozy_zip.py`)**: Recognizes both Admin-exported `artwork.json` (`pixozy_artwork_template_export`) and `uploads/custom/export/info.txt`, outputs a structured **`READY` / `NEEDS_REVIEW` / `BLOCKED` Export Compatibility & Risk Assessment**, catches hidden-control slot mismatches (`Template` leak), **exposed internal/variant-mapping control fields** (`Size (map theo variant)`, `Name Size (...)`) & duplicate buyer inputs, **broken `dependsOnLayerId` / unwired color options**, **simultaneous overlapping text layers (text ghosting)** & lost outer strokes (`strokeWidth: 0`), **contradictory multi-variant Size defaults**, **full-frame images covering editable text** (z-order occlusion), **undersized picture-in-picture preview rects**, redundant single-option fields, external font risks & preview-vs-production consistency, simulates the exact **buyer storefront form**, and generates a clean fixed ZIP without touching the original file.
- **Full Pixozy Feature Knowledge**: Modular part-replacement cliparts (swappable eyes, hats, hair, poses, linked `clipartGroup` + `categoryFollow` + `grouped_reposition`), 5 runtime AI modes (photo + clipart style reference `referenceLayerId`, dynamic `promptInputs`, pure `text-to-image`, `orderedProcessing`, multi-photo `aiPreview`), acrylic/LED presets, 3D embroidery (5 stitch crafts), custom jewelry chains, laser/metallic & ring inner engraving, paid add-on options (附加费) & multi-select quantities, curved text (`ellipseArc`), calendars, maps, moon phases, star maps, and 13+ native vector engines.
- **Modular Clipart Generation & Alignment Helpers**: Includes zero-dependency `scripts/prepare_clipart_part.py` (align local parts like eyes/hats onto a shared transparent canvas, auto-crop zoomed `256×256` swatch thumbnails, and composite visual verification checks) alongside `references/06-clipart-parts-and-ai-assets.md`.
- **Preview vs Production Separation**: Automatically keeps mockups, glass sheens, and LED glows preview-only while outputting clean, mirror-ready factory print files.
- **Native `123456` Pixozy Tools ZIP Decryption & Minor-Language ZIP Translator (`scripts/pixozy_zip_io.py`, `scripts/localize_pixozy_zip.py`)**: Zero-dependency WinZip AES-128/192/256 decryption (`--password 123456`) and Pixozy-verified WinZip AE-2 (`123456`) re-compression across `validate_pixozy_zip.py`, `diagnose_and_fix_pixozy_zip.py`, `localize_pixozy_zip.py`, and `pack_pixozy_zip.py`. Safely extracts ONLY buyer-facing labels/options/sample text from exported Tools ZIPs, pre-fills high-frequency POD terms across 11 languages, syncs `artwork` + `pixozy.schema` + string-matched conditions, supports `--replace-font`, and re-compresses ready for Pixozy Admin import!
- **Zero-Codebase Self-Validation, Minor-Language Font Glyph Audit & Version Check**: Includes `scripts/validate_pixozy_zip.py` (with zero-dependency SFNT/WOFF `cmap` Unicode glyph checks via `--target-locale de|fr|es|pl|ja|...` so German `ÄÖÜß` / French accents never render as `□□` boxes, plus untranslated buyer-label checks), `scripts/pack_pixozy_zip.py`, `scripts/collect_pixozy_feedback.py`, and `--check-update`.

### 2. `skills/pixozy-storefront-launch-qa` (`v2.7.4`)
Official **Storefront Launch, Universal CSV & Visual QA Assistant** for **Shopify, Shoplazza (店匠), and Shopline**:
- **Executable SQLite Batch State Machine & Anti-Stall Pipeline (`scripts/launch_batch.py`, `references/06-autonomous-completion-and-checkpoint.md`)**: Upgrades multi-product POD launches from prompt-only rules to a **zero-dependency local SQLite single-writer ledger (`./.pixozy-launch.db`)** with `BEGIN IMMEDIATE` write-intent locks (preventing duplicate CSV uploads, duplicate Artwork imports, and duplicate Campaign creations across retries/concurrent runs), **2-strike `retry → switch` and 3rd-strike auto-defer + candidate backfill** (e.g. 12 candidates with 2 blocked auto-completing 10/10), per-item failure isolation, append-only `events` audit trail, hard temp-tab cleanup enforcement before `completed`/`finish`, structured error codes, and a Codex CLI unattended auto-resume loop.
- **Single-Window Chrome Tab Budget & Auto-Cleanup Protocol (`references/05-chrome-tab-lifecycle-and-memory.md`)**: Stops browser automation from spawning new Chrome windows, duplicating the same URL, or piling up 40+ memory-hungry POD tabs. Enforces a strict **`2 Anchor` (`STORE_ADMIN_TAB` + `PIXOZY_ADMIN_TAB`, multi-store isolated) + `2 Temp Slot` (`REF_TAB` + `PREVIEW_TAB`, 1-for-1 memory swap)** cap, tracking-param-only URL deduplication (preserving `adminUiPath`/`platform`/`variant`), baseline whitelist protection (never closing pre-existing user tabs), fresh `list_pages` anti-index-drift & `.crdownload` export guards, **automatic closure of BOTH `REF_TAB` and `PREVIEW_TAB` + popups once visual QA passes**, and zero-AppleScript native browser calls.
- **Reference URL Deconstruction & Visual Spec Ledger**: Locks outer borders (e.g. yellow/white `imageContourBorder` / text `stroke`), embroidery texture, default text, gallery image sequence, and backdrop mode (**Mode A vs Mode B — never mix!**) before authoring.
- **Universal Shopify-Compatible CSV & Pre-Flight Validator (`scripts/validate_store_csv.py`)**: Zero-dependency validator that blocks blank/template/mockup-base images at `Image Position = 1`, checks contiguous gallery ordering, catches price/compare-at/comma-decimal/duplicate-variant bugs, blocks leaked competitor domains/brands in copy & vendor fields, and verifies remote image reachability (`--check-images`).
- **Cross-Language & Minor-Language Launch (`EN → DE / FR / ES / IT / PT / NL / PL / JA / KO / AR / HE`)**: Translates English reference products into native minor-language listings & Pixozy models without breaking Shopify CSV headers, dot-decimal prices (`29.99` vs `29,99`), model condition IDs, or `{当前上传图片}` AI tokens; integrates with Pixozy's 14 built-in storefront UI language packs (`references/04-multilingual-localization-guide.md`) and validates with `--target-locale`.
- **Chrome Admin Import, All-Sales-Channel Selection & Listing Optimization SOP**: Guides browser-capable agents to import the CSV into Shopify / Shoplazza / Shopline admin, immediately select **ALL sales channels (`管理销售渠道 → 全选 → 完成 → 保存` or list Bulk Action for batches)** so Facebook/Google/TikTok ad catalogs sync cleanly, and verify & polish price, variants, description HTML, and gallery image order (dragging Position 1 hero & detail images into exact sequence).
- **Pixozy Tools Export, Campaign (`营销活动`) Print-Area Sizing, Matrix QA & Bug Triage**: Prevents undersized picture-in-picture previews, hidden custom names, missing outer borders, text ghosting, and multi-variant drift via 6-point live visual QA (alternating `REF_TAB` ↔ `PREVIEW_TAB` in one window and auto-closing both when QA passes), **3×3×4 Size×Color×Text-Length Matrix Regression**, complex nested/couple-set checklists, **4-stage root-cause attribution**, and a **privacy-redacted Bug Report collection template** (`references/03-export-compatibility-and-bug-triage.md`).

---

## Installation

### 1. Codex
For zero extra folder-permission prompts in Codex's workspace sandbox, prefer installing inside your project's `.agents/skills/` directory (or install globally under `~/.codex/skills/`):
```bash
git clone https://github.com/lmafwo/pixozy-skills.git /tmp/pixozy-skills
# Option A (Recommended for Codex — stays inside workspace, fewer permission prompts):
mkdir -p .agents/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder .agents/skills/
cp -R /tmp/pixozy-skills/skills/pixozy-storefront-launch-qa .agents/skills/

# Option B (Global Codex skills):
mkdir -p ~/.codex/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder ~/.codex/skills/
cp -R /tmp/pixozy-skills/skills/pixozy-storefront-launch-qa ~/.codex/skills/
```

### 2. Antigravity
Copy into your workspace `.agents/skills/` (project-level) or global `~/.gemini/config/skills/`:
```bash
mkdir -p .agents/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder .agents/skills/
cp -R /tmp/pixozy-skills/skills/pixozy-storefront-launch-qa .agents/skills/
```

### 3. Claude Code / Cursor / Skills CLI
```bash
# Claude Code global skills
mkdir -p ~/.claude/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder ~/.claude/skills/
cp -R /tmp/pixozy-skills/skills/pixozy-storefront-launch-qa ~/.claude/skills/

# Or via Skills CLI (installs both skills automatically)
npx skills add lmafwo/pixozy-skills
```

---

## Quick Usage Examples

### 1. Build a New POD Product ZIP
> "Use `pixozy-pod-model-builder` to build a customizable cartoon pet mug ZIP for Pixozy: buyers choose a Cat/Dog pose (`clipartGroup`), swap eyes (`clipart` with zoomed swatch thumbnails) and pose-linked hats (`categoryFollow` + optional `layerToggle`), plus an optional +\$4.99 gift box fee. Align the generated parts, visually composite-check them, pack the ZIP, and validate with `validate_pixozy_zip.py`."

### 2. Diagnose & Auto-Fix an Existing Pixozy ZIP
> "帮我检查这个 Pixozy 模型 ZIP，为什么前台多了一个 Template 选项？顺便检查字体、生产一致性和其他配置问题，修复后重新生成可以直接导入的 ZIP。"

The agent will run `scripts/diagnose_and_fix_pixozy_zip.py <file.zip> --fix --out <file-fixed.zip>`, show the exact issues found + simulated buyer storefront fields, preserve the original file, and output a verified fixed ZIP ready for **Pixozy Admin → Artworks → Import**.

### 3. Launch from a Reference Product URL (Shopify / Shoplazza 店匠 / Shopline)
> "参考这个链接 https://www.duckbe.com/products/personalized-building-block-name-sign-1 帮我上架到我的店铺：先优化文案和主图/详情图顺序生成通用 Shopify CSV 并校验（不要把空白预览底图放第一张），控制 Chrome 导入后台检查价格、规格、描述和图序，再结合 Pixozy Tools 导出模型配置营销活动和打印区域，最后和原链接对比核验外圈黄边、定制文字显示和预览尺寸。"

### 4. Collect Privacy-Redacted Error Feedback (No GitHub Account Required!)
```bash
# Submit anonymized diagnostics directly to Pixozy's Feishu relay & get a receipt ID (zero GitHub account required)
python3 skills/pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py \
  --zip ./raw-export.zip \
  --category export-bug \
  --source-platform Gossby \
  --target-platform Shoplazza \
  --summary "Color switch not updating preview & text ghosting" \
  --submit-pixozy

# Aggregate recurring defect fingerprints & risk categories to guide next optimization
python3 skills/pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py --stats
```

### 5. Check for Skill Updates
Both skills run a lightweight, **24h-cached, non-blocking** check once per task via `check_skill_update.py --quiet` (0ms & 0 network calls when cached in `./.pixozy-update-check.json`; set `PIXOZY_SKILLS_NO_UPDATE_CHECK=1` to disable). To force a live check anytime:
```bash
python3 skills/pixozy-pod-model-builder/scripts/check_skill_update.py --force
# Or via any validator/diagnostic CLI:
python3 skills/pixozy-storefront-launch-qa/scripts/validate_store_csv.py --check-update
```

---

## Updating & Maintaining This Skill Repo

Whenever Pixozy ships new customization features or schema updates:
1. Update the corresponding doc in `skills/pixozy-pod-model-builder/references/`.
2. Add validation checks in `scripts/validate_pixozy_zip.py`.
3. Record changes in [`CHANGELOG.md`](./CHANGELOG.md) and tag a release (e.g. `v1.1.0`).
4. Users update with `git pull` (or re-running the install command).

## License

MIT
