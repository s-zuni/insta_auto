"""네이버 블로그 로컬 상태 저장소 (SQLite).

매장 프로필, 감지된 네이버 블로그 계정/카테고리/세션 상태, 발행 이력을
고객 PC의 로컬 SQLite 파일(`settings.naver_state_db_path`)에 보관한다.
다중 프로필 확장을 대비해 모든 테이블이 `profile_id` 키를 갖는다.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from ..core.config import settings
from ..core.schemas import NaverPublishHistoryItem, NaverPublishMode, PublishStatus, StoreProfile

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS store_profiles (
    profile_id TEXT PRIMARY KEY,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS naver_accounts (
    profile_id TEXT PRIMARY KEY,
    blog_id TEXT NOT NULL DEFAULT '',
    categories_json TEXT NOT NULL DEFAULT '[]',
    session_state TEXT NOT NULL DEFAULT 'not_connected',
    last_checked_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    url TEXT,
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    db_path = settings.naver_state_db_path
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_SCHEMA_SQL)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def has_saved_profile(profile_id: str = "default") -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM store_profiles WHERE profile_id = ?", (profile_id,)).fetchone()
    return row is not None


def get_store_profile(profile_id: str = "default") -> StoreProfile:
    """저장된 매장 프로필 조회 (없으면 BUSINESS.md 또는 기본 빈 프로필 반환)."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT data_json FROM store_profiles WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
    if not row:
        if settings.business_md_path.is_file():
            try:
                from ..core.business_context import extract_store_profile_from_md

                return extract_store_profile_from_md(
                    settings.business_md_path.read_text(encoding="utf-8"),
                    profile_id=profile_id,
                )
            except Exception:
                pass
        return StoreProfile(profile_id=profile_id)
    try:
        data = json.loads(row["data_json"])
        data["profile_id"] = profile_id
        return StoreProfile.model_validate(data)
    except Exception:
        return StoreProfile(profile_id=profile_id)


def save_store_profile(profile: StoreProfile) -> StoreProfile:
    """매장 프로필 저장 또는 갱신."""
    pid = profile.profile_id or "default"
    clean = profile.model_copy(update={"profile_id": pid})
    payload = clean.model_dump_json()
    now = _now_iso()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO store_profiles (profile_id, data_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (pid, payload, now),
        )
    return clean


def get_naver_account(profile_id: str = "default") -> dict[str, Any]:
    """연동된 네이버 블로그 계정 정보·카테고리·세션 상태 조회."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM naver_accounts WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
    if not row:
        return {
            "profile_id": profile_id,
            "blog_id": "",
            "categories": [],
            "session_state": "not_connected",
            "last_checked_at": None,
            "updated_at": None,
        }
    try:
        categories = json.loads(row["categories_json"] or "[]")
        if not isinstance(categories, list):
            categories = []
    except Exception:
        categories = []
    return {
        "profile_id": row["profile_id"],
        "blog_id": row["blog_id"] or "",
        "categories": [str(c) for c in categories if str(c).strip()],
        "session_state": row["session_state"] or "not_connected",
        "last_checked_at": row["last_checked_at"],
        "updated_at": row["updated_at"],
    }


def save_naver_account(
    profile_id: str = "default",
    *,
    blog_id: str | None = None,
    categories: list[str] | None = None,
    session_state: str | None = None,
    last_checked_at: str | None = None,
) -> dict[str, Any]:
    """네이버 블로그 계정 정보 부분 갱신 후 전체 상태 반환."""
    current = get_naver_account(profile_id)
    next_blog_id = current["blog_id"] if blog_id is None else blog_id.strip()
    next_cats = current["categories"] if categories is None else [str(c).strip() for c in categories if str(c).strip()]
    next_state = current["session_state"] if session_state is None else session_state
    next_checked = current["last_checked_at"] if last_checked_at is None else last_checked_at
    now = _now_iso()

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO naver_accounts (profile_id, blog_id, categories_json, session_state, last_checked_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
                blog_id = excluded.blog_id,
                categories_json = excluded.categories_json,
                session_state = excluded.session_state,
                last_checked_at = excluded.last_checked_at,
                updated_at = excluded.updated_at
            """,
            (profile_id, next_blog_id, json.dumps(next_cats, ensure_ascii=False), next_state, next_checked, now),
        )
    return get_naver_account(profile_id)


def resolve_blog_id(profile_id: str = "default") -> str:
    """저장된 blog_id 를 우선 사용하고, 없으면 환경변수 NAVER_BLOG_ID 로 폴백."""
    acct = get_naver_account(profile_id)
    return (acct.get("blog_id") or settings.naver_blog_id or "").strip()


def record_publish(
    profile_id: str,
    job_id: str,
    title: str,
    mode: str,
    status: str,
    url: str | None,
    message: str,
) -> int:
    """블로그 발행/임시저장 시도를 이력에 기록."""
    now = _now_iso()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO publish_history (profile_id, job_id, title, mode, status, url, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (profile_id, job_id, title, mode, status, url, message, now),
        )
        return int(cur.lastrowid or 0)


def get_publish_history(profile_id: str = "default", limit: int = 20) -> list[NaverPublishHistoryItem]:
    """최근 발행 이력을 최신순으로 반환."""
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, profile_id, job_id, title, mode, status, url, message, created_at
            FROM publish_history
            WHERE profile_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (profile_id, max(1, min(limit, 100))),
        ).fetchall()

    items: list[NaverPublishHistoryItem] = []
    valid_modes: set[str] = {"draft", "private", "public", "scheduled"}
    valid_statuses: set[str] = {"ok", "failed", "dry_run", "skipped"}
    for r in rows:
        mode_val: NaverPublishMode = r["mode"] if r["mode"] in valid_modes else "draft"  # type: ignore[assignment]
        status_val: PublishStatus = r["status"] if r["status"] in valid_statuses else "failed"  # type: ignore[assignment]
        items.append(
            NaverPublishHistoryItem(
                id=int(r["id"]),
                profile_id=str(r["profile_id"]),
                job_id=str(r["job_id"]),
                title=str(r["title"]),
                mode=mode_val,
                status=status_val,
                url=r["url"],
                message=str(r["message"]),
                created_at=str(r["created_at"]),
            )
        )
    return items


def count_today_publishes(profile_id: str = "default") -> int:
    """오늘 실제 발행 성공 건수(임시저장 draft 제외)를 계산."""
    today_prefix = datetime.now().strftime("%Y-%m-%d")
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM publish_history
            WHERE profile_id = ?
              AND status = 'ok'
              AND mode != 'draft'
              AND substr(created_at, 1, 10) = ?
            """,
            (profile_id, today_prefix),
        ).fetchone()
    return int(row["cnt"]) if row else 0
