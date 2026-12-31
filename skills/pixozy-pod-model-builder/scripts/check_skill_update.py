#!/usr/bin/env python3
"""Zero-dependency, 24h-cached, non-blocking update checker for Pixozy Agent Skills.

Designed for Codex, Antigravity, Claude Code, and Cursor sandboxes:
  - Uses workspace-local cache `./.pixozy-update-check.json` (24h TTL on success,
    30m negative-cache TTL when offline/blocked) so repeated invocations perform
    0 network calls and never spam sandbox permission dialogs.
  - Races GitHub raw `VERSION` and GitHub `tags` API in parallel (default 3.5s
    cap) using `curl` (respects macOS/Linux/Windows proxies, SOCKS5, and fast
    IPv4/IPv6 fallback) -> `urllib` fallback -> `git ls-remote --tags` fallback
    (when curl is absent or HTTP hits rate limits/invalid responses).
  - Validates strict `X.Y.Z` SemVer (rejecting captive-portal / proxy HTML).
  - Always exits 0 (non-blocking) and NEVER modifies or overwrites local files.

Usage:
    # Silent session-entry check (prints ONLY when a newer version exists)
    python3 check_skill_update.py --quiet

    # Explicit manual check (bypasses 24h cache)
    python3 check_skill_update.py --force

    # Structured JSON output
    python3 check_skill_update.py --json
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

SKILL_REPO_URL = "https://github.com/lmafwo/pixozy-skills"
SKILL_REPO_GIT_URL = "https://github.com/lmafwo/pixozy-skills.git"
SKILL_CHANGELOG_URL = f"{SKILL_REPO_URL}/blob/main/CHANGELOG.md"
UPDATE_COMMAND = "npx skills add lmafwo/pixozy-skills"
DEFAULT_CACHE_NAME = ".pixozy-update-check.json"
DEFAULT_TTL_SECONDS = 24 * 3600
DEFAULT_ERROR_TTL_SECONDS = 30 * 60
DEFAULT_TIMEOUT_SECONDS = 3.5
SEMVER_RE = re.compile(r"^v?(\d+\.\d+\.\d+)$")
TAG_REF_RE = re.compile(r"refs/tags/v?(\d+\.\d+\.\d+)$")


def _skill_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def read_skill_name() -> str:
    return _skill_dir().name


def read_skill_version() -> str:
    ver_file = _skill_dir() / "VERSION"
    if ver_file.is_file():
        return ver_file.read_text(encoding="utf-8").strip() or "unknown"
    return "2.7.4"


def parse_strict_semver(raw: Any) -> Optional[Tuple[int, int, int]]:
    if not isinstance(raw, str):
        return None
    m = SEMVER_RE.match(raw.strip())
    if not m:
        return None
    parts = m.group(1).split(".")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def normalize_strict_semver(raw: Any) -> Optional[str]:
    parsed = parse_strict_semver(raw)
    if parsed is None:
        return None
    return f"{parsed[0]}.{parsed[1]}.{parsed[2]}"


def is_newer_version(remote: Any, local: Any) -> bool:
    rp = parse_strict_semver(remote)
    lp = parse_strict_semver(local)
    if rp is None or lp is None:
        return False
    return rp > lp


def _fetch_http_curl(url: str, timeout: float, user_agent: str) -> Tuple[Optional[str], Optional[str]]:
    curl_bin = shutil.which("curl")
    if not curl_bin:
        return None, "curl_not_found"
    try:
        proc = subprocess.run(
            [
                curl_bin,
                "-fsSL",
                "--max-time",
                f"{max(0.5, float(timeout)):.1f}",
                "-H",
                f"User-Agent: {user_agent}",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=max(1.0, float(timeout) + 1.0),
        )
        if proc.returncode != 0:
            err = (proc.stderr or f"curl_exit_{proc.returncode}").strip().splitlines()
            return None, err[-1][:160] if err else f"curl_exit_{proc.returncode}"
        return proc.stdout, None
    except Exception as exc:
        return None, str(exc)[:160]


def _fetch_http_urllib(url: str, timeout: float, user_agent: str) -> Tuple[Optional[str], Optional[str]]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace"), None
    except Exception as exc:
        return None, str(exc)[:160]


def _extract_highest_tag_from_json(body: str) -> Optional[str]:
    try:
        data = json.loads(body)
    except Exception:
        return None
    if not isinstance(data, list):
        return None
    best_tuple: Optional[Tuple[int, int, int]] = None
    best_ver: Optional[str] = None
    for item in data:
        if not isinstance(item, dict):
            continue
        ver = normalize_strict_semver(item.get("name"))
        if not ver:
            continue
        tup = parse_strict_semver(ver)
        if tup is not None and (best_tuple is None or tup > best_tuple):
            best_tuple = tup
            best_ver = ver
    return best_ver


def _fetch_latest_via_git_tags(timeout: float) -> Tuple[Optional[str], Optional[str]]:
    git_bin = shutil.which("git")
    if not git_bin:
        return None, "git_not_found"
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        proc = subprocess.run(
            [git_bin, "ls-remote", "--tags", "--refs", SKILL_REPO_GIT_URL],
            capture_output=True,
            text=True,
            timeout=max(1.5, float(timeout)),
            env=env,
        )
        if proc.returncode != 0:
            err = (proc.stderr or f"git_exit_{proc.returncode}").strip().splitlines()
            return None, err[-1][:160] if err else f"git_exit_{proc.returncode}"
        best_tuple: Optional[Tuple[int, int, int]] = None
        best_ver: Optional[str] = None
        for line in proc.stdout.splitlines():
            m = TAG_REF_RE.search(line.strip())
            if not m:
                continue
            ver = m.group(1)
            tup = parse_strict_semver(ver)
            if tup is not None and (best_tuple is None or tup > best_tuple):
                best_tuple = tup
                best_ver = ver
        if best_ver:
            return best_ver, None
        return None, "no_semver_tags"
    except Exception as exc:
        return None, str(exc)[:160]


def probe_remote_version(
    skill_name: str,
    local_version: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    http_getter: Optional[Callable[[str, float, str], Tuple[Optional[str], Optional[str]]]] = None,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return (remote_version, source_label, error_message)."""
    raw_url = f"https://raw.githubusercontent.com/lmafwo/pixozy-skills/main/skills/{skill_name}/VERSION"
    tags_url = "https://api.github.com/repos/lmafwo/pixozy-skills/tags?per_page=15"
    ua = f"PixozySkills/{local_version}"
    errors: List[str] = []

    if http_getter is not None:
        # Deterministic sequential order when caller injects a mock/custom http_getter
        body, err = http_getter(raw_url, timeout, ua)
        if body is not None:
            ver = normalize_strict_semver(body.strip())
            if ver:
                return ver, "github_raw_custom", None
            errors.append("raw_invalid_semver")
        elif err:
            errors.append(f"raw:{err}")

        body, err = http_getter(tags_url, timeout, ua)
        if body is not None:
            ver = _extract_highest_tag_from_json(body)
            if ver:
                return ver, "github_tags_custom", None
            errors.append("tags_invalid_json")
        elif err:
            errors.append(f"tags:{err}")
        return None, None, "; ".join(errors) or "unreachable"

    use_curl = bool(shutil.which("curl"))
    getter = _fetch_http_curl if use_curl else _fetch_http_urllib
    transport = "curl" if use_curl else "urllib"

    def _try_raw() -> Tuple[Optional[str], str, Optional[str]]:
        body, err = getter(raw_url, timeout, ua)
        if body is not None:
            ver = normalize_strict_semver(body.strip())
            if ver:
                return ver, f"github_raw_{transport}", None
            return None, f"github_raw_{transport}", "raw_invalid_semver"
        return None, f"github_raw_{transport}", f"raw:{err or 'failed'}"

    def _try_tags() -> Tuple[Optional[str], str, Optional[str]]:
        body, err = getter(tags_url, timeout, ua)
        if body is not None:
            ver = _extract_highest_tag_from_json(body)
            if ver:
                return ver, f"github_tags_{transport}", None
            return None, f"github_tags_{transport}", "tags_invalid_json"
        return None, f"github_tags_{transport}", f"tags:{err or 'failed'}"

    # Race GitHub raw VERSION and GitHub tags API in parallel so a blocked raw host never adds extra latency
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    futs = [pool.submit(_try_raw), pool.submit(_try_tags)]
    try:
        for fut in concurrent.futures.as_completed(futs, timeout=max(1.0, float(timeout) + 1.2)):
            ver, src, err = fut.result()
            if ver:
                pool.shutdown(wait=False, cancel_futures=True)
                return ver, src, None
            if err:
                errors.append(err)
    except concurrent.futures.TimeoutError:
        errors.append("http_timeout")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    # Final fallback: git ls-remote --tags (skip when curl already timed out on both GitHub hosts to stay fast)
    all_curl_timeouts = use_curl and bool(errors) and all("timed out" in e.lower() or "timeout" in e.lower() for e in errors)
    if not all_curl_timeouts:
        ver, err = _fetch_latest_via_git_tags(timeout)
        if ver:
            return ver, "git_ls_remote", None
        if err:
            errors.append(f"git:{err}")

    return None, None, "; ".join(errors) or "unreachable"


def _read_cache(cache_path: Path) -> Optional[Dict[str, Any]]:
    try:
        if cache_path.is_symlink() or not cache_path.is_file():
            return None
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_cache(cache_path: Path, payload: Dict[str, Any]) -> None:
    try:
        if cache_path.is_symlink():
            return
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        # Never block or crash in read-only workspaces
        pass


def check_for_skill_update(
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    force: bool = False,
    use_cache: bool = True,
    cache_path: Optional[Path] = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    error_ttl_seconds: int = DEFAULT_ERROR_TTL_SECONDS,
    now_ts: Optional[float] = None,
    http_getter: Optional[Callable[[str, float, str], Tuple[Optional[str], Optional[str]]]] = None,
) -> Dict[str, Any]:
    skill_name = read_skill_name()
    local_ver = read_skill_version()
    now = float(now_ts) if now_ts is not None else time.time()
    cpath = cache_path if cache_path is not None else (Path.cwd() / DEFAULT_CACHE_NAME)

    base: Dict[str, Any] = {
        "skill": skill_name,
        "local_version": local_ver,
        "remote_version": None,
        "update_available": False,
        "from_cache": False,
        "source": None,
        "repo_url": SKILL_REPO_URL,
        "changelog_url": SKILL_CHANGELOG_URL,
        "update_command": UPDATE_COMMAND,
        "skipped": False,
        "error": None,
    }

    if os.environ.get("PIXOZY_SKILLS_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes"):
        base["skipped"] = True
        return base

    if use_cache and not force:
        cached = _read_cache(cpath)
        if cached is not None:
            checked_at = cached.get("checked_at")
            if isinstance(checked_at, (int, float)) and not isinstance(checked_at, bool):
                age = now - float(checked_at)
                cached_remote = normalize_strict_semver(cached.get("remote_version"))
                if cached_remote and 0 <= age < ttl_seconds:
                    base["remote_version"] = cached_remote
                    base["update_available"] = is_newer_version(cached_remote, local_ver)
                    base["from_cache"] = True
                    base["source"] = cached.get("source")
                    return base
                if cached.get("error") and 0 <= age < error_ttl_seconds:
                    base["from_cache"] = True
                    base["error"] = str(cached["error"])
                    return base

    remote_ver, source, err = probe_remote_version(
        skill_name=skill_name,
        local_version=local_ver,
        timeout=timeout,
        http_getter=http_getter,
    )
    base["remote_version"] = remote_ver
    base["source"] = source
    base["error"] = err
    base["update_available"] = is_newer_version(remote_ver, local_ver)

    if use_cache:
        _write_cache(
            cpath,
            {
                "checked_at": now,
                "skill": skill_name,
                "local_version_at_check": local_ver,
                "remote_version": remote_ver,
                "source": source,
                "error": err,
            },
        )
    return base


def format_update_notice(info: Dict[str, Any], quiet: bool = False) -> str:
    if info.get("skipped"):
        return "" if quiet else f"ℹ️  已跳过版本检查 (PIXOZY_SKILLS_NO_UPDATE_CHECK=1)，当前版本: v{info['local_version']}"
    if info.get("update_available") and info.get("remote_version"):
        return (
            f"⬆️  发现新版 Pixozy Skills: v{info['remote_version']}（当前本地 v{info['local_version']}）\n"
            f"更新说明: {info['changelog_url']}\n"
            f"一键更新: {info['update_command']}  （或本地仓库执行 git pull）"
        )
    if quiet:
        return ""
    if info.get("error"):
        return f"当前版本: v{info['local_version']}（检查远端跳过/失败: {info['error']}；仓库: {info['repo_url']}）"
    cache_note = "，命中24h缓存" if info.get("from_cache") else ""
    return f"✅ 当前已是最新版 Pixozy Skills: v{info['local_version']}（{info['repo_url']}{cache_note}）"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check for newer Pixozy Skills releases (24h cached, non-blocking, zero dependencies)."
    )
    parser.add_argument("--quiet", action="store_true", help="Print ONLY when a newer version is available (silent if up-to-date or offline)")
    parser.add_argument("--force", action="store_true", help="Bypass 24h local cache and query remote now")
    parser.add_argument("--no-cache", action="store_true", help="Do not read or write local cache file")
    parser.add_argument("--cache-file", type=Path, default=None, help="Custom cache path (default: ./.pixozy-update-check.json)")
    parser.add_argument("--ttl-hours", type=float, default=24.0, help="Cache TTL in hours (default: 24)")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_SECONDS, help="Per-request timeout in seconds (default: 3.5)")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    info = check_for_skill_update(
        timeout=args.timeout,
        force=args.force,
        use_cache=not args.no_cache,
        cache_path=args.cache_file,
        ttl_seconds=max(60, int(args.ttl_hours * 3600)),
    )
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        msg = format_update_notice(info, quiet=args.quiet)
        if msg:
            print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
