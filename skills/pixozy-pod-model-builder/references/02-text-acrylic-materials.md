# 02 · Text, Acrylic, Embroidery & Special Material Effects

## 1. Standard & Centered Text Layer (`type: "text"`)

When `tools.textAlign === "center"`, Pixozy uses `tools.left` directly as the SVG `text-anchor="middle"` X coordinate and `tools.top` as the vertical center Y coordinate.
- Centered on a `1600×1600` canvas → set `left: 800, originX: "center", originY: "center"`.
- Left-aligned → set `left: <leftEdgeX>, textAlign: "left", originX: "left", originY: "center"`.

```json
{
  "id": 501,
  "layer_id": 501,
  "pid": 0,
  "type": "text",
  "title": "Couple Names",
  "index_layer": 6,
  "index_preview": 6,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "tools": {
    "type": "text",
    "left": 800,
    "top": 1080,
    "width": 640,
    "height": 54,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "center",
    "originY": "center",
    "text": "EMMA & LUCAS · 2026",
    "fontSize": 32,
    "fontFamily": "Noto Sans",
    "fontUrl": "/uploads/pixozy/fonts/noto-sans.ttf",
    "fill": "#ffffff",
    "strokeEnable": true,
    "stroke": "#261106",
    "strokeWidth": 2,
    "shadowEnabled": true,
    "shadowColor": "#1b0b04",
    "shadowX": 0,
    "shadowY": 3,
    "shadowBlur": 4,
    "textAlign": "center",
    "letterSpacing": 3
  },
  "property": {
    "base_text": {
      "text": "EMMA & LUCAS · 2026",
      "option": 1,
      "scaleOn": true,
      "fixedWidth": 640,
      "renderToCanvas": true,
      "renderToMirrorCanvas": true,
      "previewShow": true
    },
    "individuation_text": {
      "option": 1,
      "title": "Couple Names & Year",
      "inputType": 1,
      "inputParse": 1,
      "inputLimit": 36,
      "placeholder": "EMMA & LUCAS · 2026",
      "requiredOn": false
    }
  }
}
```

> **Critical Real-Engine Text Contract Rules (Avoid Silent Drops!)**:
> - **ALWAYS set `individuation_text.inputType`** as an integer (`1`=text, `2`=number, `3`=date, `4`=english, `5`=time) whenever `individuation_text` is present with `option: 1`! Omitting `inputType` causes Pixozy Admin's `TextLayerForm` to return `null` — **no text input box appears in the preview form**!
> - **ALWAYS use `individuation_text.inputLimit` & `inputMinLength`** (NEVER `maxLen` / `maxLength` / `minLength`, which Pixozy's importer silently drops).
> - **ALWAYS set `base_text.text` + `base_text.option: 1`** (NEVER `defaultText`). Add `scaleOn: true` + `fixedWidth` to auto-shrink long buyer names cleanly within a plaque or flourish zone.
> - **Outer Stroke & Shadow**: Ordinary text layers MUST set **`tools.strokeEnable: true`** alongside `tools.stroke` + `tools.strokeWidth > 0`, otherwise Pixozy's importer silently discards the stroke! Drop shadows use `tools.shadowEnabled: true`, `shadowColor`, `shadowX`, `shadowY`, `shadowBlur`.

### Additional Text Capabilities
- **Gradient Fill (`tools.fillGradient`)**: Static continuous linear gradient on ordinary single-line text (cannot combine with `curveEnable`/`ellipseArc`, `effects`, `backgroundEnabled`, or buyer color control):
  ```json
  "fillGradient": {
    "type": "linear",
    "units": "percentage",
    "x1": 0, "y1": 0, "x2": 1, "y2": 0,
    "stops": [
      { "offset": 0, "color": "#f59e0b", "alpha": 1 },
      { "offset": 1, "color": "#ec4899", "alpha": 1 }
    ]
  }
  ```
  Rules: `x1/y1/x2/y2` in `0..1` (not identical start/end), `stops.length >= 2`, `offset` and `alpha` in `0..1`, `color` `#rrggbb`. Also supports `tools.fillAlpha` and `tools.strokeAlpha`.
- **10-Point Warp**: `tools.warp` (cannot combine with `curveEnable`, `ellipseArc`, `skewEnable`, `shadowEnabled`, `effects`, `strokeWidth > 0`, `letterSpacing !== 0`).
- **Vertical Text**: `tools.vertical: true` (can consume single-line text via `property.anotherLayer.layer`).
- **Pattern-Filled Text**: `property.base_text.backgroundEnabled: true` + `backgroundUrl` (or bound image layer).

---

## 2. Curved Elliptical Text (`ellipseArc`)

Pixozy renders true SVG `<textPath>` curved text ONLY when **`tools.curveEnable: true`** AND **`tools.ellipseArc`** are both set.

### Exact Angle & Coordinate Math (Critical!)
- **`0°` = 12 o'clock (top center)**: point is `(left, top - radiusY)`.
- **`180°` = 6 o'clock (bottom center)**: point is `(left, top + radiusY)`.
- Positive `sweepAngle` goes clockwise; negative goes counter-clockwise.

**Formula for Top Upward Arch** (text centered at `(cx, targetY)`):
- `left = cx`
- `top = targetY + radiusY`
- `startAngle = -24`, `sweepAngle = 48` (adjust magnitude `20..50` for arch width)

**Formula for Bottom Smile Arch** (text centered at `(cx, targetY)`):
- `left = cx`
- `top = targetY - radiusY`
- `startAngle = 204`, `sweepAngle = -48` (sweeps left-to-right across the bottom!)

```json
"tools": {
  "type": "text",
  "left": 800,
  "top": 1090,
  "width": 760,
  "height": 110,
  "originX": "center",
  "originY": "center",
  "text": "Drive Safe, My Love",
  "fontSize": 64,
  "fontFamily": "School Times Serif",
  "fontUrl": "/uploads/pixozy/fonts/pillow-school-times.otf",
  "fill": "#3b2213",
  "textAlign": "center",
  "curveEnable": true,
  "ellipseArc": {
    "radiusX": 1120,
    "radiusY": 540,
    "startAngle": -24,
    "sweepAngle": 48,
    "minFontSize": 32,
    "overflow": "visible"
  }
}
```
> Constraint: `ellipseArc` cannot be combined with `tools.effects` (embroidery/metal/laser) or `tools.warp` or `tools.vertical`.

---

## 3. Acrylic Sheet & LED Night Light (`base_text.acrylicPreset`)

Pixozy has **4 native acrylic preview presets**. Glow & edge highlights render **ONLY in preview**; production & mirror-production SVGs automatically strip glow/highlights while preserving slot mounting & pattern clipping!

**Prerequisite**: Enable pattern fill (`backgroundEnabled: true` + `backgroundUrl` or linked image layer) on straight (non-curved) text.

### The 4 Native Presets

| Preset (`preset`) | `mountToBase` | `edgeWidth` | `edgeColor` | `edgeOpacity` | `glowOpacity` | `glowColor` | `glowBlur` | Best For |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `"warmLed"` | `false` | `1.6` | `#ffffff` | `0.72` | `0.36` | `#fff3cf` | `9` | Warm LED acrylic sign |
| `"mountedWarmLed"` | `true` | `2.05` | `#ffdfac` | `0.86` | `0.026` | `#fff3cf` | `3.2` | Slotted wooden LED base night light |
| `"coolLed"` | `false` | `1.6` | `#ffffff` | `0.76` | `0.32` | `#dff3ff` | `8.5` | Ice-blue / cool white LED acrylic |
| `"noLight"` | `false` | `1.4` | `#ffffff` | `0.62` | `0` | `#ffffff` | `0` | Clear unlit acrylic plaque |

Validation bounds:
- `edgeWidth`: `0.2 .. 8`
- `edgeOpacity`, `glowOpacity`: `0 .. 1`
- `glowBlur`: `0 .. 32`
- `edgeColor`, `glowColor`: 6-digit hex `#rrggbb`

```json
"property": {
  "base_text": {
    "title": "Acrylic Name",
    "text": "MOM",
    "option": 1,
    "requiredOn": true,
    "backgroundEnabled": true,
    "backgroundUrl": "/uploads/pixozy/nightlight/floral-pattern.png",
    "acrylicPreset": {
      "enabled": true,
      "preset": "mountedWarmLed",
      "mountToBase": true,
      "edgeWidth": 2.05,
      "edgeColor": "#ffdfac",
      "edgeOpacity": 0.86,
      "glowOpacity": 0.026,
      "glowColor": "#fff3cf",
      "glowBlur": 3.2
    },
    "renderToCanvas": true,
    "renderToMirrorCanvas": true,
    "previewShow": true
  },
  "individuation_text": {
    "option": 1,
    "inputType": 1,
    "inputParse": 1,
    "inputLimit": 20,
    "title": "Acrylic Name"
  }
}
```

> For **clear acrylic photo plaques** (e.g., Polaroid car visor clips or crystal blocks), pair your mockup background (`renderToCanvas: false`) with a subtle translucent glass backing (`renderToCanvas: false`) and a diagonal specular reflection overlay PNG on top (`renderToCanvas: false`).

---

## 4. 3D Embroidery (`tools.effects` + `tools.embroideryThreads`)

Pixozy supports 5 native embroidery crafts (`satin`, `puff3d`, `tatami`, `chenille`, `metallicThread`) with inline procedural thread tiles so models work offline across store imports.

### Curated POD Thread Swatches
`#f4eee0` (Cream), `#d9ccb8` (Oatmeal), `#8f5634` (Caramel), `#6e8571` (Sage), `#5f7d95` (Dusty Blue), `#6e1f2d` (Burgundy), `#1d2d44` (Navy), `#1c1e21` (Charcoal), `#e8b4bc` (Blush Pink), `#b32d2e` (Vintage Red), `#4a593d` (Olive), `#c8a24a` (Champagne Gold), `#bcc4ce` (Silver Thread), `#a87654` (Antique Bronze).

```json
"tools": {
  "type": "text",
  "left": 800,
  "top": 780,
  "width": 520,
  "height": 140,
  "originX": "center",
  "originY": "center",
  "text": "MAMA",
  "fontSize": 96,
  "fontFamily": "School Times Serif",
  "fontUrl": "/uploads/pixozy/fonts/pillow-school-times.otf",
  "fill": "#c8a24a",
  "textAlign": "center",
  "embroideryThreads": {
    "face": ["#c8a24a", "#f4eee0", "#e8b4bc"],
    "edge": "#8f5634"
  },
  "effects": [
    {
      "type": "texture",
      "preset": "embroidery-v1",
      "url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAA7klEQVR4nKWTsQpGUBiGz8VSymIhYrEoxS1QymJRiluglMVCxGJRijt4/75vtJz0T0/v+wyn3s4nnufBvu9omgZxHMPzPCZl6mVe1HWNKIrgui6T8rZtuO+bKfPCtm2EYYiqqrAsC67rYlKmXuZFWZaYpgnneTIpB0EA0zSZMi+O48A4jiiKAr7vwzAMJmXqZV7kec7D6LrOpDwMAw9ElHmhaRocx0GWZej7Huu6MilTL/MiTVN0XYd5npmULcuCqqpMmRc0TNu2SJKEh1EUhUmZepkXX198+/83+Lr62///D77+vLf//xa+Xt/b/wBZ2v0fxuGYIwAAAABJRU5ErkJggg==",
      "width": 16,
      "height": 16,
      "angle": 0,
      "scale": 0.78,
      "opacity": 0.56,
      "blendMode": "luminosity"
    },
    { "type": "stack", "position": "back", "angle": 225, "offset": 0.9, "layers": 2, "overlay": { "color": "#ffffff", "alpha": 0.42 } },
    { "type": "stack", "position": "back", "angle": 45, "offset": 1.6, "layers": 4, "overlay": { "color": "#000000", "alpha": 0.52 } },
    { "type": "shadow", "angle": 45, "offset": 2.2, "blur": 2.4, "color": "#000000", "alpha": 0.36 }
  ]
}
```
> Constraint: Embroidery `effects` apply to ordinary single-line text only (not combined with `curveEnable` or `ellipseArc`).

---

## 5. 3D Extruded Text (`base_text.textDepth`), Metallic/Laser & Ring Inner Engraving

### 5A. Native 3D Extruded Text (`base_text.textDepth`)

For real-time metallic, glossy, matte, or flat 3D extruded lettering (works on both straight and curved `ellipseArc` text — no AI wait time; ideal when letters sit on a solid plaque/frame rather than needing AI die-cut welding):

```json
"property": {
  "base_text": {
    "text": "Graham",
    "option": 1,
    "textDepth": {
      "material": "metal",
      "depth": 12,
      "bevel": 4,
      "angle": 125,
      "light": 315,
      "side": "#7a5210",
      "sideMode": "fixed",
      "production": false
    },
    "renderToCanvas": true,
    "renderToMirrorCanvas": true,
    "previewShow": true
  }
}
```

**Strict Schema Bounds (`packages/pod-schema/src/text-depth.ts`)**:
- `depth`: finite number in `1 .. 35` (% of font size, required).
- `angle`: finite number in `0 .. 360` (extrusion direction in degrees, required).
- `side`: 6-digit hex `#rrggbb` sidewall color (required).
- `sideMode` (optional): `"auto"` (auto-derives darker sidewall from active face fill) or `"fixed"` (uses exact `side`).
- `material` (optional): `"plain"` | `"matte"` | `"gloss"` | `"metal"`.
- `bevel` (optional): finite number in `0 .. 8`.
- `light` (optional): finite number in `0 .. 360`.
- `production`: boolean (required — set `false` for pure flat vector laser/UV production glyphs, `true` to bake 3D extrusion into production SVG).
- **Incompatibilities**: Cannot combine `textDepth` with `backgroundEnabled`, `tools.effects`, `tools.shadowEnabled`, `tools.warp`, `tools.ringSurface`, `tools.vertical`, `tools.embroideryThreads`, or `ellipseArc.inkFrame`.

### 5B. Metallic/Laser Presets & Ring Inner Engraving

- **Metallic & Laser Engraving**: Uses `tools.effects` native presets (embedded metallic/laser texture + stack + shadow) on ordinary text layers. Merchants can also fine-tune color, substrate, and depth in Pixozy Editor after import.
- **Ring Inner-Surface Engraving (`tools.ringSurface`)**: Curves & adds inner-rim metallic light shading in **preview only**; normal & mirrored **production SVGs automatically flatten to pure glyphs** and reject overflow/missing glyphs.
