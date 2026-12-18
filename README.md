# Pixozy Agent Skills (`pixozy-skills`)

Official agent skills for building, customizing, and validating **Pixozy POD (Print-on-Demand) customization model ZIPs** using any AI coding agent (**Codex, Claude Code, Antigravity, Cursor, Gemini CLI**), without requiring access to Pixozy's private source code.

## What's Included

### `skills/pixozy-pod-model-builder` (`v1.3.0`)
Official **Pixozy AI Model Builder, Diagnostics & Repair Assistant**. Teaches any AI agent how to build new **import-ready Pixozy `.zip` models** AND diagnose/auto-fix existing **Pixozy Admin exports (`artwork.json`)** or **Shoppaas/AI ZIPs (`info.txt`)**:
- **ZIP Smart Diagnostics & Non-Destructive Auto-Fix (`scripts/diagnose_and_fix_pixozy_zip.py`)**: Recognizes both Admin-exported `artwork.json` (`pixozy_artwork_template_export`) and `uploads/custom/export/info.txt`, detects hidden-control slot mismatches (e.g. an `option` layer hiding `"image"` instead of `"option"` causing a redundant `Template` option to appear on storefront), flags redundant single-option fields, checks external font compatibility & preview-vs-production consistency, simulates the exact **buyer storefront form**, and generates a clean fixed ZIP without touching the original file.
- **Full Pixozy Feature Knowledge**: Modular part-replacement cliparts (swappable eyes, hats, hair, poses, linked `clipartGroup` + `categoryFollow` + `grouped_reposition`), 5 runtime AI modes (photo + clipart style reference `referenceLayerId`, dynamic `promptInputs`, pure `text-to-image`, `orderedProcessing`, multi-photo `aiPreview`), acrylic/LED presets, 3D embroidery (5 stitch crafts), custom jewelry chains, laser/metallic & ring inner engraving, paid add-on options (附加费) & multi-select quantities, curved text (`ellipseArc`), calendars, maps, moon phases, star maps, and 13+ native vector engines.
- **Modular Clipart Generation & Alignment Helpers**: Includes zero-dependency `scripts/prepare_clipart_part.py` (align local parts like eyes/hats onto a shared transparent canvas, auto-crop zoomed `256×256` swatch thumbnails, and composite visual verification checks) alongside `references/06-clipart-parts-and-ai-assets.md`.
- **Preview vs Production Separation**: Automatically keeps mockups, glass sheens, and LED glows preview-only while outputting clean, mirror-ready factory print files.
- **Zero-Codebase Self-Validation & Version Check**: Includes `scripts/validate_pixozy_zip.py`, `scripts/pack_pixozy_zip.py`, and `--check-update` so merchants stay on the latest Pixozy rules.

---

## Installation

### 1. Codex
```bash
git clone https://github.com/lmafwo/pixozy-skills.git /tmp/pixozy-skills
mkdir -p ~/.codex/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder ~/.codex/skills/
```

### 2. Antigravity
Copy into your workspace `.agents/skills/` (project-level) or global `~/.gemini/config/skills/`:
```bash
mkdir -p .agents/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder .agents/skills/
```

### 3. Claude Code / Cursor / Skills CLI
```bash
# Claude Code global skills
mkdir -p ~/.claude/skills
cp -R /tmp/pixozy-skills/skills/pixozy-pod-model-builder ~/.claude/skills/

# Or via Skills CLI (once published to GitHub)
npx skills add lmafwo/pixozy-skills
```

---

## Quick Usage Examples

### 1. Build a New POD Product ZIP
> "Use `pixozy-pod-model-builder` to build a customizable cartoon pet mug ZIP for Pixozy: buyers choose a Cat/Dog pose (`clipartGroup`), swap eyes (`clipart` with zoomed swatch thumbnails) and pose-linked hats (`categoryFollow` + optional `layerToggle`), plus an optional +\$4.99 gift box fee. Align the generated parts, visually composite-check them, pack the ZIP, and validate with `validate_pixozy_zip.py`."

### 2. Diagnose & Auto-Fix an Existing Pixozy ZIP
> "帮我检查这个 Pixozy 模型 ZIP，为什么前台多了一个 Template 选项？顺便检查字体、生产一致性和其他配置问题，修复后重新生成可以直接导入的 ZIP。"

The agent will run `scripts/diagnose_and_fix_pixozy_zip.py <file.zip> --fix --out <file-fixed.zip>`, show the exact issues found + simulated buyer storefront fields, preserve the original file, and output a verified fixed ZIP ready for **Pixozy Admin → Artworks → Import**.

### 3. Check for Skill Updates
```bash
python3 skills/pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py --check-update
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
