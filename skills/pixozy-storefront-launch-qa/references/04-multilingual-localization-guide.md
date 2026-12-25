# 04 · Cross-Language & Minor-Language Launch Localization Guide (`EN → DE / FR / ES / IT / PT / NL / PL / JA / KO / AR / HE ...`)

Many cross-border POD merchants find winning reference products on **English sites** (e.g., Gossby, Duckbe, Macorner, Wanderprints) and launch them on **non-English / minor-language stores** (e.g., **German `de`**, **French `fr`**, **Spanish `es`**, **Italian `it`**, **Dutch `nl`**, **Portuguese `pt`**, **Polish `pl`**, **Japanese `ja`**, **Korean `ko`**, **Arabic `ar`**, **Hebrew `he`**).

Naive machine translation breaks Shopify/Shoplazza/Shopline CSV imports, corrupts Pixozy model conditions/AI tokens, or renders missing-glyph tofu boxes (`□□`) on German umlauts (`ÄÖÜß`) and French/Polish accents. Follow this 4-layer protocol whenever the **target store language differs from the reference URL language**.

---

## 1. Pixozy Native 14-Language Storefront Support

Pixozy natively provides built-in storefront UI language packs (buttons like `Preview` / `Add to cart`, validation alerts, loading states, plus high-frequency POD phrase matching and automatic RTL layout for Arabic & Hebrew) across **14 locales**:

| Code | Language | Notes |
| :--- | :--- | :--- |
| `en` | English | Default fallback |
| `de` | Deutsch (German) | Watch **umlauts (`ÄÖÜäöüß`)**, **+25–35% longer words**, metric `cm` |
| `fr` | Français (French) | Watch **accents (`éèêëàâçœùîô`)**, metric `cm`, space before `:`/`!` |
| `es` | Español (Spanish) | Watch **`ñ á é í ó ú ü ¿ ¡`**, metric `cm` |
| `it` | Italiano (Italian) | Watch **`à è é ì ò ù`**, metric `cm` |
| `pt` | Português (Portuguese) | Watch **`ã õ ç á â à é ê í ó ô ú`**, metric `cm` |
| `nl` | Nederlands (Dutch) | Watch **`é ë ï ö ü`**, compound nouns, metric `cm` |
| `pl` | Polski (Polish) | Watch **Polish diacritics (`ąćęłńóśźżĄĆĘŁŃÓŚŹŻ`)** — many US display fonts lack `ł`/`ś`/`ż`! |
| `ja` | 日本語 (Japanese) | Requires CJK Japanese font (hiragana/katakana/kanji) + metric `cm` |
| `ko` | 한국어 (Korean) | Requires Hangul font + metric `cm` |
| `zh-CN` / `zh-TW` | 简体 / 繁體中文 | Requires matching SC/TC CJK font + metric `cm` |
| `ar` / `he` | العربية / עברית | **Automatic RTL layout** in Pixozy; requires Arabic/Hebrew-capable font |

> **Admin Setup Reminder**: In **Pixozy Admin → Settings → Storefront Languages (`设置 → 购物前台语言包`)**, enable the merchant's target store language (e.g. `de`) so system buttons, hints, and validation messages localize automatically on Shopify, Shoplazza, and Shopline.

---

## 2. Layer 1 — Universal Store CSV Localization Rules

### ✅ Translate into Target Language (Idiomatic Native Copy, Not Stiff Machine Translation)
- **`Title`**: Natural native e-commerce phrasing (e.g., EN `"Personalized Building Block Name Sign"` → DE `"Personalisiertes Bausteine-Namensschild"` / FR `"Plaque Prénom en Briques Personnalisée"`).
- **`Body (HTML)`**: Full localized selling copy, gift occasions, care instructions, personalization guide, and **metric dimensions (`cm` / `mm`)** for EU/JP/KR/CN markets (convert `50 x 60 in` → `127 × 152 cm`, or show `127 × 152 cm (50 × 60 Zoll)`).
- **`Option1..3 Name` & `Option1..3 Value`**: Translate variant names cleanly so buyers never see English `Size`/`Color`/`Small`/`Red` on a German storefront:
  - Example (`de`): `Größe` (`Klein` / `Mittel` / `Groß`), `Farbe` (`Rot` / `Blau` / `Rosa`).
  - Keep variant names 100% consistent with **Pixozy Campaign variant mapping**!
- **`Image Alt Text`, `Type`, `Tags`**: Fully translated into target language for local SEO.
- **`Handle`**: Clean ASCII lowercase slug in target language (`ä→ae`, `ö→oe`, `ü→ue`, `ß→ss`, e.g. `personalisiertes-bausteine-namensschild`; romanized/ASCII for `ja`/`ko`/`zh`/`ar`/`he`).

### 🚫 NEVER Translate or Reformat These CSV Fields
- **CSV Header Row** (`Handle`, `Title`, `Body (HTML)`, `Option1 Name`, `Option1 Value`, `Variant Price`, `Image Src`, `Image Position`...): MUST remain exact Shopify English column names!
- **`Published`**: MUST stay `TRUE` or `FALSE` (never `WAHR`/`FALSCH`).
- **`Variant Price` & `Variant Compare At Price` (Keep Exact Scraped Numbers — NO Currency Conversion!)**: Copy the **exact scraped numeric prices** directly from the reference page without exchange-rate conversion, strip currency symbols (`$`/`€`/`£`), and ALWAYS use **ASCII decimal dot** (`29.99`, **NEVER** German/French comma `29,99` and **NEVER** `29,99 €`!). Set `Published = FALSE` (Draft) so the merchant can adjust margins in store admin later if needed.
- **Baked-in Image Text Audit**: Check if any gallery detail image (size chart, `"How to Order"`, craft callouts, or hero sample caption) has hardcoded English text — regenerate or localize those images before publishing!

Run offline pre-flight CSV validation with `--target-locale` (zero network calls by default; add `--check-images` ONLY if explicitly requested):
```bash
python3 scripts/validate_store_csv.py ./product-import.csv \
  --target-locale de \
  --competitor-domains gossby.com,duckbe.com \
  --competitor-brands Gossby,Duckbe
```

---

## 3. Layer 2 — Translating Pixozy Tools Exported ZIPs (`123456` Encrypted → Extract → Translate → Re-Compress!)

Pixozy Tools exports artwork ZIPs encrypted with **WinZip AES-256 (default password `123456`)**.
> ⚠️ **NEVER re-zip with legacy `zip -P 123456` (ZipCrypto)** — Pixozy Admin's importer explicitly rejects legacy ZipCrypto (`flags & 1 && method !== 99`) and streaming data descriptors (`flags & 8`)! Always use `localize_pixozy_zip.py`, which decrypts `123456` natively (zero dependencies), protects internal structure, and re-compresses as genuine Pixozy-compatible **WinZip AE-2 (AES-256 `123456`)** (or unencrypted standard ZIP via `--encrypt-password none`).

### Automated 3-Step Tools ZIP Localization Workflow
```bash
# Step 1: Decrypt 123456 Tools ZIP and extract ONLY safe buyer-facing strings (pre-filling common POD terms)
python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py extract ./tools-export.zip \
  --target-locale de \
  --prefill-builtin \
  --out ./translations-de.json

# Step 2: Translate remaining empty "translation" fields in translations-de.json into idiomatic German

# Step 3: Apply translations, sync artwork + pixozy.schema + string conditions, optionally swap font,
#         re-compress with 123456 WinZip AES-256 (--encrypt-password auto), and auto-validate!
python3 ../pixozy-pod-model-builder/scripts/localize_pixozy_zip.py apply ./tools-export.zip \
  --translations ./translations-de.json \
  --target-locale de \
  --out ./tools-export-de.zip
```
*(If post-apply validation warns that a bundled font lacks `ÄÖÜäöüß`, pass `--replace-font uploads/pixozy/fonts/old.ttf=/path/to/full-latin.ttf` directly in Step 3!)*

### Safe vs Forbidden JSON Translation Matrix (Enforced Automatically by `localize_pixozy_zip.py`)

When translating an English Pixozy model ZIP (`uploads/custom/export/info.txt` or `artwork.json`) for a German/French/etc. store, **NEVER blindly run a full-JSON translator** — it will break conditions, hidden controls, and AI prompts! Follow this exact table:

| JSON Area | Action | Details & Examples |
| :--- | :---: | :--- |
| Buyer-facing field labels & hints (`title`, `individuation_text.title/remark/toggleTitle`, `individuation_image.title/toggleTitle`, `imageUpload.title/uploadRemark`, `base_option.text`, `clipart.title/placeholder`, `clipartGroup.title/placeholder`, `calendar.title`, `pixozy.schema.layers[].label`, `placeholder`, `helpText`) | **✅ Translate** | e.g. `"Front Name"` → `"Wunschname"`, `"Print Color"` → `"Druckfarbe"`, `"Upload Your Photo"` → `"Foto hochladen"` |
| Visible buyer option display names (`base_option.category.apidata[].name`, `clipart_categories[].list[].name`, `resource[[{category, list}]].name`, `config.option.options[].name`) | **✅ Translate** | e.g. `"Red"` → `"Rot"`, `"Add Gift Box"` → `"Geschenkbox hinzufügen"`. *(If any condition matches by option name string instead of numeric ID, update both identically!)* |
| Default canvas text & sample copy (`base_text.text`, `base_paragraph.text`, `tools.text`, `individuation_text.defaultValue`, `config.text.defaultValue`) | **✅ Translate** | e.g. `"DRIVE SAFE, I LOVE YOU"` → `"FAHR VORSICHTIG, ICH LIEBE DICH"`; always keep `base_text.text` synced with `tools.text` (Pixozy reads `base_text.text` first!) |
| Numeric/String Layer & Option IDs (`id`, `layer_id`, `tid`, `relation_id`, `valueCategoryId`, `valueDefault`, `dependsOnLayerId`, `watch_option`, `desired_value`, `optionIds`) | **🚫 NEVER Touch** | Translating or altering IDs breaks conditions, prices, and clipart switching |
| Pixozy Engine Enums (`type`, `hiddenControls`, `controlGroups[].slot`, `initialFit`, `containAlign`, `acrylicPreset.preset`, `highlightIcon`, `condition.action`, `operator`) | **🚫 NEVER Touch** | Must stay exact Pixozy schema keywords (`"option"`, `"image"`, `"show"`, `"bottom-center"`, `"warmLed"`, etc.) |
| AI Upload Photo Token `{当前上传图片}` & `promptInputs[].token` | **🚫 NEVER Translate Token** | `{当前上传图片}` is a Pixozy runtime constant! Keep `aiProcessing.prompt` / `orderedProcessing.prompt` in clear English (best image model accuracy) and keep `{token}` matching `promptInputs[].token` 1:1 |
| ZIP File Paths (`/uploads/...`) | **🚫 Keep ASCII** | Avoid spaces/diacritics in filenames; keep exact matching paths |

---

## 4. Layer 3 — Bundled Font Glyph Coverage & Text Overflow (Critical!)

1. **Bundled Font Diacritic / Script Audit**:
   - Many English display fonts omit German `Ä Ö Ü ä ö ü ß`, French `é è ê ç œ`, Spanish `ñ ¿ ¡`, Polish `ą ć ę ł ń ó ś ź ż`, or CJK/Arabic/Hebrew glyphs — producing ugly `□□` boxes on buyer previews and factory prints!
   - Always run the automated **SFNT `cmap` Unicode glyph check** with `--target-locale`:
     ```bash
     python3 ../pixozy-pod-model-builder/scripts/diagnose_and_fix_pixozy_zip.py ./model-de.zip --target-locale de
     ```
   - If any bundled `.ttf`/`.otf` font reports missing glyphs for the target locale, **replace it with a full Latin-Extended / Google Fonts / SIL OFL font** covering that script (e.g., `Montserrat`, `Playfair Display`, `Fredoka`, `Noto Sans`, `Noto Serif`, `Noto Sans JP/KR/SC/Arabic/Hebrew`) BEFORE packing!
2. **Text Expansion & Layout Fit (+20–35% Buffer)**:
   - German, French, Spanish, and Polish phrases are typically **20–35% longer** than English (e.g. `"Drive Safe"` = 10 chars vs `"Fahr vorsichtig"` = 15 chars; `"Personalized"` vs `"Personalisiert"`).
   - Check curved text (`ellipseArc`) `radiusX`/`radiusY`/`fontSize` and straight text box `width` so translated headlines and longer local names never clip or collide with borders.

---

## 5. Layer 4 — Localized Visual QA Test Matrix (Phase 5 Add-On)

In addition to the standard 6-point Visual QA and Size×Color matrix, always test **locale-specific boundary inputs** on the live storefront:

| Target Locale | Mandatory Boundary Test Inputs |
| :--- | :--- |
| `de` (German) | `LUKAS`, `MÜLLER`, `JÜRGEN`, `SOPHIE-MARIE`, `STRAẞE` (verify `ÄÖÜß` crisp rendering, zero tofu boxes, no overflow) |
| `fr` (French) | `CHLOÉ`, `NOËL`, `FRANÇOIS`, `CŒUR` (verify `éëçœ` & apostrophes `L'AMOUR`) |
| `es` (Spanish) | `SOFÍA`, `IÑAKI`, `JOSÉ MARÍA`, `¡TE AMO!` |
| `pl` (Polish) | `MICHAŁ`, `MAŁGORZATA`, `ŁUKASZ`, `ŻÓŁĆ` |
| `ja` / `ko` / `zh` | Native characters + mixed Latin (`さくら`, `민준`, `小美 & Leo`) |
| `ar` / `he` | Native RTL string (`أحمد`, `דוד`) + verify RTL form alignment in Pixozy Storefront |
