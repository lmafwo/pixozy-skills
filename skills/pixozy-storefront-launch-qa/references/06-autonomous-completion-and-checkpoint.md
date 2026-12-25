# 06 · Goal-Driven Autonomous Completion, 10+ Product Batch Pipeline & Checkpoint Resume Protocol

A common failure in AI browser/storefront automation is **stopping halfway** — finishing only Phase 2 CSV generation, stopping at Product 4 of a 10-product batch to ask *"Should I continue the remaining 6?"*, or abandoning a task after the first minor UI/validation glitch.

This protocol enforces **true Goal-Driven Completion (`COMPLETED` vs `BLOCKED_WITH_CHECKPOINT`)**, slashes per-product token & turn overhead so **10+ product batches complete in a single pass**, isolates per-item failures so one bad URL never halts the rest of the batch, and provides a workspace-local checkpoint (`./.pixozy-launch-state.json`) for zero-duplicate resume.

---

## 1. Two Valid End States Only (绝不允许“做到一半交差”)

Every end-to-end launch request MUST finish in **one of ONLY two explicit states**:

1. **`COMPLETED` (真正完成)**:
   - Every requested product (`1..N`, or every non-blocked product in a batch) has passed **Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 (all 6 Visual QA gates verified with live evidence) → Phase 5.5 (`REF_TAB` + `PREVIEW_TAB` + popups auto-closed, 0 temporary product tabs remaining)**.
   - Workspace checkpoint `./.pixozy-launch-state.json` is deleted cleanly.
   - Final report lists each product's handle, clickable storefront preview URL, status, any auto-applied defaults, and the 1-line `Chrome 标签清理` receipt.
2. **`BLOCKED_WITH_CHECKPOINT` (仅限 5 类硬阻塞，且必须落盘断点)**:
   - Only allowed when hitting one of the **5 Hard Blockers** below.
   - All completed phases, created handles/IDs, `tab_ledger`, and exact `next_step` + `blocker` are persisted to `./.pixozy-launch-state.json`, so the merchant simply resolves the single blocker (e.g., scans login QR) and replies **"继续"** to resume cleanly from the exact next step with zero duplicate imports.

---

## 2. Hard Stop Whitelist vs Forbidden Pseudo-Blockers (停机白名单)

### ✅ ONLY 5 Legitimate Reasons to Pause / Stop Mid-Task
1. **Human Auth / Anti-Bot Gate**: Store admin / Pixozy login expired, 2FA/SMS/QR verification, or CAPTCHA (NEVER invent passwords or bypass anti-bot gates).
2. **Missing Non-Inferable Input or Unapproved Irreversible Action**: No target store admin URL provided, or the action requires explicit merchant sign-off (switching live `Published=TRUE` when not pre-authorized, deleting existing live products, or payment/billing charges).
3. **Unrecoverable Platform / Account Failure**: Store account lacks permission/plan quota, Pixozy Tools Chrome extension is not installed/enabled, or upstream platform 5xx persists after 3 retries.
4. **Bounded Retry Cap Exhausted**: The exact same step failed after **3 distinct recovery attempts** (changing strategy/selector/wait, never blindly clicking the exact same failing call 3 times), OR Phase 5 visual QA still fails after **2 closed-loop repair rounds** (prevent infinite token burn → checkpoint + suggest `collect_pixozy_feedback.py --submit-pixozy`).
5. **User Explicitly Cancels / Pauses**.

### 🚫 FORBIDDEN Mid-Task Stops (NEVER Pause for These!)
- **NO Anti-Self-Throttling Stops**: NEVER stop at product 3 or 4 of a 10-product batch to summarize progress and ask *"Should I proceed with the remaining 6?"* Drive straight through `1..N` silently until all items finish!
- **NO Phase-Handoff Stops**: NEVER stop after Phase 2 CSV generation, Phase 3 admin import, or Phase 4.1 ZIP export to tell the merchant *"Next, you can go configure Pixozy Campaign..."* when the user asked for an end-to-end launch.
- **NO Decision-Paralysis Stops**: NEVER pause to ask about routine defaults — apply standard defaults directly and note them once in the final report:
  - `Published = FALSE` (Draft)
  - Exact scraped prices (zero FX conversion!)
  - Competitor-free localized copy & merchant's own store `Vendor`
  - Clean ASCII `Handle`, deterministic `SKU`, Campaign title matching product title
  - Auto-running `diagnose_and_fix_pixozy_zip.py --fix` and filling remaining translation entries in `localize_pixozy_zip.py`
- **NO Async-Wait Surrender**: CSV imports (5–30s), Pixozy Tools ZIP exports (10–40s), and Artwork imports (5–20s) are asynchronous — poll cleanly until complete instead of quitting with *"still importing, check later"*.
- **NO First-Failure Surrender**:
  - Validator `[ERROR]`/`[WARN]` → fix the CSV/ZIP and re-run until `0 errors`.
  - Transient UI click miss / slow SPA → retry in-place on the SAME tab (max 3 attempts with scroll-into-view / alternate selector / wait; NEVER `new_page`!).
  - Phase 5 Visual QA defect (blank hero at Position 1, hidden custom name, undersized print area, missing outer yellow rim) → **loop back to Store Admin / Pixozy Artwork / Campaign, repair, and re-verify (max 2 closed-loop rounds)** until all 6 gates PASS!

---

## 3. High-Throughput 10+ Product Batch Pipeline (为什么 10 个能一轮跑完，不再第 4 个卡死)

Running 10 products naively one-by-one wastes ~100+ extra browser clicks and floods context with megabytes of stale DOM snapshots by Product #4. Whenever launching **`>= 2` products**, ALWAYS switch to this **4-Stage Batched Pipeline** (cuts turns and context volume by **~60%**):

### Stage A — Slim Reference Harvest & Tools ZIP Export (Single `REF_TAB`, 1-for-1 Swap)
- Initialize `./.pixozy-launch-state.json` with all `N` reference URLs + Chrome `baseline_tabs`.
- Loop through URLs `1..N` using the single `REF_TAB` (1-for-1 close-old → open-next per `05-chrome-tab-lifecycle-and-memory.md` after each export finishes and no `.crdownload` remains):
  - **Slim JS Extraction First**: Run one compact `evaluate_script` to extract `{title, price, compareAt, variants, galleryUrls, customizerFields, visualEffects}` (~500 bytes JSON) instead of dumping 50 KB full-page accessibility/DOM trees into context!
  - Trigger **Pixozy Tools** export on the same `REF_TAB` before moving to URL `k+1`, recording the downloaded ZIP path in state.

### Stage B — Single Merged Multi-Product CSV & One-Shot Store Admin Import (Track 1)
- Merge ALL `N` products into **ONE universal Shopify-compatible CSV** (`./batch-products-import.csv`), keeping every product's `Handle` rows **strictly contiguous** (no interleaved handles!).
- Run **ONE** offline validation pass:
  ```bash
  python3 scripts/validate_store_csv.py ./batch-products-import.csv \
    --target-locale de \
    --competitor-domains gossby.com,duckbe.com \
    --competitor-brands Gossby,Duckbe
  ```
- Upload `./batch-products-import.csv` **ONCE** in `STORE_ADMIN_TAB` — importing all 10 products in **1 upload instead of 10**!

### Stage C — One-Shot Batch ZIP Fix & Localization (Offline Shell Loop)
- Run **ONE** workspace-local batch shell command across all exported ZIPs (remember: **fix BEFORE localize** so leaked hidden controls like `Template` are hidden before translation!):
  1. `diagnose_and_fix_pixozy_zip.py <raw.zip> --fix --out ./<slug>-fixed.zip`
  2. For non-English stores: `localize_pixozy_zip.py extract` + fill translations + `apply` → `./<slug>-de.zip`
- Print only a **1-line status summary per ZIP** to keep context ultra-lean.

### Stage D — Silent Per-Item Bind, Verify & Auto-Close Queue (Track 2)
- Iterate items `1..N` in `./.pixozy-launch-state.json` (skipping any item already `completed`):
  1. Verify product gallery order/variants in `STORE_ADMIN_TAB` (fix inline if platform reordered Position 1).
  2. Import model ZIP into `PIXOZY_ADMIN_TAB` (`Artworks` → save once) → create & bind `Campaign` with accurate print-area sizing (`Mode A` vs `Mode B`).
  3. Open live preview in single `PREVIEW_TAB` → verify 6 visual QA gates (if failing, run up to 2 closed-loop repair rounds).
  4. **PASS → immediately close `PREVIEW_TAB` (+ any popups)**, update `./.pixozy-launch-state.json` (`status: "completed"`), and proceed straight to item `k+1` **without stopping for user confirmation**!

### Per-Item Failure Isolation (单品故障隔离，不中断整批)
- If product `k` hits a **product-specific blocker** (e.g., source URL 404, unsupported complex nested design, or exhausted 2 QA repair rounds):
  - Mark ONLY item `k` as `"status": "blocked"` with its concise `"blocker"` reason in `./.pixozy-launch-state.json`.
  - Close item `k`'s temporary tabs (keeping zero clutter) and **immediately continue to items `k+1 .. N`**!
- Pause the whole batch ONLY on a **global blocker** (e.g., Store Admin or Pixozy Admin session expired).

---

## 4. Unified Workspace Checkpoint Schema (`./.pixozy-launch-state.json`)

Store **both** batch launch progress AND Chrome `tab_ledger` in ONE workspace-local file `./.pixozy-launch-state.json` (zero outside-workspace permission prompts; survives context compaction & host turn limits):

```json
{
  "schema_version": "1.0",
  "status": "in_progress",
  "store_admin_url": "https://<shop>.myshopline.com/admin",
  "target_locale": "de",
  "batch_csv": "./batch-products-import.csv",
  "batch_csv_imported": true,
  "global_blocker": null,
  "tab_ledger": {
    "baseline_tabs": [{ "url": "https://docs.google.com/spreadsheets/...", "title": "选品表" }],
    "task_owned_tabs": []
  },
  "items": [
    {
      "index": 1,
      "ref_url": "https://www.duckbe.com/products/example-1",
      "handle": "beispiel-namensschild-1",
      "raw_zip": "./example-1.zip",
      "ready_zip": "./example-1-de.zip",
      "store_product_id": "123456",
      "pixozy_artwork_id": "art_001",
      "pixozy_campaign_id": "cmp_001",
      "preview_url": "https://shop.example.com/products/beispiel-namensschild-1",
      "phase": "done",
      "status": "completed",
      "blocker": null
    },
    {
      "index": 2,
      "ref_url": "https://www.duckbe.com/products/example-2",
      "handle": "beispiel-namensschild-2",
      "phase": "p4_campaign",
      "status": "in_progress",
      "blocker": null
    }
  ]
}
```

### Idempotency Rules on Resume ("继续" 防重复导入)
Whenever starting a task, check if `./.pixozy-launch-state.json` already exists in the current workspace:
1. **Never re-import `batch_csv`** if `batch_csv_imported: true` (or if the `handle` already exists in Store Admin product list).
2. **Never re-import an artwork** if `pixozy_artwork_id` is already recorded (or matches an existing unbound artwork created in this run).
3. **Skip all items with `status == "completed"`** and resume directly at the first `in_progress` / `pending` item.
4. **Auto-delete `./.pixozy-launch-state.json`** once `status == "completed"` (zero remaining `pending`/`in_progress` items) and Phase 5.5 Chrome tab cleanup finishes!

---

## 5. Host-Level Unattended Continuation (超大批次彻底免点“下一步”)

For huge batches (20–50 products) that may still hit an AI client's hard single-turn step limit:
- **Interactive chat (Codex / Claude / Cursor)**: Simply reply **"继续"** (no need to re-paste URLs!). The agent reads `./.pixozy-launch-state.json` and picks up seamlessly from item `k+1` with zero duplicate imports.
- **Antigravity**: Invoke `/goal` alongside this skill so the agent runs thoroughly until all queued items reach `COMPLETED`.
- **Codex CLI (`codex exec`) unattended loop**: Wrap `codex exec` in a small local loop that checks `./.pixozy-launch-state.json` and auto-continues until `status != "in_progress"` or `global_blocker` is non-null:
  ```bash
  # Example: auto-resume Codex CLI until ./.pixozy-launch-state.json finishes or hits a real global blocker
  for round in 1 2 3 4 5; do
    codex exec "使用 pixozy-storefront-launch-qa 读取 ./.pixozy-launch-state.json，按断点续跑剩余全部商品直到 Phase 5.5 验收并清理临时 Chrome 标签；除登录/验证码等硬阻塞外绝不中途停止。"
    python3 -c 'import json, pathlib, sys; p = pathlib.Path(".pixozy-launch-state.json"); d = json.loads(p.read_text()) if p.is_file() else {"status": "completed"}; sys.exit(0 if d.get("status") != "in_progress" or d.get("global_blocker") else 1)' && break
  done
  ```
