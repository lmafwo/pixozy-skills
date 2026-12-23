#!/usr/bin/env python3
"""Pixozy Skills Error Feedback Collector, Privacy Redactor & Optimization Aggregator.

Zero external dependencies (Python 3 stdlib only).
Zero silent telemetry: writes anonymized structured feedback locally by default,
generates a pre-filled GitHub Issue link + Markdown draft, aggregates recurring
defect patterns via `--stats`, and ONLY posts to a webhook when explicitly
requested via `--submit-webhook`.

Examples:
    # Collect privacy-redacted feedback from a defective model ZIP
    python3 collect_pixozy_feedback.py \\
        --zip ./raw-export.zip \\
        --category export-bug \\
        --source-platform Gossby \\
        --target-platform Shoplazza \\
        --collector-version 0.2.87 \\
        --stage 3-tools-zip \\
        --summary "Gossby 积木姓名牌：颜色切换不联动且姓名重影" \\
        --expected "切换 Red/Blue/Pink 实时更新底板且姓名只显示一次" \\
        --actual "切 Blue 后底板未变，姓名重影且暴露内部 Size 字段"

    # Aggregate collected feedback logs to spot top recurring issues for optimization
    python3 collect_pixozy_feedback.py --stats

    # Collect feedback from a defective store CSV
    python3 collect_pixozy_feedback.py --csv ./import.csv --category csv-launch --summary "主图底图泄露"
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import hmac
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from validate_pixozy_zip import SKILL_REPO_URL, read_skill_version, validate_zip

LAUNCH_SCRIPTS_DIR = SCRIPT_DIR.parents[1] / "pixozy-storefront-launch-qa" / "scripts"
if LAUNCH_SCRIPTS_DIR.is_dir():
    sys.path.insert(0, str(LAUNCH_SCRIPTS_DIR))

GITHUB_NEW_ISSUE_BASE = f"{SKILL_REPO_URL}/issues/new"
DEFAULT_PIXOZY_FEEDBACK_ENDPOINT = "https://app.getpixozy.com/api/public/skills-feedback"
DEFAULT_FEEDBACK_DIR = Path.home() / ".pixozy-skills" / "feedback"
FEISHU_WEBHOOK_RE = re.compile(
    r"^https://open\.(?:feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook/[A-Za-z0-9_-]{8,128}$"
)

VALID_CATEGORIES = (
    "export-bug",
    "import-bug",
    "preview-mismatch",
    "production-mismatch",
    "csv-launch",
    "skill-rule-gap",
    "false-positive",
    "feature-request",
)

VALID_STAGES = (
    "1-source",
    "2-collector",
    "3-tools-zip",
    "4-admin-import",
    "5-campaign-storefront",
    "unknown",
)

CATEGORY_LABELS: Dict[str, str] = {
    "export-bug": "bug,export",
    "import-bug": "bug,import",
    "preview-mismatch": "bug,preview",
    "production-mismatch": "bug,production",
    "csv-launch": "bug,csv-launch",
    "skill-rule-gap": "skills-rule,enhancement",
    "false-positive": "skills-rule,false-positive",
    "feature-request": "enhancement",
}

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
UNIX_HOME_RE = re.compile(r"(?:/Users|/home)/[^/\s'\"`]+")
WIN_HOME_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s'\"`]+")
SHOPIFY_NEW_ADMIN_RE = re.compile(
    r"(https?://admin\.shopify\.com/store/)([^/\s'\"`<>?#)\]]+)",
    re.IGNORECASE,
)
STORE_ADMIN_RE = re.compile(
    r"(https?://)([a-z0-9-]+)(\.(?:myshopify|myshoplaza|myshoplazza|shoplazza|myshopline|shoplineapp)\.com)",
    re.IGNORECASE,
)
BASIC_AUTH_URL_RE = re.compile(r"(https?://)([^/\s@'\"`<>]+):([^/\s@'\"`<>]+)@")
SECRET_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._\-]{12,}|shpat_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}|gh[opurs]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9\-]{10,}|sk_(?:live|test)_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_\-]{20,})",
    re.IGNORECASE,
)
URL_QUERY_RE = re.compile(r"(https?://[^\s'\"`<>?()\[\]]+)\?([^\s'\"`<>#()\[\]]+)")
LAYER_NUM_RE = re.compile(r"\bLayer\s+\d+\s*\([^)]*\)")
NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def redact_text(text: str) -> str:
    """Scrub PII, store subdomains, query tokens, API secrets, and local user paths."""
    if not text:
        return ""
    s = SECRET_RE.sub("<redacted-secret>", text)
    s = BASIC_AUTH_URL_RE.sub(r"\1<redacted-auth>@", s)
    s = URL_QUERY_RE.sub(r"\1?<redacted-query>", s)
    s = SHOPIFY_NEW_ADMIN_RE.sub(r"\1<redacted-shop>", s)
    s = STORE_ADMIN_RE.sub(r"\1<redacted-shop>\3", s)
    s = EMAIL_RE.sub("<redacted-email>", s)
    s = UNIX_HOME_RE.sub("<local-home>", s)
    s = WIN_HOME_RE.sub("<local-home>", s)
    return s


def _sanitize_single_line(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).strip()


def _escape_md_table_cell(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).replace("|", "\\|").strip()


def _normalize_msg_for_fingerprint(msg: str) -> str:
    s = redact_text(msg)
    s = LAYER_NUM_RE.sub("Layer <N>", s)
    s = re.sub(r"'[^']*'", "'<val>'", s)
    s = re.sub(r"https?://[^\s)]+", "<url>", s)
    s = NUM_RE.sub("<num>", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def compute_fingerprint(
    category: str,
    stage: str,
    source_platform: str,
    errors: List[str],
    warnings: List[str],
    summary_text: str,
) -> str:
    norm_sigs = sorted({_normalize_msg_for_fingerprint(m) for m in (errors + warnings)})
    basis = {
        "category": category,
        "stage": stage,
        "source_platform": source_platform.strip().lower(),
        "sigs": norm_sigs[:12] if norm_sigs else [_normalize_msg_for_fingerprint(summary_text)],
    }
    raw = json.dumps(basis, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def build_feedback_record(
    *,
    category: str,
    summary_text: str,
    expected: str = "",
    actual: str = "",
    source_platform: str = "",
    target_platform: str = "",
    collector_version: str = "",
    source_url: str = "",
    stage: str = "unknown",
    zip_path: Optional[Path] = None,
    csv_path: Optional[Path] = None,
    stage_notes: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    skill_ver = read_skill_version()
    now_iso = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    zip_diag: Optional[Dict[str, Any]] = None
    all_errors: List[str] = []
    all_warnings: List[str] = []

    if zip_path is not None:
        z_errors, z_warnings, z_summary = validate_zip(zip_path)
        redacted_errors = [redact_text(e) for e in z_errors]
        redacted_warnings = [redact_text(w) for w in z_warnings]
        all_errors.extend(redacted_errors)
        all_warnings.extend(redacted_warnings)
        bf = z_summary.get("buyer_form") if isinstance(z_summary.get("buyer_form"), dict) else {}
        zip_diag = {
            "file_ext": zip_path.suffix.lower() or ".zip",
            "format": z_summary.get("format"),
            "canvas": z_summary.get("canvas"),
            "template_count": z_summary.get("template_count", 0),
            "layer_count": z_summary.get("layer_count", 0),
            "preview_only_count": len(z_summary.get("preview_only_layers") or []),
            "production_count": len(z_summary.get("production_layers") or []),
            "buyer_visible_always_count": len(bf.get("visible_always") or []),
            "buyer_conditional_count": len(bf.get("visible_conditional") or []),
            "buyer_hidden_count": len(bf.get("hidden_properly") or []),
            "buyer_leaked_count": len(bf.get("leaked_by_mismatch") or []),
            "compatibility": z_summary.get("compatibility"),
            "error_count": len(redacted_errors),
            "warning_count": len(redacted_warnings),
            "errors": redacted_errors[:25],
            "warnings": redacted_warnings[:25],
        }

    csv_diag: Optional[Dict[str, Any]] = None
    if csv_path is not None:
        try:
            from validate_store_csv import validate_store_csv  # type: ignore

            c_errors, c_warnings, c_summary = validate_store_csv(csv_path)
            r_ce = [redact_text(e) for e in c_errors]
            r_cw = [redact_text(w) for w in c_warnings]
            all_errors.extend(r_ce)
            all_warnings.extend(r_cw)
            csv_diag = {
                "row_count": c_summary.get("row_count", 0),
                "product_count": len(c_summary.get("products") or []),
                "error_count": len(r_ce),
                "warning_count": len(r_cw),
                "errors": r_ce[:25],
                "warnings": r_cw[:25],
            }
        except Exception as exc:
            csv_diag = {"error": f"CSV validator unavailable: {redact_text(str(exc))}"}

    clean_summary = redact_text(summary_text.strip())
    clean_expected = redact_text(expected.strip())
    clean_actual = redact_text(actual.strip())
    clean_source_url = redact_text(source_url.strip())
    fp = compute_fingerprint(category, stage, source_platform, all_errors, all_warnings, clean_summary)

    record: Dict[str, Any] = {
        "schema_version": "1.0",
        "created_at": now_iso,
        "fingerprint": fp,
        "skill_version": skill_ver,
        "category": category,
        "stage": stage,
        "summary": clean_summary,
        "environment": {
            "source_platform": redact_text(source_platform.strip()) or "unknown",
            "target_platform": redact_text(target_platform.strip()) or "unknown",
            "collector_version": redact_text(collector_version.strip()) or "unknown",
            "source_url": clean_source_url,
        },
        "details": {
            "expected": clean_expected,
            "actual": clean_actual,
            "stage_notes": {k: redact_text(v) for k, v in (stage_notes or {}).items() if v},
        },
        "zip_diagnostics": zip_diag,
        "csv_diagnostics": csv_diag,
        "privacy_redacted": True,
    }
    return record


def render_github_issue_markdown(record: Dict[str, Any]) -> Tuple[str, str]:
    """Return (issue_title, issue_body_markdown) safely redacted for public GitHub Issues."""
    env = record["environment"]
    cat = record["category"]
    prefix_map = {
        "export-bug": "[Export Bug]",
        "import-bug": "[Import Bug]",
        "preview-mismatch": "[Preview Mismatch]",
        "production-mismatch": "[Production Mismatch]",
        "csv-launch": "[CSV Launch]",
        "skill-rule-gap": "[Skills Rule Gap]",
        "false-positive": "[Skills False Positive]",
        "feature-request": "[Feature Request]",
    }
    title = f"{prefix_map.get(cat, '[Feedback]')} {_sanitize_single_line(record['summary'])} (#{record['fingerprint']})"

    lines: List[str] = [
        "## 一、基础与环境信息",
        f"- 反馈分类：`{cat}` | 初步定位阶段：`{record['stage']}` | 指纹：`{record['fingerprint']}`",
        f"- Skills 版本：`v{record['skill_version']}`",
        f"- 来源平台：{env['source_platform']}",
        f"- 目标店铺平台：{env['target_platform']}",
        f"- 采集插件版本：{env['collector_version']}",
    ]
    if env.get("source_url"):
        lines.append(f"- 参考商品链接：{env['source_url']}")

    lines.extend(["", "## 二、现象与预期"])
    lines.append(f"- **实际表现**：{record['details']['actual'] or '（请补充）'}")
    lines.append(f"- **预期效果**：{record['details']['expected'] or '（请补充）'}")

    zd = record.get("zip_diagnostics")
    if isinstance(zd, dict):
        compat = zd.get("compatibility") if isinstance(zd.get("compatibility"), dict) else {}
        risks = compat.get("risk_counts") if isinstance(compat.get("risk_counts"), dict) else {}
        active_risks = {k: v for k, v in risks.items() if isinstance(v, int) and v > 0}
        lines.extend([
            "",
            "## 三、自动化 ZIP 诊断摘要（已脱敏）",
            f"- 模型格式：`{zd.get('format')}` | 画布：`{zd.get('canvas')}` | 模板数：`{zd.get('template_count')}` | 图层数：`{zd.get('layer_count')}`（预览专用 `{zd.get('preview_only_count')}` / 生产输出 `{zd.get('production_count')}`）",
            f"- 兼容性状态：`{compat.get('status', 'UNKNOWN')}` | 生产稿就绪：`{compat.get('production_ready')}`",
            f"- 已识别组件：`{', '.join(compat.get('detected_components') or ['basic'])}`",
            f"- 风险计数：`{json.dumps(active_risks, ensure_ascii=False) if active_risks else '{}'}`",
            f"- 买家可见字段统计：常驻 `{zd.get('buyer_visible_always_count')}` / 条件联动 `{zd.get('buyer_conditional_count')}` / 已隐藏 `{zd.get('buyer_hidden_count')}` / 错配泄露 `{zd.get('buyer_leaked_count')}`",
        ])
        if zd.get("errors"):
            lines.append("\n### 关键错误 (Errors)")
            for e in zd["errors"][:10]:
                lines.append(f"- ❌ {e}")
        if zd.get("warnings"):
            lines.append("\n### 关键告警 (Warnings)")
            for w in zd["warnings"][:10]:
                lines.append(f"- ⚠️ {w}")

    cd = record.get("csv_diagnostics")
    if isinstance(cd, dict):
        lines.extend([
            "",
            "## 三（附）、CSV 校验摘要（已脱敏）",
            f"- 行数：`{cd.get('row_count')}` | 商品数：`{cd.get('product_count')}` | 错误：`{cd.get('error_count')}` | 告警：`{cd.get('warning_count')}`",
        ])
        for e in (cd.get("errors") or [])[:8]:
            lines.append(f"- ❌ {e}")

    snotes = record["details"].get("stage_notes") or {}
    lines.extend([
        "",
        "## 四、四阶段排查定位",
        "| 阶段 | 观察结果 |",
        "| :--- | :--- |",
        f"| 1. 来源站点 | {_escape_md_table_cell(snotes.get('1-source', '待补充'))} |",
        f"| 2. 采集助手 | {_escape_md_table_cell(snotes.get('2-collector', '待补充'))} |",
        f"| 3. Pixozy Tools 导出 ZIP | {_escape_md_table_cell(snotes.get('3-tools-zip', '见上方自动化诊断摘要'))} |",
        f"| 4. Admin 导入 JSON / 营销活动 | {_escape_md_table_cell(snotes.get('4-admin-import', '待补充'))} |",
        "",
        "## 五、隐私保护说明",
        "- 本报告由 `collect_pixozy_feedback.py` 自动脱敏生成（已清除邮箱、本地路径、店铺后台子域名、签名查询串与密钥）。",
        "- 如需提供原始导出 `.zip`、人工修复对照 `.zip` 或 Admin `artwork.json`，请通过**私下渠道**发给开发，勿直接上传到公开 Issue。",
    ])
    return title, "\n".join(lines) + "\n"


def build_prefilled_github_issue_url(title: str, body: str, category: str, max_url_bytes: int = 6000) -> str:
    labels = CATEGORY_LABELS.get(category, "feedback")
    suffix = "\n\n...(完整内容请从本地 github-issue-draft.md 复制)"
    clipped = body
    while True:
        params = {"title": title, "labels": labels, "body": clipped}
        url = f"{GITHUB_NEW_ISSUE_BASE}?{urllib.parse.urlencode(params)}"
        if len(url) <= max_url_bytes or len(clipped) <= 200:
            return url
        next_len = max(200, int(len(clipped) * 0.72) - len(suffix))
        clipped = body[:next_len].rstrip() + suffix


def render_support_copy_card(record: Dict[str, Any], receipt_id: str = "") -> str:
    """Render a compact 8-line plain-text card for merchants to paste into WeChat / Feishu support."""
    env = record["environment"]
    zd = record.get("zip_diagnostics") if isinstance(record.get("zip_diagnostics"), dict) else None
    cd = record.get("csv_diagnostics") if isinstance(record.get("csv_diagnostics"), dict) else None
    compat = zd.get("compatibility") if zd and isinstance(zd.get("compatibility"), dict) else {}
    risks = compat.get("risk_counts") if isinstance(compat.get("risk_counts"), dict) else {}
    active_risks = [f"{k}={v}" for k, v in risks.items() if isinstance(v, int) and v > 0]

    lines = [
        f"【Pixozy 脱敏问题反馈】{('回执 ' + receipt_id + ' | ') if receipt_id else ''}指纹 #{record['fingerprint']}",
        f"分类/阶段：{record['category']} / {record['stage']} | Skills v{record['skill_version']}",
        f"来源→店铺：{env['source_platform']} → {env['target_platform']} | 采集插件：{env['collector_version']}",
        f"问题摘要：{_sanitize_single_line(record['summary'])}",
    ]
    if env.get("source_url"):
        lines.append(f"参考链接：{env['source_url']}")
    if zd:
        lines.append(
            f"ZIP 诊断：状态={compat.get('status', 'UNKNOWN')} | 画布={zd.get('canvas')} | "
            f"图层={zd.get('layer_count')} | 错误={zd.get('error_count')} 告警={zd.get('warning_count')}"
        )
        if active_risks:
            lines.append(f"风险项：{', '.join(active_risks)}")
        if zd.get("errors"):
            lines.append(f"首要错误：{zd['errors'][0]}")
    elif cd:
        lines.append(
            f"CSV 校验：商品={cd.get('product_count')} | 错误={cd.get('error_count')} 告警={cd.get('warning_count')}"
        )
    if record["details"].get("actual"):
        lines.append(f"实际表现：{_sanitize_single_line(record['details']['actual'])[:160]}")
    lines.append("（本卡片已自动脱敏；如需提供原始 ZIP 排查，请附带上方回执号/指纹私发客服）")
    return "\n".join(lines) + "\n"


def sign_feishu_webhook(timestamp_seconds: str, secret: str) -> str:
    string_to_sign = f"{timestamp_seconds}\n{secret}".encode("utf-8")
    digest = hmac.new(string_to_sign, b"", digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def build_feishu_card_payload(
    record: Dict[str, Any],
    receipt_id: str = "",
    feishu_secret: str = "",
    now_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """Format an anonymized feedback record as a native Feishu Bot interactive card."""
    env = record["environment"]
    zd = record.get("zip_diagnostics") if isinstance(record.get("zip_diagnostics"), dict) else None
    cd = record.get("csv_diagnostics") if isinstance(record.get("csv_diagnostics"), dict) else None
    compat = zd.get("compatibility") if zd and isinstance(zd.get("compatibility"), dict) else {}
    status = str(compat.get("status") or ("BLOCKED" if cd and cd.get("error_count", 0) > 0 else "REPORTED"))
    color = "red" if (status == "BLOCKED" or record["category"].endswith(("-bug", "-mismatch"))) else ("orange" if status == "NEEDS_REVIEW" else "blue")

    fields: List[Dict[str, Any]] = []
    if receipt_id:
        fields.append({"is_short": True, "text": {"tag": "lark_md", "content": f"**回执单号**\n{receipt_id}"}})
    fields.extend([
        {"is_short": True, "text": {"tag": "lark_md", "content": f"**去重指纹**\n#{record['fingerprint']}"}},
        {"is_short": True, "text": {"tag": "lark_md", "content": f"**分类 / 阶段**\n{record['category']} / {record['stage']}"}},
        {"is_short": True, "text": {"tag": "lark_md", "content": f"**来源 → 店铺**\n{env['source_platform']} → {env['target_platform']}"}},
        {"is_short": True, "text": {"tag": "lark_md", "content": f"**Skills / 采集插件**\nv{record['skill_version']} / {env['collector_version']}"}},
        {"is_short": True, "text": {"tag": "lark_md", "content": f"**兼容状态**\n{status}"}},
    ])

    summary_lines = [f"**问题摘要**：{_sanitize_single_line(record['summary'])}"]
    if env.get("source_url"):
        summary_lines.append(f"**参考链接**：{env['source_url']}")
    if record["details"].get("actual"):
        summary_lines.append(f"**实际表现**：{record['details']['actual']}")
    if record["details"].get("expected"):
        summary_lines.append(f"**预期效果**：{record['details']['expected']}")

    elements: List[Dict[str, Any]] = [
        {"tag": "div", "fields": fields},
        {"tag": "hr"},
        {"tag": "markdown", "content": "\n".join(summary_lines)},
    ]

    if zd:
        risks = compat.get("risk_counts") if isinstance(compat.get("risk_counts"), dict) else {}
        active_risks = [f"{k}={v}" for k, v in risks.items() if isinstance(v, int) and v > 0]
        zip_lines = [
            f"**ZIP 诊断**：格式 `{zd.get('format')}` | 画布 `{zd.get('canvas')}` | 模板 `{zd.get('template_count')}` | 图层 `{zd.get('layer_count')}`（预览专用 {zd.get('preview_only_count')} / 生产 {zd.get('production_count')}）",
            f"**已识别组件**：{', '.join(compat.get('detected_components') or ['basic'])}",
        ]
        if active_risks:
            zip_lines.append(f"**风险计数**：{', '.join(active_risks)}")
        if zd.get("errors"):
            zip_lines.append(f"**关键错误（{zd.get('error_count')}）**：\n" + "\n".join(f"- {e}" for e in zd["errors"][:5]))
        if zd.get("warnings"):
            zip_lines.append(f"**关键告警（{zd.get('warning_count')}）**：\n" + "\n".join(f"- {w}" for w in zd["warnings"][:5]))
        elements.extend([{"tag": "hr"}, {"tag": "markdown", "content": "\n".join(zip_lines)}])

    if cd:
        csv_lines = [
            f"**CSV 校验**：行数 `{cd.get('row_count')}` | 商品数 `{cd.get('product_count')}` | 错误 `{cd.get('error_count')}` | 告警 `{cd.get('warning_count')}`"
        ]
        if cd.get("errors"):
            csv_lines.append("**关键错误**：\n" + "\n".join(f"- {e}" for e in cd["errors"][:5]))
        elements.extend([{"tag": "hr"}, {"tag": "markdown", "content": "\n".join(csv_lines)}])

    elements.append({
        "tag": "note",
        "elements": [{"tag": "plain_text", "content": "由 pixozy-skills 自动脱敏生成（无密钥/隐私/原始 ZIP）。"}],
    })

    header_suffix = f" · {receipt_id}" if receipt_id else f" · #{record['fingerprint']}"
    payload: Dict[str, Any] = {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "template": color,
                "title": {"tag": "plain_text", "content": f"[Pixozy Skills 反馈] {record['category']}{header_suffix}"},
            },
            "elements": elements,
        },
    }
    if feishu_secret:
        ts_str = str(now_ts if now_ts is not None else int(datetime.datetime.now(datetime.timezone.utc).timestamp()))
        payload["timestamp"] = ts_str
        payload["sign"] = sign_feishu_webhook(ts_str, feishu_secret)
    return payload


def save_feedback_bundle(record: Dict[str, Any], out_dir: Path) -> Dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    base_name = f"{ts}-{record['fingerprint']}"
    bundle_dir = out_dir / base_name
    suffix_idx = 2
    while bundle_dir.exists():
        bundle_dir = out_dir / f"{base_name}-{suffix_idx}"
        suffix_idx += 1
    bundle_dir.mkdir(parents=True, exist_ok=False)

    title, md_body = render_github_issue_markdown(record)
    support_card = render_support_copy_card(record)
    json_path = bundle_dir / "feedback-record.json"
    md_path = bundle_dir / "github-issue-draft.md"
    card_path = bundle_dir / "support-copy-card.txt"
    log_path = out_dir / "feedback-log.jsonl"

    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(f"# {title}\n\n{md_body}", encoding="utf-8")
    card_path.write_text(support_card, encoding="utf-8")
    with log_path.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(record, ensure_ascii=False) + "\n")

    return {"bundle_dir": bundle_dir, "json": json_path, "markdown": md_path, "support_card": card_path, "log": log_path}


def aggregate_feedback_stats(out_dir: Path) -> Dict[str, Any]:
    log_path = out_dir / "feedback-log.jsonl"
    if not log_path.is_file():
        return {"total_records": 0, "unique_fingerprints": 0, "by_category": {}, "by_stage": {}, "by_source_platform": {}, "top_risks": {}, "top_fingerprints": []}

    records: List[Dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                records.append(obj)
        except Exception:
            continue

    by_cat: Counter[str] = Counter()
    by_stage: Counter[str] = Counter()
    by_src: Counter[str] = Counter()
    risk_totals: Counter[str] = Counter()
    fp_counts: Counter[str] = Counter()
    fp_sample_summary: Dict[str, str] = {}

    for rec in records:
        by_cat[str(rec.get("category") or "unknown")] += 1
        by_stage[str(rec.get("stage") or "unknown")] += 1
        env = rec.get("environment") if isinstance(rec.get("environment"), dict) else {}
        by_src[str(env.get("source_platform") or "unknown")] += 1
        fp = str(rec.get("fingerprint") or "unknown")
        fp_counts[fp] += 1
        if fp not in fp_sample_summary and rec.get("summary"):
            fp_sample_summary[fp] = str(rec["summary"])
        zd = rec.get("zip_diagnostics") if isinstance(rec.get("zip_diagnostics"), dict) else {}
        compat = zd.get("compatibility") if isinstance(zd.get("compatibility"), dict) else {}
        rc = compat.get("risk_counts") if isinstance(compat.get("risk_counts"), dict) else {}
        for rk, rv in rc.items():
            if isinstance(rv, int) and rv > 0:
                risk_totals[rk] += rv

    top_fps = [
        {"fingerprint": fp, "count": cnt, "sample_summary": fp_sample_summary.get(fp, "")}
        for fp, cnt in fp_counts.most_common(10)
    ]
    return {
        "total_records": len(records),
        "unique_fingerprints": len(fp_counts),
        "by_category": dict(by_cat.most_common()),
        "by_stage": dict(by_stage.most_common()),
        "by_source_platform": dict(by_src.most_common()),
        "top_risks": dict(risk_totals.most_common()),
        "top_fingerprints": top_fps,
    }


def submit_webhook(
    url: str,
    record: Dict[str, Any],
    timeout: float = 6.0,
    webhook_format: str = "auto",
    feishu_secret: str = "",
) -> Tuple[bool, str]:
    if not url.lower().startswith("https://"):
        return False, "Webhook URL must use https://"
    is_feishu = webhook_format == "feishu" or (webhook_format == "auto" and bool(FEISHU_WEBHOOK_RE.match(url)))
    body_obj: Dict[str, Any] = (
        build_feishu_card_payload(record, feishu_secret=feishu_secret) if is_feishu else record
    )
    data = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"PixozySkillsFeedback/{record.get('skill_version', '0.0.0')}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_text = resp.read().decode("utf-8", errors="replace")
            if not (200 <= resp.status < 300):
                return False, f"HTTP {resp.status}"
            if is_feishu and resp_text:
                try:
                    parsed = json.loads(resp_text)
                    code = parsed.get("code", parsed.get("StatusCode", 0))
                    if isinstance(code, int) and code != 0:
                        msg = parsed.get("msg") or parsed.get("StatusMessage") or "unknown error"
                        return False, f"Feishu error code={code}: {msg}"
                except Exception:
                    pass
            return True, f"HTTP {resp.status} ({'feishu card' if is_feishu else 'raw json'})"
    except Exception as exc:
        return False, str(exc)


def submit_to_pixozy(
    record: Dict[str, Any],
    endpoint: str = "",
    timeout: float = 8.0,
) -> Tuple[bool, str, str]:
    """Submit anonymized feedback to Pixozy's no-login relay endpoint. Returns (ok, receipt_id, detail)."""
    target = (endpoint or os.environ.get("PIXOZY_FEEDBACK_ENDPOINT") or DEFAULT_PIXOZY_FEEDBACK_ENDPOINT).strip()
    if not target.lower().startswith("https://"):
        return False, "", "Pixozy feedback endpoint must use https://"
    data = json.dumps(record, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        target,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": f"PixozySkillsFeedback/{record.get('skill_version', '0.0.0')}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_text = resp.read().decode("utf-8", errors="replace")
            parsed: Dict[str, Any] = {}
            try:
                raw_p = json.loads(resp_text)
                if isinstance(raw_p, dict):
                    parsed = raw_p
            except Exception:
                pass
            if 200 <= resp.status < 300 and parsed.get("ok") is not False:
                receipt_id = str(parsed.get("receiptId") or "")
                return True, receipt_id, f"HTTP {resp.status}"
            err_msg = str(parsed.get("error") or f"HTTP {resp.status}")
            return False, "", err_msg
    except Exception as exc:
        return False, "", str(exc)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Collect privacy-redacted Pixozy error feedback, generate GitHub Issue drafts, and aggregate recurring issues."
    )
    parser.add_argument("--zip", dest="zip_path", help="Optional Pixozy model ZIP to auto-diagnose and include anonymized stats")
    parser.add_argument("--csv", dest="csv_path", help="Optional store CSV to auto-validate and include anonymized stats")
    parser.add_argument("--category", choices=VALID_CATEGORIES, default="export-bug", help="Feedback category")
    parser.add_argument("--stage", choices=VALID_STAGES, default="unknown", help="Suspected pipeline stage where issue occurred")
    parser.add_argument("--source-platform", default="", help="Source site (e.g. Gossby, Duckbe, Macorner, Custom)")
    parser.add_argument("--target-platform", default="", help="Target storefront (Shopify, Shoplazza, Shopline)")
    parser.add_argument("--collector-version", default="", help="Pixozy Chrome Collector version (e.g. 0.2.87)")
    parser.add_argument("--source-url", default="", help="Reference product URL")
    parser.add_argument("--summary", default="", help="Concise 1-line summary of the defect")
    parser.add_argument("--expected", default="", help="Expected storefront/production behavior")
    parser.add_argument("--actual", default="", help="Actual observed defect")
    parser.add_argument(
        "--stage-note",
        action="append",
        default=[],
        help="Optional 4-stage observation in 'stage=note' format (repeatable, e.g. --stage-note '1-source=Blue shows blue plate')",
    )
    parser.add_argument("--out-dir", default=str(DEFAULT_FEEDBACK_DIR), help="Directory for local feedback bundles & feedback-log.jsonl")
    parser.add_argument("--stats", action="store_true", help="Print aggregated feedback statistics from feedback-log.jsonl")
    parser.add_argument(
        "--submit-pixozy",
        action="store_true",
        help="Explicitly submit the redacted JSON record to Pixozy's no-login feedback relay (forwards to Pixozy Feishu team, returns a receipt ID; zero GitHub account required)",
    )
    parser.add_argument(
        "--submit-webhook",
        default="",
        help="Explicitly POST the redacted record to an HTTPS webhook URL (auto-formats Feishu Bot interactive cards), or pass 'env' to use PIXOZY_FEEDBACK_WEBHOOK",
    )
    parser.add_argument(
        "--webhook-format",
        choices=("auto", "feishu", "raw"),
        default="auto",
        help="Payload format for --submit-webhook (default: auto-detect Feishu Bot URLs)",
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--version", action="store_true", help="Show current Pixozy Skills version")

    args = parser.parse_args(argv)
    if args.version:
        print(f"pixozy-skills feedback collector v{read_skill_version()} ({SKILL_REPO_URL})")
        return 0

    out_dir = Path(args.out_dir).expanduser()

    if args.stats:
        stats = aggregate_feedback_stats(out_dir)
        if args.json:
            print(json.dumps(stats, ensure_ascii=False, indent=2))
        else:
            print(f"=== Pixozy 错误反馈聚合统计 (Skills v{read_skill_version()}) ===")
            print(f"日志目录: {out_dir}")
            print(f"累计收集: {stats['total_records']} 条 | 去重指纹: {stats['unique_fingerprints']} 类")
            if stats["by_category"]:
                print("• 按分类:", ", ".join(f"{k}={v}" for k, v in stats["by_category"].items()))
            if stats["by_stage"]:
                print("• 按阶段:", ", ".join(f"{k}={v}" for k, v in stats["by_stage"].items()))
            if stats["by_source_platform"]:
                print("• 按来源平台:", ", ".join(f"{k}={v}" for k, v in stats["by_source_platform"].items()))
            if stats["top_risks"]:
                print("• 高频风险项:", ", ".join(f"{k}={v}" for k, v in stats["top_risks"].items()))
            if stats["top_fingerprints"]:
                print("• Top 高频问题指纹:")
                for item in stats["top_fingerprints"]:
                    print(f"   - [{item['fingerprint']}] ×{item['count']} | {item['sample_summary']}")
        return 0

    if not args.summary and not args.zip_path and not args.csv_path:
        parser.print_help()
        return 2

    zip_p = Path(args.zip_path) if args.zip_path else None
    if zip_p is not None and not zip_p.is_file():
        print(f"Error: ZIP file not found: {zip_p}", file=sys.stderr)
        return 2
    csv_p = Path(args.csv_path) if args.csv_path else None
    if csv_p is not None and not csv_p.is_file():
        print(f"Error: CSV file not found: {csv_p}", file=sys.stderr)
        return 2

    parsed_stage_notes: Dict[str, str] = {}
    for raw_note in args.stage_note:
        if "=" in raw_note:
            k, v = raw_note.split("=", 1)
            k = k.strip()
            v = v.strip()
            if k and v:
                parsed_stage_notes[k] = v

    summary_text = args.summary.strip() or (
        f"ZIP 诊断异常 ({zip_p.suffix or '.zip'})" if zip_p else "CSV 上架校验异常"
    )
    record = build_feedback_record(
        category=args.category,
        summary_text=summary_text,
        expected=args.expected,
        actual=args.actual,
        source_platform=args.source_platform,
        target_platform=args.target_platform,
        collector_version=args.collector_version,
        source_url=args.source_url,
        stage=args.stage,
        zip_path=zip_p,
        csv_path=csv_p,
        stage_notes=parsed_stage_notes,
    )
    saved = save_feedback_bundle(record, out_dir)
    title, md_body = render_github_issue_markdown(record)
    issue_url = build_prefilled_github_issue_url(title, md_body, record["category"])

    pixozy_result: Optional[Dict[str, Any]] = None
    receipt_id = ""
    if args.submit_pixozy:
        ok, receipt_id, detail = submit_to_pixozy(record)
        pixozy_result = {"submitted": ok, "receiptId": receipt_id, "detail": detail}
        if ok and receipt_id:
            # Refresh support copy card with the official receipt ID
            saved["support_card"].write_text(render_support_copy_card(record, receipt_id=receipt_id), encoding="utf-8")

    webhook_result: Optional[Dict[str, Any]] = None
    sw = args.submit_webhook.strip()
    webhook_url = os.environ.get("PIXOZY_FEEDBACK_WEBHOOK", "").strip() if sw.lower() == "env" else sw
    feishu_secret = os.environ.get("PIXOZY_FEISHU_SECRET", "").strip()
    if webhook_url:
        ok, detail = submit_webhook(
            webhook_url,
            record,
            webhook_format=args.webhook_format,
            feishu_secret=feishu_secret,
        )
        webhook_result = {"submitted": ok, "detail": detail}
    elif sw.lower() == "env":
        webhook_result = {"submitted": False, "detail": "PIXOZY_FEEDBACK_WEBHOOK environment variable is not set"}

    support_card_text = saved["support_card"].read_text(encoding="utf-8")

    if args.json:
        print(json.dumps({
            "record": record,
            "files": {k: str(v) for k, v in saved.items()},
            "support_copy_card": support_card_text,
            "github_issue_url": issue_url,
            **({"pixozy_relay": pixozy_result} if pixozy_result is not None else {}),
            **({"webhook": webhook_result} if webhook_result is not None else {}),
        }, ensure_ascii=False, indent=2))
    else:
        print(f"=== Pixozy 错误反馈包已生成 (Skills v{record['skill_version']}) ===")
        print(f"指纹: #{record['fingerprint']} | 分类: {record['category']} | 阶段: {record['stage']}")
        print(f"• 脱敏 JSON 记录: {saved['json']}")
        print(f"• 微信/客服极简复制卡: {saved['support_card']}")
        print(f"• GitHub Issue 草稿: {saved['markdown']}")
        print(f"• 本地汇总台账: {saved['log']}")
        if pixozy_result is not None:
            icon = "✅" if pixozy_result["submitted"] else "❌"
            rcpt_str = f" | 回执单号: {pixozy_result['receiptId']}" if pixozy_result.get("receiptId") else ""
            print(f"\n{icon} Pixozy 官方免登录上报: {pixozy_result['detail']}{rcpt_str}")
        if webhook_result is not None:
            icon = "✅" if webhook_result["submitted"] else "❌"
            print(f"\n{icon} Webhook 推送: {webhook_result['detail']}")
        print("\n📋 微信/飞书客服极简复制卡（无 GitHub 账号可直接复制发客服）:")
        print(support_card_text.rstrip())
        print(f"\n🔗 （可选 · 开发者）一键打开预填 GitHub Issue:\n  {issue_url}")

    if (pixozy_result is not None and not pixozy_result["submitted"]) or (
        webhook_result is not None and not webhook_result["submitted"]
    ):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
