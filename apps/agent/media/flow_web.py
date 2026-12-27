"""Google Flow 웹 UI 자동화 (Playwright).

⚠ 셀렉터는 실제 Flow 화면에서 **아직 확인하지 않은 추정값**이다. 수동 스모크로 확인·수정해야 한다.
⚠ Flow 약관 확인 전에는 `VIDEO_PROVIDER=fake`(기본)를 유지한다.

로그인은 사용자가 전용 프로필에서 직접 한다. 코드는 비밀번호·쿠키를 읽거나 저장하지 않고,
자동화 탐지를 피하는 설정도 넣지 않는다.

수동 실행(저장소 루트):
  python -m apps.agent.media.flow_web login                 # 창을 열고 직접 로그인
  python -m apps.agent.media.flow_web check                 # 셀렉터 점검 (생성 버튼은 누르지 않음)
  python -m apps.agent.media.flow_web smoke "프롬프트"      # 클립 1개 생성 (크레딧 소모)
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from ..core.config import settings
from .video_provider import ClipRequest, VideoProviderError

FLOW_URL = "https://labs.google/fx/tools/flow"

# 셀렉터는 여기 한 곳에만 둔다 (CLAUDE.md §5-5). 모두 미검증 추정값.
FLOW_SELECTORS: dict[str, str] = {
    "new_project": "button:has-text('New project'), button:has-text('새 프로젝트')",
    "prompt_input": "textarea, [role='textbox'][contenteditable='true']",
    "generate": "button[aria-label*='Create' i], button:has-text('만들기')",
    "result_video": "video[src]",
    "download": "button[aria-label*='Download' i], button:has-text('다운로드')",
}

_LOGIN_HINT = (
    "Flow 화면을 찾지 못했어요. `python -m apps.agent.media.flow_web login` 으로 직접 로그인했는지 "
    "확인하고, 로그인돼 있다면 `check` 로 셀렉터를 점검해 주세요."
)


class FlowWebProvider:
    def __init__(self, debug_dir: Path | None = None) -> None:
        self.debug_dir = debug_dir
        self._pw: Any = None
        self._ctx: Any = None
        self._page: Any = None

    async def _open(self) -> Any:
        if self._page is not None:
            return self._page
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        settings.flow_profile.mkdir(parents=True, exist_ok=True)
        # 창이 보여야 로그인·화면 변경을 확인할 수 있으므로 headless 를 쓰지 않는다
        kwargs: dict[str, Any] = {"headless": False, "accept_downloads": True, "locale": "ko-KR"}
        try:
            self._ctx = await self._pw.chromium.launch_persistent_context(
                str(settings.flow_profile), channel="chrome", **kwargs
            )
        except Exception:  # noqa: BLE001  (시스템 Chrome 이 없으면 Playwright Chromium)
            self._ctx = await self._pw.chromium.launch_persistent_context(str(settings.flow_profile), **kwargs)
        self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()
        await self._page.goto(FLOW_URL, wait_until="domcontentloaded")
        return self._page

    async def _screenshot(self, name: str) -> None:
        if self.debug_dir is None or self._page is None:
            return
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            await self._page.screenshot(path=str(self.debug_dir / f"{name}.png"))
        except Exception:  # noqa: BLE001  (진단용이라 실패해도 무시)
            pass

    async def _enter_editor(self) -> Any:
        page = await self._open()
        prompt = page.locator(FLOW_SELECTORS["prompt_input"]).first
        try:
            new_project = page.locator(FLOW_SELECTORS["new_project"]).first
            await new_project.or_(prompt).first.wait_for(timeout=20_000)
            if await new_project.is_visible():
                await new_project.click()
            await prompt.wait_for(timeout=20_000)
        except Exception as e:  # noqa: BLE001
            await self._screenshot("enter_editor")
            raise VideoProviderError(_LOGIN_HINT) from e
        return page

    async def check(self) -> tuple[bool, str]:
        try:
            await self._enter_editor()
        except VideoProviderError as e:
            return False, str(e)
        except Exception as e:  # noqa: BLE001
            return False, f"크롬을 열지 못했어요 ({type(e).__name__}). Flow 창이 이미 열려 있으면 닫아 주세요."
        return True, ""

    async def generate_clip(self, req: ClipRequest, out: Path) -> Path:
        page = await self._enter_editor()
        step, spent = "프롬프트 입력", False
        try:
            videos = page.locator(FLOW_SELECTORS["result_video"])
            seen = [await videos.nth(i).get_attribute("src") for i in range(await videos.count())]
            await page.locator(FLOW_SELECTORS["prompt_input"]).first.fill(req.prompt)
            step = "생성 시작"
            await page.locator(FLOW_SELECTORS["generate"]).first.click()
            spent = True
            step = "생성 완료 대기 (크레딧이 남아 있는지도 확인해 주세요)"
            # 순서에 기대지 않고, 전에 없던 src 를 새 결과로 본다
            handle = await page.wait_for_function(
                """([sel, seen]) => [...document.querySelectorAll(sel)]
                    .map((v) => v.getAttribute('src')).find((s) => s && !seen.includes(s))""",
                arg=[FLOW_SELECTORS["result_video"], seen],
                timeout=settings.flow_clip_timeout_sec * 1000,
            )
            src = await handle.json_value()
            step = "다운로드"
            out.parent.mkdir(parents=True, exist_ok=True)
            for attempt in (1, 2):  # 다운로드만 다시 시도 (재생성하면 크레딧이 또 나간다)
                try:
                    await page.locator(f'video[src="{src}"]').first.hover()
                    async with page.expect_download(timeout=60_000) as info:
                        await page.locator(FLOW_SELECTORS["download"]).first.click()
                    await (await info.value).save_as(str(out))
                    break
                except Exception:
                    if attempt == 2:
                        raise
        except Exception as e:  # noqa: BLE001
            await self._screenshot(out.stem)
            raise VideoProviderError(f"Flow {step} 단계에서 멈췄어요 ({type(e).__name__}).", spent=spent) from e
        return out

    async def close(self) -> None:
        try:
            if self._ctx is not None:
                await self._ctx.close()
        finally:
            if self._pw is not None:
                await self._pw.stop()
            self._pw = self._ctx = self._page = None


async def _main(argv: list[str]) -> int:
    command = argv[0] if argv else ""
    if command not in ("login", "check", "smoke") or (command == "smoke" and len(argv) < 2):
        print(__doc__)
        return 2
    provider = FlowWebProvider(debug_dir=settings.output_dir / "flow_debug")
    try:
        if command == "login":
            await provider._open()
            await asyncio.to_thread(input, "열린 창에서 직접 로그인한 뒤 Enter 를 누르세요: ")
        elif command == "check":
            ok, reason = await provider.check()
            if not ok:
                print(reason)
                return 1
            # 생성 버튼은 누르지 않고 개수만 센다 (결과·다운로드는 생성 전엔 없을 수 있음)
            for key, selector in FLOW_SELECTORS.items():
                count = await provider._page.locator(selector).count()
                print(f"{'OK     ' if count else 'MISSING'} {key}")
        else:
            out = await provider.generate_clip(ClipRequest(argv[1]), settings.output_dir / "flow_debug" / "smoke.mp4")
            print(f"저장했어요: {out}")
    except VideoProviderError as e:
        print(e)
        return 1
    finally:
        await provider.close()
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")  # 윈도우 콘솔(cp949)에 없는 글자 때문에 죽지 않게
    sys.exit(asyncio.run(_main(sys.argv[1:])))
