# 06 · Goal-Driven Autonomous Completion, 10+ Product Batch Pipeline & Checkpoint Resume Protocol

A common failure in AI browser/storefront automation is **stopping halfway** — finishing only Phase 2 CSV generation, stopping at Product 4 of a 10-product batch to ask *"Should I continue the remaining 6?"*, or abandoning a task after the first minor UI/validation glitch.

This protocol enforces **true Goal-Driven Completion (`COMPLETED` vs `BLOCKED_WITH_CHECKPOINT`)**, slashes per-product token & turn overhead so **10+ product batches complete in a single pass**, isolates per-item failures with **2-strike path switch & 3rd-strike automatic backfill**, and provides a **zero-dependency local SQLite single-writer ledger (`scripts/launch_batch.py` → `./.pixozy-launch.db`)** for zero-duplicate write-intent locking, tab-cap enforcement, and crash-safe resume.

---

## 1. Two Valid End States Only (绝不允许“做到一半交差”)

Every end-to-end launch request MUST finish in **one of ONLY two explicit states**:

1. **`COMPLETED` (真正完成)**:
   - Every requested product (`1..N`, or every non-blocked product in a batch) has passed **Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 (all 6 Visual QA gates verified with live evidence) → Phase 5.5 (`REF_TAB` + `PREVIEW_TAB` + popups auto-closed, 0 temporary product tabs remaining)**.
   - Workspace SQLite ledger `./.pixozy-launch.db` is deleted cleanly via `scripts/launch_batch.py finish`.
   - Final report lists each product's handle, clickable storefront preview URL, status, any auto-applied defaults, and the 1-line `Chrome 标签清理` receipt.
2. **`BLOCKED_WITH_CHECKPOINT` (仅限 5 类硬阻塞，且必须落盘断点)**:
   - Only allowed when hitting one of the **5 Hard Blockers** below.
   - All completed phases, created handles/IDs, `tab_ledger`, and exact `next` + `global_blocker` are persisted in `./.pixozy-launch.db`, so the merchant simply resolves the single blocker (e.g., scans login QR) and replies **"继续"** to resume cleanly from the exact next step with zero duplicate imports.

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
  - `Published = FALSE` (Draft) in CSV, followed immediately by **checking ALL sales channels in Phase 3 (`管理销售渠道 → 全选 → 完成 → 保存`, or Bulk Manage Sales Channels for batches)** so Facebook/Google/TikTok feeds sync without missing products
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
- Initialize `./.pixozy-launch.db` via `scripts/launch_batch.py start` with all `N` reference URLs (plus extra backfill URLs if available) and record Chrome `baseline_tabs` via `tabs baseline`.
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
- **Immediately Select ALL Sales Channels for the Imported Batch**: Right after CSV import completes in `STORE_ADMIN_TAB`, select all newly imported products in the Store Admin product list → run **Bulk Action (`批量操作 → 管理销售渠道 / Bulk include in sales channels`) → 「全选 / Select all」 → Save** so `在线商店` + `Facebook` + `Google` + `TikTok` + all enabled channels are checked in one shot, then run `scripts/launch_batch.py csv done --sales-channels-all`. (If the store admin does not offer bulk channel editing, check `管理销售渠道 → 全选 → 完成 → 保存` per product during Stage D Step 1 and pass `--sales-channels-all` on `mark <slug> zip_ready`.)

### Stage C — One-Shot Batch ZIP Fix & Localization (Offline Shell Loop)
- Run **ONE** workspace-local batch shell command across all exported ZIPs (remember: **fix BEFORE localize** so leaked hidden controls like `Template` are hidden before translation!):
  1. `diagnose_and_fix_pixozy_zip.py <raw.zip> --fix --out ./<slug>-fixed.zip`
  2. For non-English stores: `localize_pixozy_zip.py extract` + fill translations + `apply` → `./<slug>-de.zip`
- Print only a **1-line status summary per ZIP** to keep context ultra-lean.

### Stage D — Silent Per-Item Bind, Verify & Auto-Close Queue (Track 2)
- Iterate items `1..N` via `scripts/launch_batch.py status` (skipping any item already `completed`):
  1. Verify product gallery order, variants, and **all sales channels checked (`管理销售渠道 → 全选`, if not already bulk-applied in Stage B)** in `STORE_ADMIN_TAB` (fix inline if platform reordered Position 1 or left any channel unchecked).
  2. Lock `mark <slug> artwork_importing` → import model ZIP into `PIXOZY_ADMIN_TAB` (`Artworks` → save once) → `mark <slug> artwork_saved --artwork-id <id>` → lock `mark <slug> campaign_creating` → create & bind `Campaign` with accurate print-area sizing (`Mode A` vs `Mode B`) → `mark <slug> campaign_bound --campaign-id <id> --preview-url <url>`.
  3. Open live preview in single `PREVIEW_TAB` → verify 6 visual QA gates (if failing, run up to 2 closed-loop repair rounds via `mark <slug> qa_failed --reason <desc>`).
  4. **PASS → `mark <slug> qa_passed`, immediately close `PREVIEW_TAB` (+ any popups) via `tabs close <id>`, then `mark <slug> completed`**, and proceed straight to the next item **without stopping for user confirmation**!

### Per-Item Failure Isolation (单品故障隔离，不中断整批)
- If product `k` hits a **product-specific blocker** (e.g., source URL 404, unsupported complex nested design, 3× `stuck`, or exhausted 2 QA repair rounds):
  - Mark ONLY item `k` via `scripts/launch_batch.py mark <slug> block --reason <desc>` (automatically resets progress timer & advances `next` to the next backfill candidate in `./.pixozy-launch.db`).
  - Close item `k`'s temporary tabs (keeping zero clutter) and **immediately continue to items `k+1 .. N`**!
- Pause the whole batch ONLY on a **global blocker** (e.g., Store Admin or Pixozy Admin session expired).

---

## 4. Executable Workspace SQLite Ledger (`scripts/launch_batch.py` → `./.pixozy-launch.db`)

Instead of relying on ad-hoc chat memory or manually edited JSON, drive every multi-product batch (and resumable single launch) through **`scripts/launch_batch.py`** (Python 3 stdlib `sqlite3`, `BEGIN IMMEDIATE` single-writer lock, workspace-local `./.pixozy-launch.db`, zero outside-workspace prompts, append-only `events` audit log):

```bash
# 1. Start batch with target=10 and extra backfill candidates (12 URLs — tracking params auto-deduped)
python3 scripts/launch_batch.py start --target 10 \
  --store-admin-url "https://<shop>.myshopline.com/admin" \
  --target-locale de \
  --batch-csv ./batch-products-import.csv \
  --urls-file ./urls.txt

# 2. Always check status before acting (or on resume — NEVER re-run `start` on an existing DB!)
python3 scripts/launch_batch.py status

# 3. Track-1 merged batch CSV write-intent lock (prevents duplicate store CSV imports!)
python3 scripts/launch_batch.py csv intent --csv ./batch-products-import.csv
# ... upload CSV once in STORE_ADMIN_TAB, then bulk-select ALL sales channels (管理销售渠道 → 全选) ...
python3 scripts/launch_batch.py csv done --sales-channels-all

# 4. Per-item Track-2 idempotent write-intents, 2-strike retry/switch, QA & cleanup gate
python3 scripts/launch_batch.py mark <slug> harvested --handle <handle> --raw-zip ./raw.zip
python3 scripts/launch_batch.py mark <slug> zip_ready --ready-zip ./ready-de.zip --product-id <pid> --sales-channels-all
python3 scripts/launch_batch.py mark <slug> artwork_importing     # locks write intent! resume => lookup_artwork
python3 scripts/launch_batch.py mark <slug> artwork_saved --artwork-id <aid>
python3 scripts/launch_batch.py mark <slug> campaign_creating     # locks write intent! resume => lookup_campaign
python3 scripts/launch_batch.py mark <slug> campaign_bound --campaign-id <cid> --preview-url <url>
python3 scripts/launch_batch.py mark <slug> qa_passed             # or `qa_failed --reason <desc>` (auto-blocks after 2 rounds)
# Close temp tabs via `tabs close <id>`, then mark completed (blocked by ERR_TEMP_TABS_OPEN if temp tabs remain!)
python3 scripts/launch_batch.py mark <slug> completed

# 5. Anti-stall 2-strike path switch -> 3rd strike auto-defer & candidate backfill
python3 scripts/launch_batch.py mark <slug> stuck --reason upload_timeout   # 1st => retry, 2nd => switch, 3rd => auto-blocked + next backfill!
# Candidate pool exhausted (status == "refill")? Append more URLs without resetting batch:
python3 scripts/launch_batch.py add https://www.duckbe.com/products/extra-1

# 6. Global blocker (login/CAPTCHA only) & final report + auto-delete DB
python3 scripts/launch_batch.py global-block --reason store_login_expired
python3 scripts/launch_batch.py global-block --clear
python3 scripts/launch_batch.py report
python3 scripts/launch_batch.py finish
```

### Code-Enforced Idempotency & Anti-Stall Rules
1. **No Duplicate CSV / Artwork / Campaign Writes**: `csv intent`, `artwork_importing`, and `campaign_creating` acquire an atomic `BEGIN IMMEDIATE` lock in SQLite. If a session disconnects mid-upload, the resumed session sees `action: "lookup_batch_csv"` / `"lookup_artwork"` / `"lookup_campaign"` and MUST inspect the admin first instead of clicking import/create twice!
2. **Duplicate ID Rejection**: Assigning an already-used `handle`, `store_product_id`, `pixozy_artwork_id`, or `pixozy_campaign_id` to a second item fails immediately with `ERR_DUPLICATE_ID`.
3. **2-Strike Switch & 3rd-Strike Backfill**: `stuck` #1 returns `action: "retry"`, `stuck` #2 returns `action: "switch"`, `stuck` #3 auto-moves the item to `blocked`, resets the batch progress timer (so the backfill item never starts `stale: true`), and hands back the next candidate!
4. **Hard Temp-Tab Cleanup Gate**: `mark <slug> completed` and `finish` refuse (`ERR_TEMP_TABS_OPEN`) while any task-owned `ref`, `preview`, or `popup` tab remains open.
5. **Structured Machine-Readable Error Codes**: Every rejection emits JSON on stderr (`ERR_NOT_NEXT_ITEM`, `ERR_STAGE_MISMATCH`, `ERR_CSV_LOCKED`, `ERR_DUPLICATE_ID`, `ERR_GLOBAL_BLOCKED`, `ERR_TEMP_TABS_OPEN`, `ERR_BASELINE_TAB`, `ERR_TAB_SLOT_FULL`, `ERR_DUPLICATE_TAB_URL`) so the agent self-corrects in one turn without guessing.

---

## 5. Host-Level Unattended Continuation (超大批次彻底免点“下一步”)

For huge batches (10–50 products) that may still hit an AI client's hard single-turn step limit:
- **Interactive chat (Codex / Claude / Cursor)**: Simply reply **"继续"** (no need to re-paste URLs!). The agent runs `python3 scripts/launch_batch.py status` and resumes seamlessly with zero duplicate imports.
- **Antigravity**: Invoke `/goal` alongside this skill so the agent runs thoroughly until `launch_batch.py status` reports `completed`.
- **Codex CLI (`codex exec`) unattended loop**: Check `launch_batch.py status` between rounds and stop automatically on `completed`, `global_blocked`, or `refill`:
  ```bash
  # Auto-resume Codex CLI until ./.pixozy-launch.db finishes or hits a real global blocker
  for round in 1 2 3 4 5 6; do
    st=$(python3 scripts/launch_batch.py status | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])')
    [ "$st" = "continue" ] || break
    codex exec "使用 pixozy-storefront-launch-qa 运行 python3 scripts/launch_batch.py status，按 SQLite 账本断点续跑剩余全部商品直到 Phase 5.5 验收、关闭临时 Chrome 标签并执行 finish；除登录/验证码等全局硬阻塞外绝不中途停止。"
  done
  ```
