# Changelog

All notable changes to `pixozy-skills` will be documented in this file.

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
