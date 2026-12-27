"""네이버 블로그 SEO/체류시간 최적화 원고 생성기."""
from __future__ import annotations

from ..core import business_context, llm
from ..core.schemas import BlogContent, NaverPublishOptions, StoreProfile
from ..publishers import naver_store
from .matrix_prompt import KOREAN_RULES, Brief


def _load_profile_safe() -> StoreProfile | None:
    try:
        return naver_store.get_store_profile()
    except Exception:
        return None


def _mock(brief: Brief) -> BlogContent:
    req = brief.req
    assert req is not None
    biz = business_context.get_business_context()
    biz_matches = business_context.matches_business(biz, req.business_type, req.brand_name)
    brand = req.brand_name.strip() or (biz.brand_name if biz_matches and biz.brand_name else f"우리 {req.business_type}")
    title = f"{req.topic} | {brand} 핵심 정리"
    intro_extra = f"{brand}는 {biz.one_liner}입니다." if biz_matches and biz.one_liner else (
        f"{brand} 현장에서 손님들이 자주 묻는 {req.topic} 기준을 보기 쉽게 모았어요."
    )
    body = [
        f"# {title}",
        "",
        f"{brief.hook}",
        intro_extra,
        "",
        "## 먼저 결론부터",
        *[f"- [ ] {p}" for p in brief.key_points],
        "",
        "[IMAGE:1 | 매장 또는 대표 상품 전체 모습이 잘 보이는 첫 사진]",
    ]
    slot_hints = [
        "핵심 과정을 가까이서 찍은 사진",
        "비교 포인트나 디테일이 보이는 사진",
    ]
    for i, p in enumerate(brief.key_points, 1):
        body += [
            "",
            f"## {i}. {p}",
            f"{p} 부분은 처음부터 기준을 잡아두면 시행착오가 확 줄어들어요.",
            "실제 매장에서 안내할 때도 이 순서를 먼저 확인하면 고객 만족도가 훨씬 높아집니다.",
        ]
        if i <= 2:
            body.append(f"[IMAGE:{i + 1} | {slot_hints[i - 1]}]")

    body += [
        "",
        "---",
        "## 방문 전 확인 체크리스트",
        "- [ ] 원하는 시간대와 매장 위치를 먼저 확인해 두기",
        "- [ ] 궁금한 점은 방문 전 편하게 문의해 보기",
        "",
        "## 마무리",
        f"{brief.cta} 오늘 정리한 내용이 도움이 됐다면 저장해 두고 필요할 때 꺼내 보세요.",
    ]
    return BlogContent(
        title=title,
        body_markdown="\n".join(body),
        tags=brief.hashtags,
        meta_description=f"{req.topic} 핵심을 {req.business_type} 사장님이 정리했어요.",
        images=[],
        naver_options=NaverPublishOptions(mode="draft"),
    )


async def generate(brief: Brief) -> BlogContent:
    if brief.mock:
        return _mock(brief)
    req = brief.req
    assert req is not None

    profile = _load_profile_safe()
    profile_hint = ""
    if profile and any((profile.region, profile.tone, profile.core_keywords)):
        kw_str = ", ".join(profile.core_keywords) if profile.core_keywords else "없음"
        profile_hint = (
            f"\n매장 지역: {profile.region or '미정'} / 말투: {profile.tone or '친근한 사장님체'} / "
            f"핵심 지역 키워드: {kw_str}"
        )

    system = (
        "당신은 네이버 블로그 SEO 전문 작가입니다. 구조: 제목(핵심 키워드를 앞쪽에 15~35자) → 결론 요약 → "
        "소제목(##) 3~4개 → 체크리스트(- [ ] 항목) → 마무리/CTA. 1,200~1,800자, 짧은 문단(2~3문장). "
        "사진이 들어갈 위치는 반드시 단독 줄에 `[IMAGE:1 | 추천 사진 설명]` 형식으로 3곳 이상 표시하세요 "
        "(예: `[IMAGE:1 | 매장 외관과 간판이 함께 나온 사진]`). 키워드 도배 금지.\n" + KOREAN_RULES
    )
    biz_block = business_context.build_prompt_context(req.business_type, req.brand_name)
    user = (
        f"업종: {req.business_type}\n브랜드: {req.brand_name or '미정'}\n주제: {req.topic}\n"
        f"훅: {brief.hook}\n핵심: {brief.key_points}\n"
        f"CTA: {brief.cta}\n추가정보: {req.extra_context or '없음'}{profile_hint}\n"
        + (f"\n{biz_block}\n" if biz_block else "")
        + 'JSON 스키마: {"title": str, "body_markdown": str, "tags": [str x8], "meta_description": str}'
    )
    data = await llm.complete_json(system, user, max_tokens=4000)
    if not data or not data.get("body_markdown"):
        return _mock(brief)
    return BlogContent(
        title=str(data.get("title") or req.topic),
        body_markdown=str(data["body_markdown"]),
        tags=[str(t).lstrip("#") for t in data.get("tags", [])][:10],
        meta_description=str(data.get("meta_description", "")),
        images=[],
        naver_options=NaverPublishOptions(mode="draft"),
    )
