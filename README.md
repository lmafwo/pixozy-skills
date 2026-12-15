# Pixozy Agent Skills (`pixozy-skills`)

Official agent skills for building, customizing, and validating **Pixozy POD (Print-on-Demand) customization model ZIPs** using any AI coding agent (**Codex, Claude Code, Antigravity, Cursor, Gemini CLI**), without requiring access to Pixozy's private source code.

## What's Included

### `skills/pixozy-pod-model-builder`
Teaches any AI agent how to turn a product idea (or competitor reference) into an **import-ready Pixozy `.zip` model package**:
- **Full Pixozy Feature Knowledge**: Modular part-replacement cliparts (swappable eyes, hats, hair, poses, linked `clipartGroup` + `categoryFollow` + `grouped_reposition`), 5 runtime AI modes (photo + clipart style reference `referenceLayerId`, dynamic `promptInputs`, pure `text-to-image`, `orderedProcessing`, multi-photo `aiPreview`), acrylic/LED presets, 3D embroidery (5 stitch crafts), custom jewelry chains, laser/metallic & ring inner engraving, paid add-on options (附加费) & multi-select quantities, curved text (`ellipseArc`), calendars, maps, moon phases, star maps, and 13+ native vector engines.
- **Modular Clipart Generation & Alignment Helpers**: Includes `scripts/prepare_clipart_part.py` (align local parts like eyes/hats onto a shared transparent canvas, auto-crop zoomed `256×256` swatch thumbnails, and composite visual verification checks) alongside `references/06-clipart-parts-and-ai-assets.md`.
- **Preview vs Production Separation**: Automatically keeps mockups, glass sheens, and LED glows preview-only while outputting clean, mirror-ready factory print files.
- **Zero-Codebase Self-Validation**: Includes `scripts/validate_pixozy_zip.py` and `scripts/pack_pixozy_zip.py` to catch missing assets, broken condition/fee/clipartFollow/AI prompt bindings, invalid `ellipseArc` configs, bad font binaries, and the `imported_previews` 2× zoom pitfall before uploading to Pixozy Admin.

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

## Quick Usage Example

Once installed, prompt your agent naturally:

> "Use `pixozy-pod-model-builder` to build a customizable cartoon pet mug ZIP for Pixozy: buyers choose a Cat/Dog pose (`clipartGroup`), swap eyes (`clipart` with zoomed swatch thumbnails) and pose-linked hats (`categoryFollow` + optional `layerToggle`), plus an optional +\$4.99 gift box fee. Align the generated parts, visually composite-check them, pack the ZIP, and validate with `validate_pixozy_zip.py`."

The agent will read the relevant reference specs, prepare assets, generate `uploads/custom/export/info.txt`, pack the `.zip`, and run `scripts/validate_pixozy_zip.py` automatically.

---

## Updating & Maintaining This Skill Repo

Whenever Pixozy ships new customization features or schema updates:
1. Update the corresponding doc in `skills/pixozy-pod-model-builder/references/`.
2. Add validation checks in `scripts/validate_pixozy_zip.py`.
3. Record changes in [`CHANGELOG.md`](./CHANGELOG.md) and tag a release (e.g. `v1.1.0`).
4. Users update with `git pull` (or re-running the install command).

## License

MIT
