# Pixozy Agent Skills (`pixozy-skills`)

Official agent skills for building, customizing, and validating **Pixozy POD (Print-on-Demand) customization model ZIPs** using any AI coding agent (**Codex, Claude Code, Antigravity, Cursor, Gemini CLI**), without requiring access to Pixozy's private source code.

## What's Included

### `skills/pixozy-pod-model-builder`
Teaches any AI agent how to turn a product idea (or competitor reference) into an **import-ready Pixozy `.zip` model package**:
- **Full Pixozy Feature Knowledge**: Acrylic/LED presets, 3D embroidery (5 stitch crafts), custom jewelry chains, laser/metallic & ring inner engraving, AI photo generation & ordered image processing, paid add-on options (附加费) & multi-select quantities, curved text (`ellipseArc`), calendars, maps, moon phases, star maps, and 13+ native vector engines.
- **Preview vs Production Separation**: Automatically keeps mockups, glass sheens, and LED glows preview-only while outputting clean, mirror-ready factory print files.
- **Zero-Codebase Self-Validation**: Includes `scripts/validate_pixozy_zip.py` and `scripts/pack_pixozy_zip.py` to catch missing assets, broken condition/fee IDs, invalid `ellipseArc` configs, and the `imported_previews` 2× zoom pitfall before uploading to Pixozy Admin.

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

> "Use `pixozy-pod-model-builder` to design a Mother's Day acrylic warm-LED night light ZIP for Pixozy: buyers can upload a photo (auto AI cartoon + remove background), type Mom's name with `mountedWarmLed` acrylic text, and optionally add a +\$5.99 gift box fee. Validate the ZIP before finishing."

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
