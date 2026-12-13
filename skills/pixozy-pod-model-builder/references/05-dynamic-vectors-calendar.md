# 05 · Dynamic & Native Vector Engines (Calendar, Jewelry, Map, Moon, Star)

## 1. Native Calendar Layer (`type: "calendar"`)

Renders a crisp vector monthly calendar with a selectable Valentine/anniversary highlight icon and independent per-part colors.

```json
{
  "id": 501,
  "layer_id": 501,
  "pid": 0,
  "type": "calendar",
  "title": "Anniversary / Valentine Date",
  "index_layer": 8,
  "index_preview": 8,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "tools": {
    "type": "calendar",
    "left": 916,
    "top": 1052,
    "width": 252,
    "height": 222,
    "angle": 0,
    "scaleX": 1,
    "scaleY": 1,
    "opacity": 1,
    "originX": "left",
    "originY": "top",
    "fontFamily": "Noto Sans",
    "fontUrl": "/uploads/pixozy/fonts/noto-sans.ttf",
    "fill": "#ffffff"
  },
  "property": {
    "calendar": {
      "title": "Select Special Date",
      "requiredOn": false,
      "option": 1,
      "personalization": 1,
      "selectedDate": "2026-02-14",
      "locale": "en-US",
      "firstDayOfWeek": 0,
      "weekdayDisplayType": 0,
      "textCase": 0,
      "yearMonthCombined": true,
      "separatorEnabled": true,
      "separatorColor": "rgba(255,255,255,0.45)",
      "highlightEnabled": true,
      "highlightIcon": "heart",
      "iconFilled": true,
      "iconColor": "#f43f5e",
      "partColorsEnabled": true,
      "monthNameFontColor": "#fef3c7",
      "yearFontColor": "#fef3c7",
      "weekdayFontColor": "#fda4af",
      "dateFontColor": "#ffffff",
      "selectedFontColor": "#ffffff"
    }
  }
}
```

### Valid `highlightIcon` Values
`"heart"` | `"circle"` | `"rect"` | `"custom"` | `"customImage"`.
- Optional date rules: supports `day`, `month`, `year`, `datetime`, date ranges, min/max boundaries, disabled weekdays, and disabled month days.
- Date text layers also support Roman numerals (`XXIX.II.MMXXIV`) via `textDataFormat` / `dateFormats`.

---

## 2. Custom Jewelry Chain Engine (`jewelry-chain`)

Supports custom name necklaces, engraved bars, birthstones, and charms with **preview vs laser-cut production separation** (decorative chains appear in buyer preview; cutout production outputs clean manufacturing glyphs/connectors).

- **Presets**: `'side-name-drop'`, `'center-name'`, `'multi-name'`, `'bracelet-bar'`, `'bracelet-name'`
- **Chain Styles**: `'cable'`, `'box'`, `'snake'`, `'bead'`
- **Finishes**: `'gold'`, `'silver'`, `'roseGold'`
- **Metallic Weights**: `'delicate'`, `'classic'`, `'bold'`

---

## 3. Map, Moon Phase, Star Map & QR Code

- **Map (Mapbox)**: Supports `bearing`, `pitch`, `snapshotWidth`, `snapshotFit`, centered pin, required map style, `initialViewportOnly`, and derived text bindings (short address, city/country, paired lat/lng coordinates, fixed decimal precision).
- **Moon Phase (`tools.imageMoonPhase`)**: Supports continuous SVG, 8-image, and 16-image moon phases bound to a visible date input (`dateSourceLayerId`). Bundle moon phase assets inside the ZIP under `/uploads/...` (never rely on third-party hotlinks).
- **Star Map**: Binds to date + map location, keeping default time, coordinates, grid, and constellation styling.
- **QR Code**: Supports fixed URLs, conditional sources, or buyer-entered links (validates full URL & UTF-8 length). For music gifts, use standard song link QR (`linkQrLayerId`) rather than third-party trademarked Spotify Codes on commercial merchandise.

---

## 4. 13+ Native Vector Pattern Engines

Pixozy renders these dynamically from buyer inputs on image layers (`tools.image*` configs) with matching preview and production SVG output:
1. Memorial Clock (`clock`)
2. Soundwave (`soundwave`)
3. Morse Code (`morse-code`)
4. Zodiac Constellation (`zodiac`)
5. Heartbeat / ECG (`heartbeat`)
6. Barcode / Code 128 (`barcode`)
7. Coordinates Plaque (`coordinates`)
8. Birth Stats Card (`birth-stats`)
9. Roman Numeral Plaque (`roman-numeral`)
10. Birthstone (`birthstone`)
11. Pet Paw Tag (`pet-paw`)
12. Monogram / Family Crest (`monogram`)
13. Varsity Crest (`varsity-crest`)
