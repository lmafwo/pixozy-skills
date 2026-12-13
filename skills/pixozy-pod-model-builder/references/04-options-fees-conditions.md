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

## 4. Linked Palettes & Clipart Group Follow
- **Palette Color Link**: Automatically maps a source option selection to a target color palette (with fallback palette when unmatched).
- **Clipart Group Follow**: Maps a source clipart category to a target category while preserving option index position across category switches.
- **Additional Product Layer (`type: "product"`)**: Binds an add-on Shopify/independent-store product so selecting it adds a second cart line automatically.
