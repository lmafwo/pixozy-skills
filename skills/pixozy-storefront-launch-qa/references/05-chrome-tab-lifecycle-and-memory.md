# 05 · Chrome Single-Window Tab Lifecycle, Reuse & Memory Hygiene Protocol

POD product pages (**Duckbe, Gossby, Macorner, Shopify/Shoplazza/Shopline storefronts, and Pixozy Admin editors**) hold heavy high-resolution textures, Canvas/SVG renderers, and SPA state (**300 MB–800 MB per tab**). Blindly calling `new_page(url)` on every check, letting `target="_blank"` preview buttons spawn unmanaged tabs, or retrying timeouts in new tabs quickly piles up 30–50 zombie tabs, triggers Chrome RAM exhaustion, slows browser automation to a crawl, and causes cascading timeout retries.

This protocol enforces **zero new Chrome windows**, **strict URL deduplication & slot reuse**, **zero accidental closure of user tabs**, and **automatic post-QA cleanup** using only native browser-tool primitives (`list_pages`, `select_page`, `navigate_page`, `close_page` / Playwright `browser_tabs`) — **zero AppleScript (`osascript`) and zero extra OS permission prompts** across macOS and Windows.

---

## 1. Single-Window Red Line (严禁新开窗口与独立浏览器进程)

1. **Reuse the single controlled Chrome window only**: NEVER invoke shell `open -a "Google Chrome"`, `xdg-open`, `start chrome`, `window.open(..., "_blank", "popup")`, or ad-hoc Playwright/Puppeteer `chromium.launch()` scripts to open pages or scrape product HTML.
2. **Never retry timeouts by opening a new tab**: If a heavy POD page loads slowly or times out, retry **in-place** (`reload` or `navigate_page` on the same tab). NEVER spawn duplicate tabs on retry.
3. **Never touch OS-level automation scripts**: Do NOT run `osascript` / AppleScript or raw OS window-killers to inspect or close Chrome tabs; rely 100% on the active browser control tool's native page list and close primitives.

---

## 2. User Baseline Whitelist & Anti-Compaction Ledger (保护用户原有标签)

1. **Snapshot First (`list_pages`)**: Before navigating to or opening ANY URL in a launch task, call `list_pages` once and record every pre-existing tab as the **read-only User Baseline Whitelist (`baseline_tabs`)** (recording each tab's normalized URL + title).
2. **Iron Rule — Never Auto-Close Baseline Tabs**: NEVER close any tab that was already open before the task began (e.g., the merchant's Google Sheets product tracker, unrelated admin tabs, or chat windows).
   - If a pre-existing baseline tab already matches the target reference URL or store admin, **reuse it in-place** without opening a duplicate, and leave it intact at task end.
   - If `list_pages` reveals a large pre-existing backlog of duplicate historical tabs (e.g., 15+ old Duckbe/store tabs opened before this session), do **NOT** close them unilaterally — briefly inform the merchant and only clean them up if the merchant explicitly confirms.
3. **Executable SQLite Tab Ledger Persistence (`scripts/launch_batch.py tabs` → `./.pixozy-launch.db`)**:
   - For single-product launches, keep a concise 3-line `Tab Ledger` at the top of your Phase 1 Visual Ledger (`baseline_count`, `anchors`, `task_owned_temp_urls`), or track directly via `scripts/launch_batch.py`.
   - For multi-product batches (`>= 2` products), persist `baseline` and `open` task tabs inside workspace-local **`./.pixozy-launch.db`** via `scripts/launch_batch.py tabs`:
     ```bash
     # 1. Record user's pre-existing tabs (protected forever — ERR_BASELINE_TAB if close attempted)
     python3 scripts/launch_batch.py tabs baseline tab-0 --url "https://docs.google.com/..." --title "选品表"
     # 2. Register task-owned tab (auto-enforces tracking-stripped URL dedup & 2+2 slot caps!)
     python3 scripts/launch_batch.py tabs open tab-2 --slot ref --url "https://www.duckbe.com/products/foo" --item foo
     # 3. Mark closed after fresh list_pages verification (required before `mark <slug> completed`!)
     python3 scripts/launch_batch.py tabs close tab-2
     # 4. Inspect open tabs and generate exact 1-line Chinese cleanup receipt
     python3 scripts/launch_batch.py tabs list
     ```
   - Context compaction or session interrupts can never erase tab ownership, and `launch_batch.py` rejects `mark <slug> completed` (`ERR_TEMP_TABS_OPEN`) if any task-owned `ref`/`preview`/`popup` tab for that product was forgotten! Run `launch_batch.py finish` once the batch completes to delete `./.pixozy-launch.db` cleanly.

---

## 3. The `2 Anchor + 2 Temporary Slot` Architecture (全局并发封顶 ≤ 4，验完临时页归零)

Every POD launch — whether 1 product or 20 products — is strictly capped to **at most 2 reusable logged-in anchor tabs + at most 2 temporary high-memory product tabs**:

| Category | Slot Name | Scope & Matching Key | Lifecycle Rule |
| :--- | :--- | :--- | :--- |
| **Anchor (≤ 1)** | **`STORE_ADMIN_TAB`** | Merchant store admin matched strictly by **store host + store handle/ID** (`admin.shopify.com/store/<shop>`, `<shop>.myshopline.com/admin`, `<shop>.myshoplaza.com/admin`) | Reuse existing logged-in tab for that exact store; **NEVER open a 2nd admin tab for the same store** and **NEVER hijack a different store's tab**. Check for unsaved edits before navigating in-place. Keep open at task end. |
| **Anchor (≤ 1)** | **`PIXOZY_ADMIN_TAB`** | Pixozy Admin matched by **`app.getpixozy.com` + `platform` / current store context** (on Shopify embedded iframe mode, merged into `STORE_ADMIN_TAB` — 0 extra tabs!) | Reuse existing matching Pixozy tab; **NEVER open a 2nd `app.getpixozy.com` tab for the same store/platform**. Confirm `Save / 保存` completed before navigating in-place. Keep open at task end. |
| **Temp (≤ 1)** | **`REF_TAB`** | Current competitor / reference product URL (e.g., Duckbe, Gossby, Macorner) | Deduplicate via tracking-param-stripped URL normalization (reuse if already open). On next product, swap **1-for-1** (close old `REF_TAB` → open next, subject to Safety Guards below) to destroy heavy Canvas renderer memory. **Auto-close when Phase 5 QA passes** (unless in `baseline_tabs`). |
| **Temp (≤ 1)** | **`PREVIEW_TAB`** | Current live storefront preview of the merchant's product | Prefer reading the admin preview button's `href` and navigating `PREVIEW_TAB` in-place; if clicking triggers a `target="_blank"` popup, capture the new tab immediately via `list_pages` as `task_owned`. **Auto-close immediately when Phase 5 QA passes** (unless in `baseline_tabs`). |

> **Why Separate `STORE_ADMIN_TAB` and `PIXOZY_ADMIN_TAB`?**
> On **Shopline** and **Shoplazza (店匠)**, `app.getpixozy.com/app/admin-ui?adminUiPath=artworks&platform=shopline` runs as a standalone top-level tab outside the store admin SPA. Keeping 1 dedicated anchor for each prevents losing unsaved Campaign/Artwork editor state when bouncing between Store Admin and Pixozy Admin, while strictly capping duplicates to zero.

---

## 4. Mandatory 4-Step Open Gate (`List → Normalize → Dedup → Reuse`)

Before opening ANY URL, run this exact decision flow:

1. **List**: Call `list_pages` to get the live tab inventory.
2. **Normalize (Tracking Blacklist ONLY — NEVER Strip Route/Business Params!)**:
   - Strip **ONLY** known tracking/noise query parameters:
     `utm_*`, `fbclid`, `gclid`, `ttclid`, `msclkid`, `st`, `spm`, `ref`, `shpxid`, `syclid`, `_pos`, `_sid`, `_ss`
   - Normalize trailing `/` on path and drop empty `#` fragment.
   - **NEVER strip functional/routing query parameters** such as:
     `adminUiPath`, `platform`, `variant`, `id`, `preview_theme_id`, `preview_token`, `preview`, `shop`, `page`, `tab`, `product_id`, `campaign_id`, `artwork_id`.
     *(Example: `app.getpixozy.com/app/admin-ui?adminUiPath=artworks&platform=shopline` and `?adminUiPath=campaigns&platform=shopline` are DIFFERENT pages, whereas `duckbe.com/products/foo?st=` and `duckbe.com/products/foo?utm_source=fb` are the SAME page!)*
3. **Level 1 — Exact Normalized Match → Direct Reuse**:
   - If any open tab matches `origin + path + retained_query` → **`select_page` immediately** (zero `new_page`; reload in-place only if stale data needs refreshing).
4. **Level 2 — Same-Slot Reuse or 1-for-1 Swap**:
   - **Anchor tabs (`STORE_ADMIN_TAB` / `PIXOZY_ADMIN_TAB`)**: Confirm no unsaved form/editor changes (Dirty-Form Guard), then `select_page` + in-place `navigate_page` to the new admin route.
   - **Temp tabs (`REF_TAB` / `PREVIEW_TAB`) when switching to a DIFFERENT product**:
     - If the previous temp tab is `task_owned` (NOT in `baseline_tabs`), close it and open the next product URL **1-for-1** (respecting the `total_tabs >= 2` and `.crdownload` guards below) so Chrome destroys the old SPA/Canvas renderer process and frees RAM immediately.
     - If the previous tab was in `baseline_tabs`, do NOT close it — reuse a single task-owned temp slot instead.

### Handling `target="_blank"` Popups (Store Admin Preview / Open App Buttons)
- Whenever clicking a Store Admin or Pixozy Admin button that may open a new tab (`View on online store`, `预览商品`, `打开 Pixozy 应用`):
  1. First check if the element exposes a direct `href` — if so, reuse `PREVIEW_TAB` (or the matching anchor tab) directly instead of spawning a popup!
  2. If the UI forces `window.open` / `target="_blank"`, call `list_pages` immediately after the click, diff against the pre-click list, and register the new tab into `task_owned_tabs` (as `PREVIEW_TAB` or temporary popup). If an older task-owned `PREVIEW_TAB` already existed, close the older one immediately so concurrent preview tabs never exceed 1.

---

## 5. Pre-Close Safety Guards (防误关、防断连、防中断导出)

Every single `close_page` call MUST satisfy **ALL 5 guards**:

1. **Anti-Index-Drift Guard (禁止按旧数字下标盲关!)**:
   - In Playwright MCP and index-based browser MCPs, closing tab index `2` immediately shifts tab `3` down to `2`!
   - **Rule**: NEVER pass a cached integer index to `close_page`. Immediately before closing, call a fresh `list_pages`, verify the target tab's live **`normalized_url` and `title`** confirm it is a `task_owned` temporary tab (and NOT in `baseline_tabs`), and close by that fresh ID. When closing multiple temporary tabs, either **re-list before each close** or close in **descending index order** with URL verification on every close.
2. **Window-Preservation Guard (`total_tabs >= 2`)**:
   - Closing the last remaining tab in a Chrome window closes the entire window and breaks the CDP/MCP session!
   - **Rule**: Only run `close_page(old_id)` when `len(list_pages) >= 2`. If `len(list_pages) == 1` and you need to switch to a new product, call `new_page(next_url)` first and immediately `close_page(old_id)` (or navigate in-place). If `len(list_pages) == 1` at final cleanup, navigate to `about:blank` or leave the anchor tab open instead of killing the window.
3. **Active Export / Download Guard (`REF_TAB` 导出保护)**:
   - Pixozy Tools Chrome extension runs client-side scraping and ZIP packaging inside `REF_TAB` and triggers a browser file download.
   - **Rule**: NEVER close `REF_TAB` while Pixozy Tools export is still running, while a progress modal is visible, or while a `.crdownload` / `.part` incomplete download file is still in flight. Wait until the exported `.zip` is fully written to disk AND Phase 5 QA (or Phase 1 visual evidence capture) is finished.
4. **Dirty-Form Guard (防冲掉未保存后台配置)**:
   - Before navigating `STORE_ADMIN_TAB` or `PIXOZY_ADMIN_TAB` in-place to a different product/route, confirm the current product, artwork, or Campaign form has been saved (`Save` / `保存` / `保存并关闭`) with no pending dirty state.
5. **Baseline Protection Guard**:
   - Double-check the tab is NOT in `baseline_tabs`. Only `task_owned` temporary tabs (`REF_TAB`, `PREVIEW_TAB`, intermediate popups, accidental duplicate retries) are auto-closed.

---

## 6. Post-QA Auto-Cleanup Matrix (Phase 5.5 强制收尾门禁)

| Outcome | What Gets Auto-Closed | What Stays Open |
| :--- | :--- | :--- |
| **Phase 5 QA PASSED (`预览检查无问题`)** | **Close ALL task-owned temporary tabs**: `REF_TAB` (competitor URL) + **`PREVIEW_TAB` (verified live storefront preview)** + all `target="_blank"` intermediate popups (`0` temp product tabs left!). | User's pre-existing `baseline_tabs` + reusable logged-in admin anchors (`STORE_ADMIN_TAB` / `PIXOZY_ADMIN_TAB`, max 1 each). Paste the clickable live storefront preview URL in the text delivery report so the merchant can reopen anytime. |
| **Phase 5 QA FAILED or Task BLOCKED (login / defect)** | Close unneeded `REF_TAB`, stale retry tabs, and intermediate popups. | Keep ONLY the **1** failing `PREVIEW_TAB` (or blocking login/admin error tab) open so the defect can be inspected/fixed immediately, plus `baseline_tabs` & anchors. |
| **Batch Launch (`N` Products)** | Run full **PASSED** cleanup after **every single product** (`REF_TAB` + `PREVIEW_TAB` + popups closed before starting product `k+1`), keeping peak tabs `<= 2 anchors + 2 temp` throughout and leaving `0` temp product tabs when the batch completes. | User's `baseline_tabs` + logged-in admin anchors. |

### Mandatory Delivery Cleanup Receipt
End every browser-involved launch report with one explicit, auditable line:
```text
Chrome 标签清理：本次新建/弹出 X 个临时标签，已自动关闭 Y 个（含竞品页与已通过验收的成品预览页），保留 Z 个（零误关原有标签）。
```

---

## 7. Host Setup Checklist (Root-Cause Fix for "New Chrome Windows" & RAM Spikes)

Skill rules eliminate duplicate tabs and zombie tabs inside a browser session. To also eliminate **spawning brand-new Chrome windows** between sessions and cap background Chrome memory across all tabs, configure your local workstation once:

1. **Use ONLY ONE Browser MCP Server in Codex / Claude Code**:
   - Do **NOT** enable both `chrome-devtools-mcp` and `@playwright/mcp` at the same time — different steps may route to different servers and launch competing Chrome windows.
2. **Attach to Your Single Logged-In Chrome Instance (Do Not Cold-Launch Fresh Profiles)**:
   - Configure your browser MCP to attach to your existing Chrome window that already holds your store logins and **Pixozy Tools** extension (e.g., `chrome-devtools-mcp --browserUrl http://127.0.0.1:9222` or Chrome 144+ `--autoConnect`), rather than launching a fresh isolated window per session.
3. **Enable Chrome Memory Saver with Admin Whitelist**:
   - Open `chrome://settings/performance` → turn ON **Memory Saver (内存节省程序)** (`Balanced` or `Maximum`).
   - Under **"Always keep these sites active (始终保持活动状态的网站)"**, add:
     - `app.getpixozy.com`
     - Your store admin domain (`admin.shopify.com`, `*.myshopline.com`, `*.myshoplaza.com`)
   - Result: Idle competitor/preview tabs automatically hibernate and release RAM, while active Pixozy Artwork/Campaign editors never lose unsaved state.
