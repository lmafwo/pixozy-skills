#!/usr/bin/env python3
"""Local Single-Writer SQLite Batch Launch Ledger for Pixozy Storefront Launch & QA.

Zero external dependencies (Python 3 stdlib sqlite3 only).
Never controls Chrome, never makes network requests, and never mutates remote stores.
Provides code-level enforcement for:
  1. Single-writer SQLite transactions (`BEGIN IMMEDIATE`) preventing duplicate CSV imports,
     duplicate Pixozy Artwork imports, and duplicate Campaign creations across retries/sessions.
  2. Goal-driven 10+ product batch progression (`target` vs candidate pool) with 2-strike
     path switching (`retry` -> `switch`), 3rd-strike auto-defer (`blocked`), automatic
     candidate backfill, and per-item failure isolation.
  3. Persisted Chrome `2 Anchor + 2 Temp Slot` tab ledger with tracking-param-only URL
     deduplication, user baseline tab protection, and mandatory post-QA temp-tab cleanup
     before an item can be marked `completed`.

Default workspace-local DB path: `./.pixozy-launch.db` (zero outside-workspace prompts).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DEFAULT_DB = Path(".pixozy-launch.db")
STALE_SECONDS = 300
MAX_STUCK_FAILS = 3
MAX_QA_ROUNDS = 2

TRACKING_QUERY_EXACT = {
    "fbclid", "gclid", "ttclid", "msclkid", "st", "spm", "ref",
    "shpxid", "syclid", "_pos", "_sid", "_ss",
}
ANCHOR_SLOTS = ("store_admin", "pixozy_admin")
TEMP_SLOTS = ("ref", "preview", "popup")
ALL_SLOTS = ANCHOR_SLOTS + TEMP_SLOTS
CAPPED_SINGLE_SLOTS = ("store_admin", "pixozy_admin", "ref", "preview")

ACTIVE_STAGES = {
    "pending": "harvest",
    "harvested": "prepare_zip",
    "zip_ready": "import_artwork",
    "artwork_importing": "lookup_artwork",
    "artwork_saved": "create_campaign",
    "campaign_creating": "lookup_campaign",
    "campaign_bound": "visual_qa",
    "qa_repair": "repair_qa",
    "qa_passed": "cleanup_and_complete",
}

SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class LedgerError(ValueError):
    """Structured non-sensitive error with machine-readable code."""

    def __init__(self, code: str, hint: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.hint = hint


def require(cond: Any, code: str, hint: str = "") -> None:
    if not cond:
        raise LedgerError(code, hint)


def read_skill_version() -> str:
    ver_file = Path(__file__).resolve().parents[1] / "VERSION"
    if ver_file.is_file():
        return ver_file.read_text(encoding="utf-8").strip() or "unknown"
    return "2.7.4"


def normalize_url(raw_url: str) -> str:
    """Strip ONLY known tracking noise params; strictly preserve business/routing params."""
    s = str(raw_url or "").strip()
    if not s:
        return ""
    parts = urlsplit(s)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path.rstrip("/") or "/"
    kept_q = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        kl = k.lower()
        if kl.startswith("utm_") or kl in TRACKING_QUERY_EXACT:
            continue
        kept_q.append((k, v))
    kept_q.sort()
    query = urlencode(kept_q, doseq=True)
    frag = parts.fragment if parts.fragment else ""
    return urlunsplit((scheme, netloc, path, query, frag))


def make_slug(ref_url: str, fallback_idx: int) -> str:
    parts = urlsplit(ref_url.strip())
    seg = [p for p in parts.path.split("/") if p]
    raw = seg[-1] if seg else f"item-{fallback_idx}"
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-._")[:80]
    if not cleaned or not SLUG_RE.match(cleaned):
        cleaned = f"item-{fallback_idx}"
    return cleaned


def validate_slug(val: str) -> str:
    s = str(val or "").strip()
    require(bool(SLUG_RE.match(s)), "ERR_INVALID_ARGS", "Item slug must be 1..100 ASCII [A-Za-z0-9._-]")
    return s


def validate_id_str(val: Any, code: str = "ERR_INVALID_ARGS") -> str:
    s = str(val or "").strip()
    require(bool(s) and len(s) <= 160, code, "Expected non-empty identifier string")
    return s


def ensure_tabs(state: Dict[str, Any]) -> Dict[str, Any]:
    tabs = state.setdefault(
        "tab_ledger",
        {"baseline": {}, "open": {}, "stats": {"temp_opened": 0, "temp_closed": 0}},
    )
    tabs.setdefault("baseline", {})
    tabs.setdefault("open", {})
    stats = tabs.setdefault("stats", {"temp_opened": 0, "temp_closed": 0})
    stats.setdefault("temp_opened", 0)
    stats.setdefault("temp_closed", 0)
    return tabs


def open_temp_tabs_for_item(state: Dict[str, Any], slug: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    tabs = ensure_tabs(state)
    out: Dict[str, Dict[str, Any]] = {}
    for tid, meta in tabs["open"].items():
        if meta.get("slot") not in TEMP_SLOTS:
            continue
        if slug is None or meta.get("item") in (None, slug):
            out[tid] = meta
    return out


def format_tab_receipt(state: Dict[str, Any]) -> str:
    tabs = ensure_tabs(state)
    st = tabs["stats"]
    kept = len(tabs["baseline"]) + len(tabs["open"])
    return (
        f"Chrome 标签清理：本次新建/弹出 {st['temp_opened']} 个临时标签，"
        f"已自动关闭 {st['temp_closed']} 个（含竞品页与已通过验收的成品预览页），"
        f"保留 {kept} 个（零误关原有标签）。"
    )


def compute_status(state: Dict[str, Any], now_ts: float) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = state["items"]
    completed = [it["slug"] for it in items if it["stage"] == "completed"]
    blocked = {it["slug"]: {"reason": it.get("blocker"), "stage": it.get("blocked_at_stage")}
               for it in items if it["stage"] == "blocked"}
    eligible = [it for it in items if it["stage"] in ACTIVE_STAGES]
    remaining = max(0, state["target"] - len(completed))
    open_temps = open_temp_tabs_for_item(state)

    next_payload: Optional[Dict[str, Any]] = None
    if remaining == 0:
        outcome = "completed"
    elif state.get("global_blocker"):
        outcome = "global_blocked"
    elif not eligible:
        outcome = "refill"
    else:
        outcome = "continue"
        row = eligible[0]
        stage = row["stage"]
        action = ACTIVE_STAGES[stage]
        # Before creating campaign/artwork in batch mode, remind to import merged CSV once all harvests finish
        if stage == "zip_ready" and state.get("batch_csv_state") == "idle" and len(items) >= 2:
            if not any(it["stage"] == "pending" for it in eligible):
                action = "import_batch_csv"
        elif stage == "zip_ready" and state.get("batch_csv_state") == "importing":
            action = "lookup_batch_csv"
        elif stage not in ("artwork_importing", "campaign_creating") and row.get("fails", 0) > 0:
            action = "retry" if row["fails"] == 1 else "switch"
        last_prog = row.get("progress") or state.get("progress") or now_ts
        next_payload = {
            "slug": row["slug"],
            "ref_url": row["ref_url"],
            "stage": stage,
            "action": action,
            "handle": row.get("handle"),
            "store_product_id": row.get("store_product_id"),
            "sales_channels_all": bool(row.get("sales_channels_all", False)),
            "pixozy_artwork_id": row.get("pixozy_artwork_id"),
            "pixozy_campaign_id": row.get("pixozy_campaign_id"),
            "preview_url": row.get("preview_url"),
            "fails": row.get("fails", 0),
            "qa_rounds": row.get("qa_rounds", 0),
            "reason": row.get("reason"),
            "stale": (now_ts - float(last_prog)) >= STALE_SECONDS,
        }

    return {
        "skill_version": read_skill_version(),
        "status": outcome,
        "store_admin_url": state.get("store_admin_url"),
        "target_locale": state.get("target_locale"),
        "target": state["target"],
        "completed_count": len(completed),
        "remaining": remaining,
        "queued_candidates": len(eligible),
        "batch_csv": state.get("batch_csv"),
        "batch_csv_state": state.get("batch_csv_state", "idle"),
        "batch_sales_channels_all": bool(state.get("batch_sales_channels_all", False)),
        "global_blocker": state.get("global_blocker"),
        "completed": completed,
        "blocked": blocked,
        "open_temp_tabs": list(open_temps.keys()),
        "next": next_payload,
    }


def add_items(state: Dict[str, Any], raw_urls: List[str], now_ts: float) -> int:
    seen_norm = {it["norm_url"] for it in state["items"]}
    seen_slugs = {it["slug"].casefold() for it in state["items"]}
    added = 0
    for raw in raw_urls:
        url = str(raw or "").strip()
        if not url:
            continue
        norm = normalize_url(url)
        if not norm or norm in seen_norm:
            continue
        base_slug = make_slug(url, len(state["items"]) + 1)
        slug = base_slug
        suffix = 2
        while slug.casefold() in seen_slugs:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        state["items"].append({
            "index": len(state["items"]) + 1,
            "slug": slug,
            "ref_url": url,
            "norm_url": norm,
            "stage": "pending",
            "fails": 0,
            "qa_rounds": 0,
            "handle": None,
            "raw_zip": None,
            "ready_zip": None,
            "store_product_id": None,
            "sales_channels_all": False,
            "pixozy_artwork_id": None,
            "pixozy_campaign_id": None,
            "preview_url": None,
            "reason": None,
            "blocker": None,
            "blocked_at_stage": None,
            "progress": None,
        })
        seen_norm.add(norm)
        seen_slugs.add(slug.casefold())
        added += 1
    if added:
        state["progress"] = now_ts
    return added


def _check_unique_item_id(state: Dict[str, Any], current_row: Dict[str, Any], field: str, value: str) -> None:
    norm = value.casefold()
    for other in state["items"]:
        if other is current_row:
            continue
        ov = other.get(field)
        if isinstance(ov, str) and ov.casefold() == norm:
            raise LedgerError("ERR_DUPLICATE_ID", f"{field} '{value}' already assigned to '{other['slug']}'")


def handle_mark(state: Dict[str, Any], args: argparse.Namespace, now_ts: float) -> None:
    require(not state.get("global_blocker"), "ERR_GLOBAL_BLOCKED", "Clear global_blocker before mutating items")
    cur = compute_status(state, now_ts)
    row = next((it for it in state["items"] if it["slug"] == args.slug), None)
    require(row is not None, "ERR_ITEM_NOT_FOUND", f"Unknown item slug '{args.slug}'")
    event = args.event
    stage = row["stage"]

    # Allow parallel Track-1 harvest/zip_ready updates on any non-terminal item,
    # while enforcing strict next-item ordering on stateful remote writes & QA.
    if event not in ("harvested", "zip_ready", "block"):
        require(
            cur["next"] is not None and cur["next"]["slug"] == args.slug,
            "ERR_NOT_NEXT_ITEM",
            "Only the current next item may advance remote write/QA stages",
        )
    else:
        require(stage in ACTIVE_STAGES, "ERR_STAGE_MISMATCH", f"Item is already terminal ({stage})")

    if event == "stuck":
        reason = validate_id_str(args.reason, "ERR_INVALID_ARGS")
        row["reason"] = reason
        row["fails"] = int(row.get("fails", 0)) + 1
        if row["fails"] >= MAX_STUCK_FAILS:
            row["blocked_at_stage"] = stage
            row["stage"] = "blocked"
            row["blocker"] = f"stuck_3x:{reason}"
            row["progress"] = now_ts
            state["progress"] = now_ts
        return

    if event == "block":
        reason = validate_id_str(args.reason, "ERR_INVALID_ARGS")
        row["blocked_at_stage"] = stage
        row["stage"] = "blocked"
        row["blocker"] = reason
        row["reason"] = reason
        row["progress"] = now_ts
        state["progress"] = now_ts
        return

    if event == "harvested":
        require(stage == "pending", "ERR_STAGE_MISMATCH", f"Expected stage 'pending', got '{stage}'")
        if args.handle:
            handle = validate_id_str(args.handle)
            _check_unique_item_id(state, row, "handle", handle)
            row["handle"] = handle
        if args.raw_zip:
            row["raw_zip"] = str(args.raw_zip).strip()
        row["stage"] = "harvested"
    elif event == "zip_ready":
        require(stage in ("pending", "harvested"), "ERR_STAGE_MISMATCH", f"Expected pending/harvested, got '{stage}'")
        if args.handle:
            handle = validate_id_str(args.handle)
            _check_unique_item_id(state, row, "handle", handle)
            row["handle"] = handle
        if args.raw_zip:
            row["raw_zip"] = str(args.raw_zip).strip()
        row["ready_zip"] = validate_id_str(args.ready_zip, "ERR_INVALID_ARGS")
        if args.product_id:
            pid = validate_id_str(args.product_id)
            _check_unique_item_id(state, row, "store_product_id", pid)
            row["store_product_id"] = pid
        row["stage"] = "zip_ready"
    elif event == "artwork_importing":
        require(stage == "zip_ready", "ERR_STAGE_MISMATCH", f"Expected 'zip_ready', got '{stage}'")
        if args.product_id:
            pid = validate_id_str(args.product_id)
            _check_unique_item_id(state, row, "store_product_id", pid)
            row["store_product_id"] = pid
        row["stage"] = "artwork_importing"
    elif event == "artwork_saved":
        require(stage in ("zip_ready", "artwork_importing"), "ERR_STAGE_MISMATCH", f"Expected zip_ready/artwork_importing, got '{stage}'")
        aid = validate_id_str(args.artwork_id, "ERR_INVALID_ARGS")
        _check_unique_item_id(state, row, "pixozy_artwork_id", aid)
        row["pixozy_artwork_id"] = aid
        if args.product_id:
            pid = validate_id_str(args.product_id)
            _check_unique_item_id(state, row, "store_product_id", pid)
            row["store_product_id"] = pid
        row["stage"] = "artwork_saved"
    elif event == "campaign_creating":
        require(stage == "artwork_saved", "ERR_STAGE_MISMATCH", f"Expected 'artwork_saved', got '{stage}'")
        row["stage"] = "campaign_creating"
    elif event == "campaign_bound":
        require(stage in ("artwork_saved", "campaign_creating", "qa_repair"), "ERR_STAGE_MISMATCH", f"Unexpected stage '{stage}' for campaign_bound")
        cid = validate_id_str(args.campaign_id, "ERR_INVALID_ARGS")
        _check_unique_item_id(state, row, "pixozy_campaign_id", cid)
        row["pixozy_campaign_id"] = cid
        if args.preview_url:
            row["preview_url"] = str(args.preview_url).strip()
        row["stage"] = "campaign_bound"
    elif event == "qa_failed":
        require(stage in ("campaign_bound", "qa_repair"), "ERR_STAGE_MISMATCH", f"Expected campaign_bound/qa_repair, got '{stage}'")
        reason = validate_id_str(args.reason, "ERR_INVALID_ARGS")
        row["reason"] = reason
        row["qa_rounds"] = int(row.get("qa_rounds", 0)) + 1
        if row["qa_rounds"] > MAX_QA_ROUNDS:
            row["blocked_at_stage"] = stage
            row["stage"] = "blocked"
            row["blocker"] = f"qa_failed_{row['qa_rounds']}x:{reason}"
        else:
            row["stage"] = "qa_repair"
        row["progress"] = now_ts
        state["progress"] = now_ts
        return
    elif event == "qa_passed":
        require(stage in ("campaign_bound", "qa_repair"), "ERR_STAGE_MISMATCH", f"Expected campaign_bound/qa_repair, got '{stage}'")
        if args.preview_url:
            row["preview_url"] = str(args.preview_url).strip()
        row["stage"] = "qa_passed"
    elif event == "completed":
        require(stage == "qa_passed", "ERR_STAGE_MISMATCH", f"Item must pass visual QA before completed (got '{stage}')")
        dangling = open_temp_tabs_for_item(state, args.slug)
        require(
            not dangling,
            "ERR_TEMP_TABS_OPEN",
            f"Close task-owned temp tabs {sorted(dangling.keys())} before marking completed",
        )
        row["stage"] = "completed"
    else:
        raise LedgerError("ERR_INVALID_ARGS", f"Unsupported event '{event}'")

    row["fails"] = 0
    row["reason"] = None
    if getattr(args, "sales_channels_all", False):
        row["sales_channels_all"] = True
    row["progress"] = now_ts
    state["progress"] = now_ts


def _apply_batch_sales_channels_all(state: Dict[str, Any]) -> None:
    state["batch_sales_channels_all"] = True
    items = state.get("items", [])
    imported_candidates = [
        it for it in items
        if it.get("stage") != "blocked" and (it.get("stage") != "pending" or it.get("handle"))
    ]
    if imported_candidates:
        targets = imported_candidates
    else:
        non_blocked = [it for it in items if it.get("stage") != "blocked"]
        targets = non_blocked[: int(state.get("target") or len(non_blocked))]
    for it in targets:
        it["sales_channels_all"] = True


def handle_csv(state: Dict[str, Any], args: argparse.Namespace, now_ts: float) -> None:
    require(not state.get("global_blocker"), "ERR_GLOBAL_BLOCKED", "Clear global_blocker first")
    action = args.csv_action
    cur = state.get("batch_csv_state", "idle")
    if action == "intent":
        require(cur == "idle", "ERR_CSV_LOCKED", f"Batch CSV already in state '{cur}'; do not duplicate upload")
        if args.csv:
            state["batch_csv"] = str(args.csv).strip()
        state["batch_csv_state"] = "importing"
    elif action == "done":
        # Allow idempotent `csv done --sales-channels-all` right after an earlier `csv done`
        if cur == "imported" and getattr(args, "sales_channels_all", False):
            _apply_batch_sales_channels_all(state)
        else:
            require(cur in ("idle", "importing"), "ERR_CSV_LOCKED", f"Cannot finish CSV from state '{cur}'")
            if args.csv:
                state["batch_csv"] = str(args.csv).strip()
            state["batch_csv_state"] = "imported"
            if getattr(args, "sales_channels_all", False):
                _apply_batch_sales_channels_all(state)
    elif action == "channels-all":
        require(cur == "imported", "ERR_STAGE_MISMATCH", f"Run `csv done` before `csv channels-all` (got '{cur}')")
        _apply_batch_sales_channels_all(state)
    elif action == "reset":
        require(cur == "importing", "ERR_CSV_LOCKED", "Only an unconfirmed 'importing' CSV intent may be reset after store check")
        state["batch_csv_state"] = "idle"
    state["progress"] = now_ts


def handle_tabs(state: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    tabs = ensure_tabs(state)
    baseline = tabs["baseline"]
    opened = tabs["open"]
    st = tabs["stats"]
    action = args.tab_action

    if action == "baseline":
        tid = validate_id_str(args.tab_id)
        require(tid not in opened, "ERR_INVALID_ARGS", "Tab is already tracked as task-owned")
        baseline[tid] = {
            "url": str(args.url or "").strip(),
            "norm_url": normalize_url(args.url or ""),
            "title": str(args.title or "").strip(),
        }
    elif action == "open":
        tid = validate_id_str(args.tab_id)
        require(tid not in baseline, "ERR_BASELINE_TAB", "Cannot claim a pre-existing user baseline tab as task-owned")
        slot = args.slot
        require(slot in ALL_SLOTS, "ERR_INVALID_ARGS", f"Unknown slot '{slot}'")
        norm = normalize_url(args.url or "")
        # Deduplicate tracking-normalized URL across all open tabs (baseline + task-owned)
        if norm:
            for existing_id, meta in (*baseline.items(), *opened.items()):
                if existing_id != tid and meta.get("norm_url") == norm:
                    raise LedgerError(
                        "ERR_DUPLICATE_TAB_URL",
                        f"URL already open in tab '{existing_id}'; reuse via select_page instead of new_page",
                    )
        # Enforce 2 Anchor + 2 Temp Slot cap
        if slot in CAPPED_SINGLE_SLOTS:
            same_slot = [k for k, m in opened.items() if m.get("slot") == slot and k != tid]
            require(
                not same_slot,
                "ERR_TAB_SLOT_FULL",
                f"Slot '{slot}' already occupied by {same_slot}; close or reuse it first",
            )
        was_new = tid not in opened
        opened[tid] = {
            "slot": slot,
            "url": str(args.url or "").strip(),
            "norm_url": norm,
            "item": str(args.item).strip() if args.item else None,
        }
        if was_new and slot in TEMP_SLOTS:
            st["temp_opened"] += 1
    elif action == "close":
        tid = validate_id_str(args.tab_id)
        require(tid not in baseline, "ERR_BASELINE_TAB", "Refusing to close pre-existing user baseline tab")
        require(tid in opened, "ERR_TAB_NOT_FOUND", f"Tab '{tid}' is not in open task-owned tabs")
        meta = opened.pop(tid)
        if meta.get("slot") in TEMP_SLOTS:
            st["temp_closed"] += 1
    elif action == "list":
        pass

    counts = {slot: sum(1 for m in opened.values() if m.get("slot") == slot) for slot in ALL_SLOTS}
    return {
        "baseline_count": len(baseline),
        "baseline_ids": sorted(baseline.keys()),
        "open": opened,
        "counts": counts,
        "stats": st,
        "cleanup_receipt": format_tab_receipt(state),
    }


def record_event(db: sqlite3.Connection, now_iso: str, cmd: str, slug: Optional[str], detail: Dict[str, Any]) -> None:
    db.execute(
        "INSERT INTO events (at, cmd, slug, detail) VALUES (?, ?, ?, ?)",
        (now_iso, cmd, slug, json.dumps(detail, ensure_ascii=False, sort_keys=True)),
    )


def build_report(state: Dict[str, Any], now_ts: float, recent_events: List[Dict[str, Any]]) -> Dict[str, Any]:
    st = compute_status(state, now_ts)
    tabs = ensure_tabs(state)
    items_summary = [
        {
            "index": it["index"],
            "slug": it["slug"],
            "stage": it["stage"],
            "handle": it.get("handle"),
            "store_product_id": it.get("store_product_id"),
            "sales_channels_all": bool(it.get("sales_channels_all", False)),
            "pixozy_artwork_id": it.get("pixozy_artwork_id"),
            "pixozy_campaign_id": it.get("pixozy_campaign_id"),
            "preview_url": it.get("preview_url"),
            "blocker": it.get("blocker"),
        }
        for it in state["items"]
    ]
    unchecked_completed = [
        it["slug"] for it in state["items"]
        if it.get("stage") == "completed" and not it.get("sales_channels_all")
    ]
    unchecked_imported = [
        it["slug"] for it in state["items"]
        if it.get("stage") != "blocked"
        and not it.get("sales_channels_all")
        and (
            bool(it.get("store_product_id"))
            or it.get("stage") in ("artwork_saved", "campaign_bound", "qa_repair", "qa_passed", "completed")
        )
    ]
    return {
        **st,
        "items": items_summary,
        "sales_channels_unchecked_completed": unchecked_completed,
        "sales_channels_unchecked": unchecked_imported,
        "baseline_tab_count": len(tabs["baseline"]),
        "open_task_tabs": tabs["open"],
        "cleanup_receipt": format_tab_receipt(state),
        "recent_events": recent_events,
    }


def run(args: argparse.Namespace) -> Dict[str, Any]:
    path: Path = args.db.absolute()
    require(not path.is_symlink(), "ERR_SYMLINK_PATH", "Refusing symlink ledger path")
    now = datetime.now(timezone.utc)
    now_ts = now.timestamp()
    now_iso = now.isoformat(timespec="seconds")

    if args.command == "start":
        require(args.target > 0, "ERR_INVALID_ARGS", "--target must be > 0")
        urls: List[str] = list(args.urls or [])
        if args.urls_file:
            uf = Path(args.urls_file)
            require(uf.is_file(), "ERR_INVALID_ARGS", "urls-file not found")
            urls.extend(line.strip() for line in uf.read_text(encoding="utf-8").splitlines()
                        if line.strip() and not line.strip().startswith("#"))
        require(bool(urls), "ERR_INVALID_ARGS", "Provide at least one reference URL")
        state: Dict[str, Any] = {
            "schema_version": "2.0",
            "store_admin_url": str(args.store_admin_url or "").strip() or None,
            "target_locale": str(args.target_locale or "en").strip(),
            "target": args.target,
            "batch_csv": str(args.batch_csv or "").strip() or None,
            "batch_csv_state": "idle",
            "batch_sales_channels_all": False,
            "global_blocker": None,
            "progress": now_ts,
            "items": [],
            "tab_ledger": {"baseline": {}, "open": {}, "stats": {"temp_opened": 0, "temp_closed": 0}},
        }
        added = add_items(state, urls, now_ts)
        require(added > 0, "ERR_INVALID_ARGS", "No valid unique URLs supplied")
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError as exc:
            raise LedgerError("ERR_LEDGER_EXISTS", "Ledger already exists; run status/add instead of start") from exc
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE ledger (id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE events (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                "at TEXT NOT NULL, cmd TEXT NOT NULL, slug TEXT, detail TEXT NOT NULL)"
            )
            record_event(db, now_iso, "start", None, {"target": args.target, "added": added})
            db.execute("INSERT OR REPLACE INTO ledger VALUES (1, ?)", (json.dumps(state, ensure_ascii=False),))
            return compute_status(state, now_ts)

    require(path.is_file(), "ERR_LEDGER_MISSING", "Run start first to initialize ledger")
    delete_after_close = False
    result: Optional[Dict[str, Any]] = None
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=3)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
            "at TEXT NOT NULL, cmd TEXT NOT NULL, slug TEXT, detail TEXT NOT NULL)"
        )
        row_data = db.execute("SELECT data FROM ledger WHERE id=1").fetchone()
        require(row_data is not None, "ERR_LEDGER_MISSING", "Ledger row missing")
        state = json.loads(row_data[0])

        if args.command == "status":
            return compute_status(state, now_ts)
        if args.command == "report":
            ev_rows = db.execute(
                "SELECT seq, at, cmd, slug, detail FROM events ORDER BY seq DESC LIMIT 25"
            ).fetchall()
            recent = [{"seq": r[0], "at": r[1], "cmd": r[2], "slug": r[3], "detail": json.loads(r[4])}
                      for r in reversed(ev_rows)]
            return build_report(state, now_ts, recent)
        if args.command == "add":
            urls = list(args.urls or [])
            if args.urls_file:
                uf = Path(args.urls_file)
                require(uf.is_file(), "ERR_INVALID_ARGS", "urls-file not found")
                urls.extend(line.strip() for line in uf.read_text(encoding="utf-8").splitlines()
                            if line.strip() and not line.strip().startswith("#"))
            added = add_items(state, urls, now_ts)
            record_event(db, now_iso, "add", None, {"added": added})
        elif args.command == "csv":
            handle_csv(state, args, now_ts)
            record_event(db, now_iso, "csv", None, {
                "action": args.csv_action,
                "csv": state.get("batch_csv"),
                "sales_channels_all": bool(getattr(args, "sales_channels_all", False)),
            })
        elif args.command == "mark":
            handle_mark(state, args, now_ts)
            record_event(db, now_iso, "mark", args.slug, {
                "event": args.event,
                "reason": args.reason,
                **({"sales_channels_all": True} if getattr(args, "sales_channels_all", False) else {}),
            })
        elif args.command == "global-block":
            if args.clear:
                state["global_blocker"] = None
                state["progress"] = now_ts
                record_event(db, now_iso, "global-block", None, {"cleared": True})
            else:
                reason = validate_id_str(args.reason, "ERR_INVALID_ARGS")
                state["global_blocker"] = reason
                record_event(db, now_iso, "global-block", None, {"reason": reason})
        elif args.command == "tabs":
            res = handle_tabs(state, args)
            if args.tab_action != "list":
                record_event(db, now_iso, "tabs", getattr(args, "item", None), {"action": args.tab_action})
                db.execute("INSERT OR REPLACE INTO ledger VALUES (1, ?)", (json.dumps(state, ensure_ascii=False),))
            return res
        elif args.command == "finish":
            st = compute_status(state, now_ts)
            require(
                st["status"] == "completed" or args.force,
                "ERR_STAGE_MISMATCH",
                f"Batch is not completed (status={st['status']}, remaining={st['remaining']})",
            )
            open_temps = open_temp_tabs_for_item(state)
            require(
                not open_temps or args.force,
                "ERR_TEMP_TABS_OPEN",
                f"Close remaining temp tabs {sorted(open_temps.keys())} before finish",
            )
            ev_rows = db.execute(
                "SELECT seq, at, cmd, slug, detail FROM events ORDER BY seq DESC LIMIT 25"
            ).fetchall()
            recent = [{"seq": r[0], "at": r[1], "cmd": r[2], "slug": r[3], "detail": json.loads(r[4])}
                      for r in reversed(ev_rows)]
            rep = build_report(state, now_ts, recent)
            delete_after_close = not args.keep_db
            rep["ledger_deleted"] = delete_after_close
            result = rep
        else:
            raise LedgerError("ERR_INVALID_ARGS", f"Unknown command '{args.command}'")

        if result is None:
            db.execute("INSERT OR REPLACE INTO ledger VALUES (1, ?)", (json.dumps(state, ensure_ascii=False),))
            result = compute_status(state, now_ts)

    if delete_after_close:
        path.unlink(missing_ok=True)
    return result


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Pixozy Storefront Launch SQLite Batch Ledger")
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help="Workspace-local SQLite path (default ./.pixozy-launch.db)")
    sub = p.add_subparsers(dest="command", required=True)

    st = sub.add_parser("start", help="Initialize a new launch batch ledger")
    st.add_argument("--target", type=int, required=True, help="Target completed products count (e.g. 10)")
    st.add_argument("--store-admin-url", default="")
    st.add_argument("--target-locale", default="en")
    st.add_argument("--batch-csv", default="./batch-products-import.csv")
    st.add_argument("--urls-file", help="Optional newline-separated file of reference URLs")
    st.add_argument("urls", nargs="*", help="Reference product URLs (include extra backfill URLs if available)")

    ad = sub.add_parser("add", help="Append extra candidate/backfill reference URLs (deduplicated)")
    ad.add_argument("--urls-file")
    ad.add_argument("urls", nargs="*")

    sub.add_parser("status", help="Read current batch progress and exact next action")
    sub.add_parser("report", help="Print full delivery report, per-item IDs, and Chrome cleanup receipt")

    csv_p = sub.add_parser("csv", help="Track Track-1 merged batch CSV upload intent")
    csv_p.add_argument("csv_action", choices=["intent", "done", "channels-all", "reset"])
    csv_p.add_argument("--csv")
    csv_p.add_argument("--sales-channels-all", action="store_true", help="Record that ALL sales channels (管理销售渠道 -> 全选) were bulk-checked for the imported batch")

    mk = sub.add_parser("mark", help="Record an item progression, write-intent, QA round, or blocker")
    mk.add_argument("slug", help="Item slug from status/report")
    mk.add_argument(
        "event",
        choices=[
            "harvested", "zip_ready", "artwork_importing", "artwork_saved",
            "campaign_creating", "campaign_bound", "qa_failed", "qa_passed",
            "completed", "stuck", "block",
        ],
    )
    mk.add_argument("--handle")
    mk.add_argument("--raw-zip")
    mk.add_argument("--ready-zip")
    mk.add_argument("--product-id")
    mk.add_argument("--artwork-id")
    mk.add_argument("--campaign-id")
    mk.add_argument("--preview-url")
    mk.add_argument("--reason")
    mk.add_argument("--sales-channels-all", action="store_true", help="Record that ALL store sales channels (管理销售渠道 -> 全选) were checked and saved for this item")

    gb = sub.add_parser("global-block", help="Pause/resume entire batch on global login/CAPTCHA blocker")
    gb.add_argument("--reason")
    gb.add_argument("--clear", action="store_true")

    tb = sub.add_parser("tabs", help="Track Chrome baseline whitelist and 2+2 slot caps")
    tb_sub = tb.add_subparsers(dest="tab_action", required=True)
    tb_sub.add_parser("list")
    tb_b = tb_sub.add_parser("baseline")
    tb_b.add_argument("tab_id")
    tb_b.add_argument("--url", default="")
    tb_b.add_argument("--title", default="")
    tb_o = tb_sub.add_parser("open")
    tb_o.add_argument("tab_id")
    tb_o.add_argument("--slot", choices=list(ALL_SLOTS), required=True)
    tb_o.add_argument("--url", default="")
    tb_o.add_argument("--item")
    tb_c = tb_sub.add_parser("close")
    tb_c.add_argument("tab_id")

    fn = sub.add_parser("finish", help="Verify completion & zero open temp tabs, print report, and clean up DB")
    fn.add_argument("--keep-db", action="store_true")
    fn.add_argument("--force", action="store_true")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        out = run(args)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except LedgerError as exc:
        msg = f"{exc.code}: {exc.hint}" if exc.hint else exc.code
        print(json.dumps({"error": exc.code, "message": msg}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print(json.dumps({"error": "ERR_LEDGER_IO", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
