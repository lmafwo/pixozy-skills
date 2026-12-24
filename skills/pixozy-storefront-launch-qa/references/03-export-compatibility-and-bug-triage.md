# Export Compatibility, Matrix Regression QA & Bug Triage Guide

When exporting third-party POD products (such as **Gossby, Duckbe, Macorner, Wanderprints, Customily/Teeinblue-style customizers**) via **Pixozy Chrome Collector + Pixozy Tools** and importing into **Pixozy Admin → Campaign**, a model may pass basic ZIP import yet still exhibit subtle storefront defects:
- **Bug 1**: Internal/variant-mapping control fields (`Size (map theo variant)`, `Name Size (white/Red/Blue/Pink)`) leaking into the buyer form, or duplicate buyer inputs.
- **Bug 2**: Color/style option switching failing to update the preview (broken `dependsOnLayerId` / invalid option values, or visual color options with zero downstream condition/color bindings).
- **Bug 3**: Text ghosting / doubled text, wrong text fill color, or missing outer stroke (`strokeWidth: 0` or overlapping text layers firing simultaneously under identical conditions).
- **Bug 4**: Multi-variant Size mapping mismatch (e.g. store variant is `Small`, while one internal option defaults to `Large` and another to `Small`).
- **Bug 5**: Complex 3+ level nested conditions, text-length switching, or per-character slot cliparts (`imageText` / `clipartFrame`) such as Flexi Name Keychains.
- **Bug 6**: Dual-object / couple sets (e.g. Split Heart Couple Name Keychain Set) where left/right objects share or lose independent color bindings.

Use this guide in **Phase 4 & Phase 5** to catch these defects automatically, run structured matrix regression, locate which stage dropped the data, and collect a clean privacy-redacted bug report for Pixozy engineering.

---

## 1. Automated Pre-Bind Compatibility Gate (Run Before Campaign Binding!)

Always run `diagnose_and_fix_pixozy_zip.py` on the **raw unmodified ZIP** exported by Pixozy Tools (and again on the Admin-exported `artwork.json` ZIP if issues appear after import):

```bash
python3 ../pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py ./raw-export.zip
```

Inspect the **`📋 导出兼容性与风险评估`** block:
- `READY` (`0 errors, 0 warnings`): Safe to bind and proceed to Matrix QA.
- `NEEDS_REVIEW` (`0 errors, >= 1 warning`): Inspect every risk count before binding:
  - `internal_control_leaks` → Hide internal/variant-mapping fields via `hiddenControls: ["option"]` **without deleting their internal defaults or variant/condition bindings**!
  - `unwired_visual_options` → Check whether color/print options actually drive any condition, palette color link, or selection binding.
  - `text_ghosting_conflicts` → Check whether multiple size/color text layers overlap at the same box with identical conditions (making them mutually exclusive by Size + Color eliminates ghosting).
  - `lost_stroke_or_invisible_text` → Check `strokeWidth`, `opacity`, `previewShow`, and text coordinates.
  - `size_default_mismatches` → Align all size-related option defaults (e.g. all `Small`) and verify variant mapping updates every dependent field.
- `BLOCKED` (`>= 1 error`): Do **NOT** bind to a live product until errors (such as broken `dependsOnLayerId`, invalid option values, hidden-control slot mismatches, or missing assets) are fixed.

---

## 2. Size × Color × Text-Length Matrix Regression Protocol (3 × 3 × 4)

For multi-variant personalized products (such as **Building Block Name Signs, Multi-Size Plaques, Multi-Color Blankets/Socks**), a single spot check is NOT sufficient. Test every combination in the matrix (or all available variants if fewer):

| Store Size Variant | Color / Print Option | Test Inputs (Length Boundary) |
| :--- | :--- | :--- |
| `Small` | `Red` / `Blue` / `Pink` | `A` (1 char), `EMMA` (4 chars), `LUCAS` (5 chars), `BENJAMIN` (8 chars / max length) |
| `Medium` | `Red` / `Blue` / `Pink` | `A`, `EMMA`, `LUCAS`, `BENJAMIN` |
| `Large` | `Red` / `Blue` / `Pink` | `A`, `EMMA`, `LUCAS`, `BENJAMIN` |

### 8 Mandatory Matrix Acceptance Criteria
1. **Zero Internal Fields Leaked**: Buyer sees ONLY intended storefront controls (e.g. `Size`, `Front Name`, `Print Color`) — zero `map theo variant` or `Name Size (...)` internal selectors.
2. **Zero Text Ghosting / Duplication**: Typed name renders once with exact source fill color, font, and outer stroke/border.
3. **Live Color Switching**: Switching `Red → Blue → Pink → Red` immediately updates the base plate / colored elements with zero stale overlays.
4. **Input Persistence Across Variants**: Switching `Small → Medium → Large` preserves the buyer's typed name (`LUCAS`) without wiping it.
5. **Consistent Multi-Variant Mapping**: Every internal size control and text/plate layer switches synchronously to the selected `Size` variant.
6. **Length Adaptation**: Both 1-character (`A`) and max-length (`BENJAMIN`) names fit cleanly inside the physical print area without clipping or overflow.
7. **Preview Fidelity**: Visual effects (outer yellow/white rim, stroke, shadow, embroidery, acrylic glow) match the reference product URL.
8. **Preview & Production Verified Separately**: Confirm **Pixozy Admin → 生产稿** outputs the exact physical dimensions for EACH size variant (and both front/back files for double-sided products), with zero preview mockup backgrounds leaked into production.

---

## 3. Complex Export Regression Checklists (Bugs 5 & 6)

### A. Complex Nested / Per-Character Slot Designs (e.g. Flexi Name Keychains)
When a product uses **3+ nested conditions**, **text-length asset switching**, or **per-character slot cliparts** (`imageText` / `clipartFrame`), explicitly verify:
- [ ] Multi-level nested conditions evaluate cleanly without dead branches.
- [ ] Changing name length (`3 → 5 → 8` letters) swaps the corresponding base/connector asset automatically.
- [ ] Each character position renders the right letter glyph and tracks the selected color(s).
- [ ] Hardware / accessory toggles (e.g. `Gold Ring` vs `Silver Ring`, charm add-ons) update live without resetting the name.
- [ ] Multi-piece sets customize each piece independently and refresh the preview on every change.

### B. Dual-Object / Couple Sets (e.g. Split Heart Couple Name Keychain Set)
When a product contains **two independent customizable objects** side-by-side:
- [ ] Left object's color/name selector updates ONLY the left object (no cross-bleed to the right).
- [ ] Right object's color/name selector updates ONLY the right object.
- [ ] Both color sets map cleanly to their own visual layers/condition rules (not sharing a single overwritable source).
- [ ] Campaign print-area mapping covers both objects cleanly in preview and production.

---

## 4. 4-Stage Root-Cause Attribution Table (定位缺陷发生阶段)

When a defect is found, **NEVER guess which system caused it**. Compare the same layer/field across all 4 pipeline stages before filing an issue or manual workaround:

| Stage | Artifact / Source | What to Record |
| :-: | :--- | :--- |
| **1. Source Platform** | Original product URL (Gossby / Duckbe / etc.) | Exact buyer controls, default values, visual fill/stroke, variant behavior |
| **2. Chrome Collector** | Pixozy Chrome Collector capture payload (plugin version `0.x.y`) | Whether raw layer attributes, color mappings, and hidden flags were captured |
| **3. Pixozy Tools Export** | Unmodified exported model `.zip` (`diagnose_and_fix_pixozy_zip.py` report) | Exact errors/warnings & `compatibility.risk_counts` BEFORE importing into Admin |
| **4. Pixozy Admin Import** | Admin-exported `artwork.json` ZIP + Campaign binding settings | Whether fields/conditions/fills changed during Admin import or Campaign mapping |

- If Stage 3 raw ZIP **already** has the defect → primary suspect is **Collector / Tools Export** (compare Stage 2 vs Stage 3).
- If Stage 3 raw ZIP is clean (`READY`) but Stage 4 Admin JSON shows broken conditions/fills → primary suspect is **Admin Importer**.
- If Stage 4 Admin Preview is clean but live storefront breaks → primary suspect is **Campaign Variant Mapping / Print Area / Storefront Theme**.

---

## 5. No-Login Error Feedback & Feishu Notification Collector (`collect_pixozy_feedback.py`)

Merchants do **NOT** need a GitHub account to report defects. Use the zero-dependency collector script to **automatically diagnose, scrub private data, deduplicate by fingerprint, print a WeChat/Feishu support copy card, and (with user confirmation) submit directly to Pixozy's official Feishu relay (`--submit-pixozy`)**:

```bash
python3 ../pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py \
  --zip ./raw-export.zip \
  --category export-bug \
  --stage 3-tools-zip \
  --source-platform Gossby \
  --target-platform Shoplazza \
  --collector-version 0.2.87 \
  --source-url "https://gossby.com/en-us/product/..." \
  --summary "积木姓名牌：颜色切换不联动且姓名重影" \
  --expected "切换 Red/Blue/Pink 实时更新底板且姓名只显示一次" \
  --actual "切换 Blue 后底板未更新，姓名重影且暴露内部 Size 字段" \
  --submit-pixozy
```

What it produces in `./.pixozy-feedback/<timestamp>-<fingerprint>/` (inside the current workspace so sandboxed agents like Codex never trigger outside-workspace folder permission prompts):
1. `feedback-record.json` — Anonymized machine-readable diagnostics + dedup fingerprint.
2. `support-copy-card.txt` — Compact 8-line WeChat / Feishu support copy card (paste directly to customer support; zero GitHub account required).
3. `github-issue-draft.md` — Optional developer GitHub Issue draft.
4. `./.pixozy-feedback/feedback-log.jsonl` — Cumulative local feedback ledger.
5. **Instant Pixozy Receipt ID (`FB-YYYYMMDD-XXXXXX`)** when `--submit-pixozy` is passed (forwarded straight to Pixozy's Feishu engineering group via `https://app.getpixozy.com/api/public/skills-feedback`; zero silent telemetry). Internal teams can also pass `--submit-webhook env` with `PIXOZY_FEEDBACK_WEBHOOK` set to a Feishu Bot URL (auto-formats native Feishu interactive cards + supports `PIXOZY_FEISHU_SECRET` HMAC signing).

To review top recurring bugs across sessions and prioritize Skills/Pixozy fixes:
```bash
python3 ../pixozy-pod-model-builder/scripts/collect_pixozy_feedback.py --stats
```

---

## 6. Privacy-Redacted Manual Bug Report Template

When collecting an unfixable export/import defect for Pixozy engineering (GitHub Issue or internal tracker), generate a structured report using this exact template.

> **Privacy Rule**: NEVER paste store admin credentials, customer PII, order/payment data, or private merchant asset URLs into a public GitHub Issue. Share raw/fixed ZIPs and Admin JSON attachments via a **private channel** to the dev team!

```markdown
## Issue Title
[Bug] <Source Platform> 定制模型导出/导入异常：<简述核心现象>

## 一、环境与复现信息
- 来源平台：<Gossby / Duckbe / Macorner / 其他>
- 目标店铺平台：<Shopify / Shoplazza / Shopline>
- 采集插件版本：<Pixozy Chrome Collector 版本号>
- Skills 诊断版本：`pixozy-pod-model-builder v2.1.0`
- 原始商品链接：<参考 URL>
- 测试规格与输入：<如 Size=Small/Medium/Large, Color=Red/Blue/Pink, Name=A/EMMA/LUCAS/BENJAMIN>

## 二、自动化诊断摘要 (`diagnose_and_fix_pixozy_zip.py`)
- 状态：<BLOCKED / NEEDS_REVIEW / READY>
- 已识别组件：<conditions / clipart / imageText / ...>
- 风险计数：<粘贴脚本输出的 risk_counts 与关键报错行>

## 三、具体异常现象
### Bug X：<标题>
- 【复现步骤】：1. ... 2. ...
- 【实际表现】：...
- 【预期效果】：...
- 【关键图层参数】：<仅保留 layerId / title / fill / strokeWidth / dependsOnLayerId，不含隐私信息>

## 四、四阶段排查定位
| 阶段 | 观察结果 |
| :--- | :--- |
| 1. 来源站点 | ... |
| 2. 采集助手 | ... |
| 3. Pixozy Tools 原始导出 ZIP | ... |
| 4. Pixozy Admin 导入后 JSON / 营销活动 | ... |

## 五、私下附件清单（勿公开发布到公开 Issue）
- `raw-export.zip`（未经人工修改的原始导出模型）
- `fixed-reference.zip`（如已手工修复，提供对照模型）
- `admin-artwork.json`（Admin 导出对照数据）
```
