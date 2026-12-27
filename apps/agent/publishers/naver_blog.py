"""네이버 블로그 업로더 — SmartEditor ONE 고신뢰 자동화 엔진 (Playwright + 로컬 크롬 세션).

- 모든 Playwright 셀렉터는 `SELECTORS` 한 곳에 다중 폴백 체인으로 관리한다 (CLAUDE.md §5.5).
- 선택적으로 `NAVER_SELECTORS_URL` 원격 핫픽스 JSON 을 받아 재배포 없이 셀렉터를 갱신한다.
- Web UI 원클릭 로그인(`login_interactive`), 셀렉터 자가 점검(`check_selectors`),
  리치 블록/로컬 사진/임시저장·예약·비공개·공개 발행을 지원한다.
"""
from __future__ import annotations

import asyncio
import copy
import platform
import random
import re
import shutil
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from ..core.config import settings
from ..core.schemas import (
    BlogContent,
    NaverLoginResponse,
    NaverSelectorCheckResponse,
    NaverStatusResponse,
    PublishResult,
    SelectorCheckItem,
)
from . import naver_formatter, naver_image, naver_store
from ._common import explain_error

SELECTOR_VERSION = "builtin-v2"

# 모든 Playwright 셀렉터의 단일 진실 공급원 (우선순위 폴백 리스트)
SELECTORS: dict[str, list[str]] = {
    "editor_frame": [
        "iframe#mainFrame",
        "iframe[name='mainFrame']",
    ],
    "title": [
        ".se-documentTitle .se-text-paragraph",
        "[data-name='documentTitle'] .se-text-paragraph",
        ".se-title-text .se-text-paragraph",
    ],
    "body": [
        ".se-component.se-text .se-text-paragraph",
        ".se-main-container .se-text-paragraph",
        "[contenteditable='true']",
    ],
    "popup_cancel": [
        ".se-popup-button-cancel",
        "button[class*='popup_cancel']",
        "button:has-text('취소')",
    ],
    "help_close": [
        ".se-help-panel-close-button",
        "button[aria-label*='도움말 닫기']",
        "button[class*='help_panel_close']",
    ],
    "toolbar_image": [
        "button[data-name='image']",
        "button[aria-label*='사진']",
        ".se-toolbar-item-image button",
        "button:has-text('사진')",
    ],
    "toolbar_quote": [
        "button[data-name='quotation']",
        "button[aria-label*='인용구']",
        ".se-toolbar-item-quotation button",
    ],
    "toolbar_divider": [
        "button[data-name='horizontal-line']",
        "button[aria-label*='구분선']",
        ".se-toolbar-item-horizontal-line button",
    ],
    "toolbar_bold": [
        "button[data-name='bold']",
        "button[aria-label*='굵게']",
        ".se-toolbar-item-bold button",
    ],
    "image_caption": [
        ".se-caption .se-text-paragraph",
        "figcaption .se-text-paragraph",
    ],
    "image_representative": [
        "button:has-text('대표')",
        "button[class*='represent']",
        "label:has-text('대표')",
    ],
    "save_draft": [
        "button[class*='save_btn']",
        "button[aria-label*='저장']",
        "button:has-text('저장')",
    ],
    "publish_open": [
        "button[class*='publish_btn']",
        "button[aria-label*='발행']",
        "button:has-text('발행')",
    ],
    "category_toggle": [
        "button[aria-label*='카테고리']",
        "div[class*='category'] button",
        "button[class*='selectbox_button']",
    ],
    "category_option": [
        "ul[class*='option_list'] li button",
        "ul[class*='category'] li",
        "[role='option']",
    ],
    "visibility_private": [
        "label[for*='private']",
        "input[value='private']",
        "label:has-text('비공개')",
    ],
    "visibility_public": [
        "label[for*='all']",
        "label[for*='public']",
        "input[value='all']",
        "label:has-text('전체공개')",
    ],
    "schedule_radio": [
        "label[for*='reserve']",
        "label:has-text('예약')",
        "input[value='reserve']",
    ],
    "schedule_date": [
        "input[class*='input_date']",
        "input[placeholder*='날짜']",
        "input[type='date']",
    ],
    "schedule_hour": [
        "select[class*='hour']",
        "select[aria-label*='시']",
    ],
    "schedule_minute": [
        "select[class*='minute']",
        "select[aria-label*='분']",
    ],
    "tag_input": [
        "input#tag-input",
        "input[class*='tag_input']",
        "input[placeholder*='태그']",
    ],
    "publish_confirm": [
        "button[class*='confirm_btn']",
        "div[class*='layer_publish'] button:has-text('발행')",
    ],
    "captcha_frame": [
        "iframe[src*='captcha']",
        "[id*='captcha']",
        "[class*='captcha']",
    ],
}

REQUIRED_SELECTOR_KEYS = ("editor_frame", "title", "body", "save_draft", "publish_open")

_MODE_LABELS = {
    "draft": "임시저장",
    "private": "비공개 발행",
    "scheduled": "예약 발행",
    "public": "전체공개 발행",
}

_RESERVED_BLOG_SEGMENTS = {
    "",
    "myblog.naver",
    "postlist.naver",
    "postview.naver",
    "prologue",
    "section",
    "admin",
    "nidlogin",
    "story",
}

_browser_lock = asyncio.Lock()
_remote_cache: dict[str, Any] = {
    "url": "",
    "fetched_at": 0.0,
    "version": SELECTOR_VERSION,
    "selectors": None,
}


class NaverPublishError(Exception):
    """사용자 친화적 장애 코드와 복구 힌트를 담은 네이버 업로더 예외."""

    def __init__(self, error_code: str, action_hint: str, user_message: str) -> None:
        super().__init__(user_message)
        self.error_code = error_code
        self.action_hint = action_hint
        self.user_message = user_message


def _map_error(exc: Exception) -> tuple[str, str, str]:
    """예외를 상용 6대 표준 장애 코드(error_code, action_hint, 한국어 안내)로 매핑한다."""
    if isinstance(exc, NaverPublishError):
        return exc.error_code, exc.action_hint, exc.user_message
    if isinstance(exc, FileNotFoundError):
        return (
            "IMAGE_NOT_FOUND",
            "reupload_image",
            f"첨부한 사진 파일을 찾을 수 없습니다. 사진을 다시 선택해 주세요. ({exc})",
        )

    if isinstance(exc, httpx.HTTPError):
        return "NETWORK_ERROR", "retry_later", explain_error(exc)

    msg = str(exc)
    low = msg.lower()
    if any(k in low for k in ("nidlogin", "login", "로그인", "session")):
        return (
            "NAVER_NOT_LOGGED_IN",
            "relogin",
            "네이버 로그인이 풀렸습니다. [네이버 다시 로그인] 버튼을 눌러 세션을 연결해 주세요.",
        )
    if any(k in low for k in ("captcha", "캡차", "보안 확인")):
        return (
            "CAPTCHA_DETECTED",
            "open_browser",
            "네이버 보안 확인(캡차)이 감지되었습니다. 열린 브라우저에서 인증을 완료한 뒤 다시 시도해 주세요.",
        )
    if any(k in low for k in ("singletonlock", "already running", "사용 중", "profile_locked")):
        return (
            "PROFILE_LOCKED",
            "retry_later",
            "자동화 브라우저 창이 이미 열려 있거나 작업 중입니다. 잠시 후 다시 시도해 주세요.",
        )
    if any(k in low for k in ("executable", "chrome", "msedge", "browser", "채널")):
        return (
            "CHROME_NOT_FOUND",
            "install_chrome",
            "PC에서 Chrome 브라우저를 찾지 못했습니다. Chrome 을 설치한 뒤 다시 시도해 주세요.",
        )
    if any(k in low for k in ("image", "이미지", "사진", "no such file")):
        return (
            "IMAGE_NOT_FOUND",
            "reupload_image",
            f"첨부한 사진 파일이 이동되었거나 삭제되었습니다. 사진을 다시 올려 주세요. ({msg})",
        )
    return (
        "SELECTOR_BROKEN",
        "copy_html",
        f"네이버 에디터 화면 조작에 실패했습니다 ({type(exc).__name__}). [서식 포함 복사]로 붙여넣거나 [에디터 점검]을 실행해 주세요.",
    )


def markdown_to_plain(md: str) -> list[str]:
    """하위호환용 단순 문단 변환기 (내부적으로는 naver_formatter 사용 권장)."""
    lines = []
    for raw in naver_formatter.strip_image_markers(md).splitlines():
        t = re.sub(r"^#{1,6}\s*", "", raw).strip()
        t = re.sub(r"^[-*]\s+", "• ", t)
        lines.append(t)
    return lines


def _extract_blog_id_from_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.netloc not in ("blog.naver.com", "m.blog.naver.com"):
        return ""
    qs = parse_qs(parsed.query)
    if "blogId" in qs and qs["blogId"]:
        cand = qs["blogId"][0].strip()
        if cand and cand.lower() not in _RESERVED_BLOG_SEGMENTS:
            return cand
    parts = [p for p in parsed.path.split("/") if p]
    if parts:
        first = parts[0].strip()
        if first.lower() not in _RESERVED_BLOG_SEGMENTS and "." not in first:
            return first
    return ""


def _parse_schedule_datetime(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    return datetime.fromisoformat(normalized)


def validate(c: BlogContent, *, dry_run: bool = False) -> list[str]:
    """발행 전 제목·본문(마커 제외 300자)·예약시간·이미지 파일·블로그 ID 를 검증한다."""
    errs: list[str] = []
    if not c.title.strip():
        errs.append("제목이 비어 있습니다")

    stripped_body = naver_formatter.strip_image_markers(c.body_markdown)
    if len(stripped_body) < 300:
        errs.append("본문이 너무 짧습니다 (사진 슬롯 제외 300자 미만)")

    if not dry_run and not naver_store.resolve_blog_id():
        errs.append("NAVER_BLOG_ID 미설정 — 먼저 네이버 로그인을 연결해 주세요")

    opts = c.naver_options
    if opts.mode == "scheduled":
        try:
            dt = _parse_schedule_datetime(opts.scheduled_at)
        except ValueError:
            dt = None
        if dt is None:
            errs.append("예약 발행 날짜·시간 형식이 올바르지 않습니다")
        else:
            now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
            if dt.replace(minute=dt.minute // 10 * 10, second=0, microsecond=0) <= now:
                errs.append("예약 발행 시간은 현재 시각 이후여야 합니다 (10분 단위로 내림)")

    if opts.mode != "draft" and not (opts.allow_comment and opts.allow_search):
        errs.append("댓글·검색 허용 끄기는 아직 자동 적용이 안 돼요. 임시저장 후 네이버에서 직접 바꿔 주세요")

    for img in c.images:
        if not img.local_path or not Path(img.local_path).is_file():
            errs.append(f"첨부 이미지 파일을 찾을 수 없습니다: {img.filename or img.local_path}")

    return errs


async def get_effective_selectors(force_refresh: bool = False) -> tuple[dict[str, list[str]], str]:
    """내장 셀렉터에 원격 핫픽스 JSON(`NAVER_SELECTORS_URL`)을 병합해 돌려준다."""
    merged: dict[str, list[str]] = copy.deepcopy(SELECTORS)
    remote_url = settings.naver_selectors_url.strip()
    if not remote_url:
        return merged, SELECTOR_VERSION

    now = time.monotonic()
    if (
        not force_refresh
        and _remote_cache["url"] == remote_url
        and _remote_cache["selectors"] is not None
        and (now - float(_remote_cache["fetched_at"])) < settings.naver_selectors_cache_ttl_sec
    ):
        for k, v in _remote_cache["selectors"].items():
            merged[k] = list(v)
        return merged, str(_remote_cache["version"])

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(remote_url)
            resp.raise_for_status()
            payload = resp.json()
        raw_map = payload.get("selectors", payload) if isinstance(payload, dict) else {}
        version = str(payload.get("version", "remote")) if isinstance(payload, dict) else "remote"
        overrides: dict[str, list[str]] = {}
        if isinstance(raw_map, dict):
            for key, val in raw_map.items():
                if isinstance(val, list):
                    cleaned = [str(s).strip() for s in val if str(s).strip()]
                    if cleaned:
                        overrides[str(key)] = cleaned
                        merged[str(key)] = cleaned
        _remote_cache.update(
            {
                "url": remote_url,
                "fetched_at": now,
                "version": version,
                "selectors": overrides,
            }
        )
        return merged, version
    except Exception:
        return merged, SELECTOR_VERSION


def check_chrome_available() -> bool:
    """브라우저를 띄우지 않고 시스템 Chrome/Edge 또는 Playwright Chromium 존재 여부를 확인한다."""
    for exe in ("chrome", "google-chrome", "chromium", "msedge"):
        if shutil.which(exe):
            return True

    system = platform.system()
    candidates: list[Path] = []
    if system == "Windows":
        candidates = [
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        ]
    elif system == "Darwin":
        candidates = [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
    else:
        candidates = [
            Path("/usr/bin/google-chrome"),
            Path("/usr/bin/chromium"),
            Path("/usr/bin/chromium-browser"),
        ]
    if any(p.is_file() for p in candidates):
        return True

    pw_cache = Path.home() / "AppData/Local/ms-playwright" if system == "Windows" else Path.home() / ".cache/ms-playwright"
    return pw_cache.exists() and any(pw_cache.glob("chromium*"))


def get_status(profile_id: str = "default") -> NaverStatusResponse:
    """현재 네이버 블로그 연동 상태, 오늘 발행 건수, 크롬 가용 여부를 반환한다."""
    acct = naver_store.get_naver_account(profile_id)
    blog_id = naver_store.resolve_blog_id(profile_id)
    profile_exists = settings.profile_dir.exists()
    chrome_ok = check_chrome_available()
    today_cnt = naver_store.count_today_publishes(profile_id)

    if acct["session_state"] == "expired":
        state = "expired"
        msg = "네이버 로그인 세션이 만료되었습니다. 다시 로그인해 주세요."
    elif blog_id and profile_exists:
        state = "connected"
        msg = f"네이버 블로그(@{blog_id}) 연결됨"
    else:
        state = "not_connected"
        msg = "네이버 로그인을 연결하면 원클릭 임시저장·발행을 쓸 수 있습니다."

    version = str(_remote_cache["version"]) if _remote_cache["selectors"] else SELECTOR_VERSION
    return NaverStatusResponse(
        state=state,  # type: ignore[arg-type]
        blog_id=blog_id,
        chrome_available=chrome_ok,
        profile_exists=profile_exists,
        categories=list(acct.get("categories") or []),
        selector_version=version,
        today_publish_count=today_cnt,
        last_checked_at=acct.get("last_checked_at"),
        message=msg,
    )


async def _launch(headless: bool):
    from playwright.async_api import async_playwright

    pw = await async_playwright().start()
    settings.profile_dir.mkdir(parents=True, exist_ok=True)
    launch_kwargs: dict[str, Any] = {
        "headless": headless,
        "viewport": {"width": 1280, "height": 900},
        "locale": "ko-KR",
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    try:
        ctx = await pw.chromium.launch_persistent_context(
            str(settings.profile_dir), channel="chrome", **launch_kwargs
        )
    except Exception:
        # 시스템 Chrome 이 없는 환경에서는 Playwright 기본 Chromium 으로 폴백
        ctx = await pw.chromium.launch_persistent_context(str(settings.profile_dir), **launch_kwargs)
    return pw, ctx


async def _human_delay(min_s: float = 0.25, max_s: float = 0.75) -> None:
    await asyncio.sleep(random.uniform(min_s, max_s))


async def _resolve_locator(root: Any, selectors: list[str], timeout_ms: int = 3000):
    """셀렉터 체인을 순서대로 탐색해 첫 번째로 매칭되는 Locator 와 문자열을 반환한다."""
    for sel in selectors:
        loc = root.locator(sel)
        try:
            if await loc.count() > 0:
                return loc.first, sel
        except Exception:
            continue
    # 동적 렌더링을 위해 1순위 셀렉터 잠깐 대기 후 재시도
    if selectors:
        try:
            await root.locator(selectors[0]).first.wait_for(state="attached", timeout=timeout_ms)
            return root.locator(selectors[0]).first, selectors[0]
        except Exception:
            pass
    return None, None


async def _dismiss_popups(frame: Any, selectors: dict[str, list[str]]) -> None:
    for key in ("popup_cancel", "help_close"):
        loc, _ = await _resolve_locator(frame, selectors.get(key, []), timeout_ms=500)
        if loc is not None:
            try:
                await loc.click(timeout=1500)
                await _human_delay(0.2, 0.4)
            except Exception:
                pass


async def _has_captcha(page: Any, frame: Any, selectors: dict[str, list[str]]) -> bool:
    for root in (page, frame):
        for sel in selectors.get("captcha_frame", []):
            try:
                if await root.locator(sel).count() > 0:
                    return True
            except Exception:
                continue
    return False


async def _scrape_categories(page: Any, blog_id: str) -> list[str]:
    """블로그 홈/글목록 페이지에서 카테고리명을 추출한다 (실패해도 빈 리스트 반환)."""
    try:
        await page.goto(f"https://blog.naver.com/PostList.naver?blogId={blog_id}", wait_until="domcontentloaded", timeout=15000)
        names = await page.evaluate(
            """() => {
                const els = document.querySelectorAll("a[href*='categoryNo='], .category_list a, #category-list a");
                const out = [];
                for (const el of els) {
                    const txt = (el.textContent || "").replace(/\\(\\d+\\)\\s*$/, "").trim();
                    if (txt && txt !== "전체보기" && !out.includes(txt)) out.push(txt);
                }
                return out.slice(0, 30);
            }"""
        )
        return [str(x).strip() for x in (names or []) if str(x).strip()]
    except Exception:
        return []


async def login_interactive(timeout_sec: int = 180, profile_id: str = "default") -> NaverLoginResponse:
    """보이는 크롬 창으로 네이버 로그인을 유도하고 완료 시 blog_id·카테고리를 자동 추출한다."""
    if _browser_lock.locked():
        return NaverLoginResponse(ok=False, message="이미 다른 브라우저 작업이 실행 중입니다. 잠시 후 다시 시도해 주세요.")

    pw = ctx = None
    async with _browser_lock:
        try:
            pw, ctx = await _launch(headless=False)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto("https://nid.naver.com/nidlogin.login", wait_until="domcontentloaded")

            deadline = time.monotonic() + timeout_sec
            logged_in = False
            while time.monotonic() < deadline:
                cur_url = page.url or ""
                host = urlparse(cur_url).netloc
                if host.endswith("naver.com") and host != "nid.naver.com":
                    logged_in = True
                    break
                await asyncio.sleep(1.0)

            if not logged_in:
                return NaverLoginResponse(
                    ok=False,
                    message="로그인 대기 시간이 초과되었습니다. 다시 [네이버 로그인 연결]을 눌러 주세요.",
                )

            await page.goto("https://blog.naver.com/MyBlog.naver", wait_until="domcontentloaded", timeout=20000)
            await asyncio.sleep(1.2)
            blog_id = _extract_blog_id_from_url(page.url) or naver_store.resolve_blog_id(profile_id)
            categories = await _scrape_categories(page, blog_id) if blog_id else []
            now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
            naver_store.save_naver_account(
                profile_id,
                blog_id=blog_id,
                categories=categories,
                session_state="connected" if blog_id else "not_connected",
                last_checked_at=now_iso,
            )
            if not blog_id:
                return NaverLoginResponse(
                    ok=True,
                    blog_id="",
                    categories=categories,
                    message="네이버 로그인은 완료되었지만 블로그 ID를 자동으로 찾지 못했습니다. 네이버 블로그를 1회 개설한 뒤 다시 시도해 주세요.",
                )
            return NaverLoginResponse(
                ok=True,
                blog_id=blog_id,
                categories=categories,
                message=f"네이버 블로그(@{blog_id}) 연결 완료! 카테고리 {len(categories)}개를 불러왔습니다.",
            )
        except Exception as e:  # noqa: BLE001
            _, _, msg = _map_error(e)
            return NaverLoginResponse(ok=False, message=msg)
        finally:
            if ctx:
                await ctx.close()
            if pw:
                await pw.stop()


async def check_selectors(profile_id: str = "default") -> NaverSelectorCheckResponse:
    """글쓰기 화면까지만 열어(저장/발행 금지) SELECTORS 각 키의 매칭 개수를 점검한다."""
    selectors, version = await get_effective_selectors(force_refresh=True)
    blog_id = naver_store.resolve_blog_id(profile_id)
    if not blog_id:
        return NaverSelectorCheckResponse(
            ok=False,
            selector_version=version,
            message="먼저 [네이버 로그인 연결]을 완료해 블로그 ID를 설정해 주세요.",
        )
    if _browser_lock.locked():
        return NaverSelectorCheckResponse(
            ok=False,
            selector_version=version,
            message="다른 브라우저 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.",
        )

    pw = ctx = None
    async with _browser_lock:
        try:
            pw, ctx = await _launch(settings.naver_headless)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(f"https://blog.naver.com/{blog_id}?Redirect=Write", wait_until="domcontentloaded", timeout=25000)

            if "nidlogin" in (page.url or ""):
                naver_store.save_naver_account(profile_id, session_state="expired")
                return NaverSelectorCheckResponse(
                    ok=False,
                    selector_version=version,
                    message="로그인 세션이 만료되어 글쓰기 화면에 들어가지 못했습니다. 다시 로그인해 주세요.",
                )

            frame_loc, matched_frame_sel = await _resolve_locator(page, selectors["editor_frame"], timeout_ms=8000)
            frame = page.frame_locator(matched_frame_sel or selectors["editor_frame"][0])
            await _resolve_locator(frame, selectors["title"], timeout_ms=5000)
            await _dismiss_popups(frame, selectors)

            items: list[SelectorCheckItem] = []
            for key, chain in selectors.items():
                root = page if key == "editor_frame" else frame
                matched_sel = None
                cnt = 0
                for sel in chain:
                    try:
                        c = await root.locator(sel).count()
                        if c > 0:
                            matched_sel = sel
                            cnt = c
                            break
                    except Exception:
                        continue
                req = key in REQUIRED_SELECTOR_KEYS
                items.append(SelectorCheckItem(key=key, matched_selector=matched_sel, count=cnt, ok=cnt > 0, required=req))

            missing_required = [x.key for x in items if x.required and not x.ok]
            all_req_ok = len(missing_required) == 0 and frame_loc is not None
            msg = (
                f"필수 에디터 요소 모두 정상 ({version})"
                if all_req_ok
                else f"누락된 필수 셀렉터: {', '.join(missing_required)}"
            )
            return NaverSelectorCheckResponse(ok=all_req_ok, selector_version=version, items=items, message=msg)
        except Exception as e:  # noqa: BLE001
            _, _, msg = _map_error(e)
            return NaverSelectorCheckResponse(ok=False, selector_version=version, message=msg)
        finally:
            if ctx:
                await ctx.close()
            if pw:
                await pw.stop()


async def _write_segments(page: Any, frame: Any, selectors: dict[str, list[str]], segments: list[tuple[str, bool]]) -> None:
    """한 줄의 인라인 굵게 세그먼트를 한글 IME 깨짐 없이 입력한다."""
    if not segments:
        return
    bold_shortcut = "Meta+b" if platform.system() == "Darwin" else "Control+b"
    for text, is_bold in segments:
        if not text:
            continue
        if is_bold:
            bold_btn, _ = await _resolve_locator(frame, selectors.get("toolbar_bold", []), timeout_ms=400)
            if bold_btn is not None:
                await bold_btn.click()
            else:
                await page.keyboard.press(bold_shortcut)
            await page.keyboard.insert_text(text)
            if bold_btn is not None:
                await bold_btn.click()
            else:
                await page.keyboard.press(bold_shortcut)
        else:
            await page.keyboard.insert_text(text)


async def _insert_block(
    page: Any,
    frame: Any,
    selectors: dict[str, list[str]],
    block: naver_formatter.EditorBlock,
    prepared_images: dict[str, Path],
) -> None:
    if block.kind == "divider":
        btn, _ = await _resolve_locator(frame, selectors.get("toolbar_divider", []), timeout_ms=1000)
        if btn is not None:
            await btn.click()
        else:
            await page.keyboard.insert_text("---")
            await page.keyboard.press("Enter")
        await _human_delay(0.3, 0.6)
        return

    if block.kind in ("heading", "quote"):
        btn, _ = await _resolve_locator(frame, selectors.get("toolbar_quote", []), timeout_ms=1000)
        if btn is not None:
            await btn.click()
            await _human_delay(0.15, 0.35)
            await _write_segments(page, frame, selectors, block.segments or [(block.text, block.kind == "heading")])
            await page.keyboard.press("Enter")
            # 인용구 블록 탈출
            await page.keyboard.press("Enter")
        else:
            await _write_segments(page, frame, selectors, [(block.text, True)])
            await page.keyboard.press("Enter")
        await _human_delay(0.25, 0.55)
        return

    if block.kind == "link_card":
        await page.keyboard.insert_text(block.url or block.text)
        await page.keyboard.press("Enter")
        await asyncio.sleep(1.2)
        return

    if block.kind == "image" and block.image is not None:
        file_path = prepared_images.get(block.image.id)
        if file_path is None or not file_path.is_file():
            raise FileNotFoundError(f"준비된 이미지가 없습니다: {block.image.local_path}")
        img_btn, _ = await _resolve_locator(frame, selectors.get("toolbar_image", []), timeout_ms=2500)
        if img_btn is None:
            raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "에디터 사진 첨부 버튼을 찾지 못했습니다.")
        async with page.expect_file_chooser(timeout=10000) as fc_info:
            await img_btn.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(str(file_path))
        await asyncio.sleep(1.4)

        if block.image.caption.strip():
            cap_loc, _ = await _resolve_locator(frame, selectors.get("image_caption", []), timeout_ms=1500)
            if cap_loc is not None:
                await cap_loc.click()
                await page.keyboard.insert_text(block.image.caption.strip())
                await page.keyboard.press("Enter")

        if block.image.is_thumbnail:
            rep_loc, _ = await _resolve_locator(frame, selectors.get("image_representative", []), timeout_ms=1000)
            if rep_loc is not None:
                try:
                    await rep_loc.click()
                except Exception:
                    pass
        await _human_delay(0.4, 0.8)
        return

    # 일반 문단 및 체크리스트
    await _write_segments(page, frame, selectors, block.segments or [(block.text, False)])
    await page.keyboard.press("Enter")
    await _human_delay(0.2, 0.45)


async def _require(frame: Any, selectors: dict[str, list[str]], key: str, label: str) -> Any:
    """발행 옵션 컨트롤을 찾는다. 못 찾으면 기본값으로 발행되지 않도록 중단한다."""
    loc, _ = await _resolve_locator(frame, selectors.get(key, []), timeout_ms=1500)
    if loc is None:
        raise NaverPublishError(
            "SELECTOR_BROKEN", "copy_html", f"{label} 설정을 적용하지 못해 발행을 중단했어요.",
        )
    return loc


async def _apply_publish_options(
    page: Any,
    frame: Any,
    selectors: dict[str, list[str]],
    content: BlogContent,
) -> None:
    opts = content.naver_options

    category = opts.category_name.strip()
    if category:
        await (await _require(frame, selectors, "category_toggle", "카테고리")).click()
        await _human_delay(0.2, 0.4)
        cat_opts = frame.locator(selectors["category_option"][0])
        for i in range(await cat_opts.count()):
            if category in (await cat_opts.nth(i).inner_text()).strip():
                await cat_opts.nth(i).click()
                break
        else:
            raise NaverPublishError(
                "SELECTOR_BROKEN", "copy_html", f"카테고리 '{category}' 를 찾지 못해 발행을 중단했어요.",
            )

    if opts.mode == "private":
        await (await _require(frame, selectors, "visibility_private", "비공개")).click()
    elif opts.mode in ("public", "scheduled"):
        await (await _require(frame, selectors, "visibility_public", "전체공개")).click()

    if opts.mode == "scheduled":
        dt = _parse_schedule_datetime(opts.scheduled_at)
        if dt is None:
            raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "예약 시간이 없어 발행을 중단했어요.")
        await (await _require(frame, selectors, "schedule_radio", "예약")).click()
        await _human_delay(0.2, 0.4)
        date_loc = await _require(frame, selectors, "schedule_date", "예약 날짜")
        await date_loc.fill(dt.strftime("%Y-%m-%d"))
        hour_loc = await _require(frame, selectors, "schedule_hour", "예약 시각(시)")
        await hour_loc.select_option(f"{dt.hour:02d}")
        min_loc = await _require(frame, selectors, "schedule_minute", "예약 시각(분)")
        await min_loc.select_option(f"{(dt.minute // 10) * 10:02d}")

    tag_loc, _ = await _resolve_locator(frame, selectors.get("tag_input", []), timeout_ms=1500)
    if tag_loc is not None:
        for t in content.tags[:10]:
            clean_tag = t.strip().lstrip("#")
            if not clean_tag:
                continue
            await tag_loc.fill(clean_tag)
            await page.keyboard.press("Enter")
            await _human_delay(0.1, 0.25)


async def publish(content: BlogContent, dry_run: bool = True, job_id: str = "") -> PublishResult:
    """네이버 블로그 원고를 검증하고(dry_run), 실제 실행 시 SmartEditor ONE 으로 발행/임시저장한다."""
    opts = content.naver_options
    profile = naver_store.get_store_profile()
    blocks = naver_formatter.markdown_to_blocks(
        content.body_markdown,
        images=content.images,
        store_profile=profile,
        append_signature=opts.append_store_signature and naver_store.has_saved_profile(),
        title=content.title,
    )

    errs = validate(content, dry_run=dry_run)
    if errs:
        # 파일 없음 등은 6대 장애 코드와 맞물리도록 힌트 부여
        joined = "; ".join(errs)
        err_code, action_hint = ("IMAGE_NOT_FOUND", "reupload_image") if any("이미지" in e for e in errs) else (
            ("NAVER_NOT_LOGGED_IN", "relogin") if any("NAVER_BLOG_ID" in e for e in errs) else (None, None)
        )
        return PublishResult(
            channel="naver_blog",
            status="failed",
            message=joined,
            error_code=err_code,
            action_hint=action_hint,
        )

    mode_label = _MODE_LABELS.get(opts.mode, opts.mode)
    stripped_len = len(naver_formatter.strip_image_markers(content.body_markdown))
    if dry_run:
        return PublishResult(
            channel="naver_blog",
            status="dry_run",
            message=(
                f"[{mode_label} 예정] 본문 {stripped_len}자 · 블록 {len(blocks)}개 · "
                f"사진 {len(content.images)}장 · 태그 {len(content.tags)}개 검증 통과"
            ),
        )

    blog_id = naver_store.resolve_blog_id()
    selectors, _ = await get_effective_selectors()
    temp_dir = settings.output_dir / f"_naver_tmp_{uuid.uuid4().hex[:8]}"
    pw = ctx = None

    if _browser_lock.locked():
        code, hint, msg = _map_error(NaverPublishError("PROFILE_LOCKED", "retry_later", "브라우저 작업 중"))
        return PublishResult(channel="naver_blog", status="failed", message=msg, error_code=code, action_hint=hint)

    async with _browser_lock:
        try:
            prepared_images: dict[str, Path] = {}
            slug = content.tags[0] if content.tags else "naver-blog"
            for idx, img in enumerate(content.images, 1):
                prepared_images[img.id] = naver_image.prepare_for_naver(
                    img, keyword_slug=slug, index=idx, out_dir=temp_dir
                )

            pw, ctx = await _launch(settings.naver_headless)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            await page.goto(f"https://blog.naver.com/{blog_id}?Redirect=Write", wait_until="domcontentloaded", timeout=25000)

            if "nidlogin" in (page.url or ""):
                naver_store.save_naver_account("default", session_state="expired")
                raise NaverPublishError(
                    "NAVER_NOT_LOGGED_IN",
                    "relogin",
                    "로그인 세션이 만료되었습니다. [네이버 다시 로그인] 후 다시 시도해 주세요.",
                )

            frame_loc, matched_frame_sel = await _resolve_locator(page, selectors["editor_frame"], timeout_ms=10000)
            if frame_loc is None:
                raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "네이버 블로그 에디터 프레임을 열지 못했습니다.")
            frame = page.frame_locator(matched_frame_sel or selectors["editor_frame"][0])

            if await _has_captcha(page, frame, selectors):
                raise NaverPublishError(
                    "CAPTCHA_DETECTED",
                    "open_browser",
                    "네이버 보안 확인(캡차)이 감지되었습니다. 브라우저에서 인증을 완료한 뒤 다시 시도해 주세요.",
                )

            await _dismiss_popups(frame, selectors)

            title_loc, _ = await _resolve_locator(frame, selectors["title"], timeout_ms=5000)
            if title_loc is None:
                raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "제목 입력 영역을 찾지 못했습니다.")
            await title_loc.click()
            await _human_delay(0.2, 0.4)
            await page.keyboard.insert_text(content.title.strip())

            body_loc, _ = await _resolve_locator(frame, selectors["body"], timeout_ms=5000)
            if body_loc is None:
                raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "본문 입력 영역을 찾지 못했습니다.")
            await body_loc.click()
            await _human_delay(0.2, 0.4)

            for block in blocks:
                await _insert_block(page, frame, selectors, block, prepared_images)

            result_url = f"https://blog.naver.com/{blog_id}"
            if opts.mode == "draft":
                save_loc, _ = await _resolve_locator(frame, selectors["save_draft"], timeout_ms=3000)
                if save_loc is None:
                    raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "임시저장 버튼을 찾지 못했습니다.")
                await save_loc.click()
                await asyncio.sleep(1.5)
                msg = (
                    f"임시저장 버튼을 눌렀어요 (사진 {len(prepared_images)}장). "
                    "네이버에서 저장됐는지 확인해 주세요. 태그·카테고리는 발행할 때 직접 골라 주세요."
                )
            else:
                pub_open, _ = await _resolve_locator(frame, selectors["publish_open"], timeout_ms=3000)
                if pub_open is None:
                    raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "발행 설정 열기 버튼을 찾지 못했습니다.")
                await pub_open.click()
                await _human_delay(0.4, 0.7)

                await _apply_publish_options(page, frame, selectors, content)

                pub_confirm, _ = await _resolve_locator(frame, selectors["publish_confirm"], timeout_ms=3000)
                if pub_confirm is None:
                    raise NaverPublishError("SELECTOR_BROKEN", "copy_html", "최종 발행 확인 버튼을 찾지 못했습니다.")
                await pub_confirm.click()

                try:
                    await page.wait_for_url(re.compile(rf"blog\.naver\.com/{re.escape(blog_id)}/\d+"), timeout=15000)
                    result_url = page.url
                except Exception:
                    await page.wait_for_load_state("networkidle", timeout=10000)
                    if "Redirect=Write" in (page.url or ""):
                        raise NaverPublishError(
                            "SELECTOR_BROKEN", "open_browser",
                            "발행됐는지 확인하지 못했어요. 다시 시도하기 전에 블로그에 글이 올라갔는지 꼭 확인해 주세요.",
                        ) from None
                    result_url = page.url
                msg = f"{mode_label} 완료!"

            naver_store.record_publish("default", job_id, content.title, opts.mode, "ok", result_url, msg)
            return PublishResult(channel="naver_blog", status="ok", url=result_url, message=msg)
        except Exception as e:  # noqa: BLE001
            code, hint, user_msg = _map_error(e)
            naver_store.record_publish("default", job_id, content.title, opts.mode, "failed", None, user_msg)
            return PublishResult(
                channel="naver_blog",
                status="failed",
                message=user_msg,
                error_code=code,
                action_hint=hint,
            )
        finally:
            if ctx:
                await ctx.close()
            if pw:
                await pw.stop()
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "login":
        res = asyncio.run(login_interactive())
        print(res.message)
    elif cmd == "check":
        res_chk = asyncio.run(check_selectors())
        print(res_chk.message)
        for item in res_chk.items:
            mark = "OK" if item.ok else "MISSING"
            print(f"  {item.key:22s} {mark} ({item.count}) {item.matched_selector or ''}")
