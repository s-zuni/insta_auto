"""네이버 블로그 이미지 업로드 검증 및 중복 이미지(유사문서) 방지 전처리기."""
from __future__ import annotations

import io
import random
import re
import uuid
from pathlib import Path

from PIL import Image, ImageEnhance, ImageOps

from ..core.config import settings
from ..core.schemas import BlogImageItem

IMAGE_ID_RE = re.compile(r"^[a-f0-9]{6,32}$")
ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_BYTES = 15 * 1024 * 1024
MAX_WIDTH_PX = 1200


def _sanitize_slug(slug: str) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
    return cleaned[:40] or "naver-blog"


def save_uploaded_image(filename: str, data: bytes, job_id: str = "manual") -> BlogImageItem:
    """웹 UI 에서 업로드한 로컬 사진 바이트를 검증 후 안전하게 저장한다."""
    if not data:
        raise ValueError("빈 이미지 파일입니다.")
    if len(data) > MAX_BYTES:
        raise ValueError("이미지 용량은 15MB 이하만 업로드할 수 있습니다.")

    safe_name = Path(filename or "photo.jpg").name
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise ValueError(f"지원하지 않는 이미지 형식입니다: {ext or '없음'}")

    # 실제 디코딩 가능한 이미지인지 검증
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
    except Exception as e:
        raise ValueError(f"올바른 이미지 파일이 아닙니다: {e}") from e

    # job_id 는 경로에 직접 사용하지 않고 안전한 hex id 로만 파일명 생성
    _ = job_id
    img_id = uuid.uuid4().hex[:16]
    dest = settings.blog_images_dir / f"{img_id}{ext}"
    dest.write_bytes(data)

    return BlogImageItem(
        id=img_id,
        local_path=str(dest),
        preview_url=f"/api/blog/images/{img_id}",
        filename=safe_name,
    )


def find_image_path_by_id(image_id: str) -> Path | None:
    """image_id 형식을 엄격히 검증해 저장된 원본 이미지 경로를 찾는다."""
    if not IMAGE_ID_RE.match(image_id):
        return None
    img_dir = settings.blog_images_dir
    for ext in ALLOWED_EXTS:
        candidate = img_dir / f"{image_id}{ext}"
        if candidate.is_file():
            return candidate
    return None


def _to_rgb(img: Image.Image) -> Image.Image:
    """투명 배경(RGBA/LA/P)을 흰 배경 RGB 로 평탄화한다."""
    if img.mode == "RGB":
        return img.copy()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return img.convert("RGB")


def prepare_for_naver(
    image: BlogImageItem,
    *,
    keyword_slug: str = "blog-photo",
    index: int = 1,
    out_dir: Path | None = None,
) -> Path:
    """네이버 업로드 직전 임시 복사본 생성: EXIF/GPS 제거, 1200px 리사이즈, 중복 회피 미세 보정."""
    src = Path(image.local_path)
    if not src.is_file():
        raise FileNotFoundError(f"이미지 파일을 찾을 수 없습니다: {src}")

    target_dir = out_dir or (settings.output_dir / "prepared_images")
    target_dir.mkdir(parents=True, exist_ok=True)
    slug = _sanitize_slug(keyword_slug)
    dest = target_dir / f"{slug}_{index:02d}_{uuid.uuid4().hex[:6]}.jpg"

    with Image.open(src) as opened:
        transposed = ImageOps.exif_transpose(opened)
        rgb = _to_rgb(transposed)

    # EXIF/메타데이터 완전 제거를 위해 순수 픽셀 복사본 생성
    clean = Image.new("RGB", rgb.size)
    clean.paste(rgb)

    if clean.width > MAX_WIDTH_PX:
        ratio = MAX_WIDTH_PX / clean.width
        new_h = max(1, round(clean.height * ratio))
        clean = clean.resize((MAX_WIDTH_PX, new_h), Image.Resampling.LANCZOS)

    if image.anti_duplicate:
        rng = random.Random()
        if clean.width >= 200 and clean.height >= 200:
            left = int(clean.width * rng.uniform(0.008, 0.018))
            top = int(clean.height * rng.uniform(0.008, 0.018))
            right = clean.width - int(clean.width * rng.uniform(0.008, 0.018))
            bottom = clean.height - int(clean.height * rng.uniform(0.008, 0.018))
            if right - left >= 100 and bottom - top >= 100:
                clean = clean.crop((left, top, right, bottom))

        b_factor = rng.choice([rng.uniform(0.982, 0.992), rng.uniform(1.008, 1.018)])
        c_factor = rng.choice([rng.uniform(0.982, 0.992), rng.uniform(1.008, 1.018)])
        clean = ImageEnhance.Brightness(clean).enhance(b_factor)
        clean = ImageEnhance.Contrast(clean).enhance(c_factor)

    clean.save(dest, format="JPEG", quality=90, optimize=True)
    return dest
