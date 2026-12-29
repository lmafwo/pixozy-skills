# 04 · Options, Additional Fees (附加费), Quantities & Conditions

## 1. Option Layer with Additional Fees (`priceOn: true`)

Use `type: "option"` to drive variant styles, upsells, gift boxes, LED bases, or extra charms — with **server-validated per-option pricing**.

```json
{
  "id": 201,
  "layer_id": 201,
  "pid": 0,
  "type": "option",
  "title": "Upgrade Base & Gift Box",
  "index_layer": 2,
  "index_preview": 2,
  "visible": 1,
  "selectable": 1,
  "open": 1,
  "tools": { "type": "option", "left": 0, "top": 0, "width": 0, "height": 0 },
  "property": {
    "base_option": {
      "text": "Choose LED Base Upgrade",
      "requiredOn": true,
      "priceOn": true,
      "price": {
        "value": [
          { "id": 20001, "price": 0 },
          { "id": 20002, "price": 4.99 },
          { "id": 20003, "price": 8.99 }
        ]
      },
      "category": {
        "value": 2001,
        "valueDefault": 20001,
        "showType": 1,
        "placeholder": "",
        "apidata": [
          {
            "id": 20001,
            "relation_id": 2001,
            "name": "Standard Clear Acrylic",
            "type": "addition",
            "color": "",
            "price": 0,
            "order": 1,
            "origin_image": "/uploads/pixozy/nightlight/opt-standard.jpg",
            "thumb_image": "/uploads/pixozy/nightlight/opt-standard.jpg"
          },
          {
            "id": 20002,
            "relation_id": 2001,
            "name": "Warm LED Walnut Base (+$4.99)",
            "type": "addition",
            "color": "",
            "price": 4.99,
            "order": 2,
            "origin_image": "/uploads/pixozy/nightlight/opt-warm-led.jpg",
            "thumb_image": "/uploads/pixozy/nightlight/opt-warm-led.jpg"
          },
          {
            "id": 20003,
            "relation_id": 2001,
            "name": "LED Base + Velvet Gift Box (+$8.99)",
            "type": "addition",
            "color": "",
            "price": 8.99,
            "order": 3,
            "origin_image": "/uploads/pixozy/nightlight/opt-giftbox.jpg",
            "thumb_image": "/uploads/pixozy/nightlight/opt-giftbox.jpg"
          }
        ]
      }
    }
  }
}
```

### Pricing Integrity Rules
- Keep `price.value[].id` and `price.value[].price` **100% synchronized** with `category.apidata[].id` and `category.apidata[].price`.
- All option IDs (`id`) must be positive integers unique within the option layer.
- Prices must be non-negative numbers (`>= 0`). Storefront checkout recalculates fees server-side from these stored unit prices.

---

## 2. Multi-Select & Independent Per-Option Quantity (多选 + 独立加量计费)

Great for **extra birthstones, additional charms, gift bags, or multi-pet icons**:

```json
"property": {
  "base_option": {
    "text": "Add Extra Birthstone Charms",
    "requiredOn": false,
    "multiple": true,
    "allowEmpty": true,
    "minSelections": 0,
    "maxSelections": 3,
    "priceOn": true,
    "price": {
      "value": [
        { "id": 30001, "price": 2.99 },
        { "id": 30002, "price": 3.50 }
      ]
    },
    "quantity": {
      "optionIds": [30001, 30002],
      "minTotal": 0,
      "maxTotal": 5
    },
    "category": {
      "value": 3001,
      "valueDefaultIds": [],
      "showType": 1,
      "apidata": [
        { "id": 30001, "relation_id": 3001, "name": "Heart Charm (+$2.99)", "type": "addition", "price": 2.99, "order": 1, "origin_image": "/uploads/pixozy/jewelry/charm-heart.png", "thumb_image": "/uploads/pixozy/jewelry/charm-heart.png" },
        { "id": 30002, "relation_id": 3001, "name": "Birthstone (+$3.50)", "type": "addition", "price": 3.50, "order": 2, "origin_image": "/uploads/pixozy/jewelry/charm-stone.png", "thumb_image": "/uploads/pixozy/jewelry/charm-stone.png" }
      ]
    }
  }
}
```
> Notice: When `multiple: true`, use `category.valueDefaultIds` (array of IDs) instead of `category.valueDefault` (single ID).

---

## 3. Conditional Layer Visibility (`property.condition`)

Show or hide any image, text, option, or mockup layer dynamically based on a buyer's option selection:

```json
"property": {
  "individuation_image": {
    "option": 0,
    "renderToCanvas": true,
    "renderToMirrorCanvas": true,
    "previewShow": true
  },
  "condition": {
    "type": 2,
    "loadOn": false,
    "layers": {
      "action": "show",
      "options": [
        {
          "watch_option": 201,
          "desired_value": [20002, 20003]
        }
      ]
    }
  }
}
```
- `watch_option`: integer `id` / `layer_id` of the controlling `option` layer.
- `desired_value`: array of option item IDs from `apidata[].id` that trigger `action` (`"show"` or `"hide"`).
- Multiple conditions in `options[]` can specify `"combination_operator": "and"` or `"or"`.

---

## 3B. Tiered Photo-Count Upsell Blueprint (e.g. 6 Photos vs 12 Photos +$4.99)

Because individual `imageUpload` (`option: 3`) layers do not carry their own price field in Pixozy, **tiered multi-photo pricing** (such as a 6-frame Ferris Wheel offering `6 Photos` base / `+$X` vs `12 Photos Double-Sided +$4.99`, or 3-tier `Blank Frame $0` / `6 Photos +$2.99` / `12 Photos +$4.99`) is built by pairing **1 paid `option` layer (`priceOn: true`)** with **conditional `imageUpload` layers (`condition` + `clearOnHide: true`)**:

1. **Controlling Paid Option Layer (`id: 301`, `index_preview: 1`, top of buyer form)**:
   ```json
   {
     "id": 301,
     "layer_id": 301,
     "pid": 0,
     "type": "option",
     "title": "Photo Package (6 vs 12 Photos)",
     "index_layer": 15,
     "index_preview": 1,
     "visible": 1,
     "selectable": 1,
     "open": 1,
     "tools": { "type": "option", "left": 0, "top": 0, "width": 0, "height": 0 },
     "property": {
       "base_option": {
         "text": "Choose Photo Quantity",
         "requiredOn": true,
         "priceOn": true,
         "price": {
           "value": [
             { "id": 8001, "price": 0 },
             { "id": 8002, "price": 4.99 }
           ]
         },
         "category": {
           "value": 800,
           "valueDefault": 8001,
           "showType": 2,
           "placeholder": "",
           "apidata": [
             { "id": 8001, "relation_id": 800, "name": "6 Photos (Single-Sided)", "type": "addition", "color": "", "price": 0, "order": 1 },
             { "id": 8002, "relation_id": 800, "name": "12 Photos (Double-Sided +$4.99)", "type": "addition", "color": "", "price": 4.99, "order": 2 }
           ]
         }
       }
     }
   }
   ```
   > **Need to charge for 6 photos too?** Set `8001` price to e.g. `2.99` (and optionally add a `8000` `"Blank Frame (No Photos)"` at `0`, placing `watch_option: 301, desired_value: [8001, 8002]` on Photos 1–6 and `[8002]` on Photos 7–12).

2. **Front Photos 1–6 (`id: 201..206`, `index_preview: 2..7`)**: Always visible (or conditioned on `[8001, 8002]` in a 3-tier model), with `tools.imagePerspective` for live 3D preview on the front view.

3. **Extra Back-Side Photos 7–12 (`id: 207..212`, `index_preview: 8..13`) — Conditional + `clearOnHide: true`**:
   ```json
   {
     "id": 207,
     "layer_id": 207,
     "pid": 0,
     "type": "image",
     "title": "Back Photo (7/12)",
     "index_layer": 9,
     "index_preview": 8,
     "visible": 1,
     "selectable": 1,
     "open": 0,
     "url": "/uploads/pixozy/ferris-wheel/sample-1.jpg",
     "tools": {
       "type": "image",
       "left": 160, "top": 24, "width": 240, "height": 180,
       "angle": 0, "scaleX": 1, "scaleY": 1, "opacity": 1,
       "originX": "left", "originY": "top",
       "src": "/uploads/pixozy/ferris-wheel/sample-1.jpg",
       "strokeWidth": 0
     },
     "property": {
       "individuation_image": {
         "option": 3,
         "renderToCanvas": true,
         "renderToMirrorCanvas": true,
         "previewShow": false
       },
       "imageUpload": {
         "type": 2,
         "title": "Back Photo (7/12)",
         "uploadRemark": "Back-side photo 1 of 6 (for 12-photo double-sided option).",
         "requiredOn": true,
         "clearOnHide": true,
         "cropMode": "fixed",
         "cropAspectRatio": 1.3333,
         "initialFit": "cover"
       },
       "condition": {
         "type": 2,
         "loadOn": false,
         "layers": {
           "action": "show",
           "options": [{ "watch_option": 301, "desired_value": [8002] }]
         }
       }
     }
   }
   ```

**Why Every Flag Matters**:
- **`condition` (`action: "show"`, `desired_value: [8002]`)**: When the buyer selects `6 Photos`, Back Photos 7–12 stay hidden, do NOT trigger `requiredOn` checkout blocks, are excluded from factory production (6 print images), and charge `$0`. Selecting `12 Photos (+$4.99)` reveals all 6 back upload slots, outputs all 12 print images, and adds `$4.99` server-side at checkout!
- **`clearOnHide: true` (Critical!)**: Automatically clears any back-side uploads if the buyer switches from `12 Photos` back down to `6 Photos`. *(If you set `condition.scope: "control"`, real Pixozy schema hard-requires `clearOnHide: true` on an `imageUpload` layer and rejects import otherwise.)*
- **`previewShow: false, renderToCanvas: true` + ZERO-OVERLAP Production Placement (Critical!)**: Keeps the front 3D Ferris Wheel preview clean while still outputting all 12 cropped photos to the factory print sheet. **NEVER place `previewShow: false` Back Photos on coordinates that overlap Front Photos (`renderToCanvas: true`)!** Place them in clear empty margins on the canvas (e.g. on a `1600×1600` canvas where Front Photos span `y=262..1349`, put Back Photos `7..9` in the top margin `y=24..204`, `x=160/680/1200`, `240×180`, and Back Photos `10..12` in the bottom margin `y=1396..1576`, `x=160/680/1200`, `240×180` → **0px production overlap**). `validate_pixozy_zip.py` now automatically detects overlapping non-mutually-exclusive production uploads. *(If the merchant wants live 3D preview on BOTH front and back views, create 2 store variants `6 Photos` vs `12 Photos (+$4.99)` and bind a 1-side artwork vs 2-side Front+Back artwork in the Pixozy Campaign.)*

---

## 4. Linked Palettes & Clipart Group Follow
- **Palette Color Link**: Automatically maps a source option selection to a target color palette (with fallback palette when unmatched).
- **Clipart Group Follow**: Maps a source clipart category to a target category while preserving option index position across category switches.
- **Additional Product Layer (`type: "product"`)**: Binds an add-on Shopify/independent-store product so selecting it adds a second cart line automatically.
