"""
Unified Media Asset Resolver (`AssetRef`) with strict path-traversal protection.
Allows cross-module handoff without downloading or re-uploading files.
"""
import json
from pathlib import Path
from typing import Any, Dict, Literal, Optional, Union

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.core.config import (
    CAPTURES_DIR,
    DOWNLOADS_DIR,
    OUTPUT_DIR,
    SCENES_DIR,
    UPLOADS_DIR,
    WATERMARK_DIR,
)

SOURCE_DIRS: Dict[str, Path] = {
    "downloads": DOWNLOADS_DIR,
    "uploads": UPLOADS_DIR,
    "scenes": SCENES_DIR,
    "captures": CAPTURES_DIR,
    "watermark_clean": WATERMARK_DIR,
    # AutoCrop outputs are stored in downloads/ (or autocrop/ if present)
    "autocrop": DOWNLOADS_DIR,
}

MEDIA_EXTENSIONS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".m4a", ".wav", ".png", ".jpg", ".jpeg", ".webp")


class AssetRef(BaseModel):
    source: Literal["downloads", "uploads", "scenes", "captures", "watermark_clean", "autocrop"]
    session_id: str = Field(..., min_length=1, max_length=128)
    filename: Optional[str] = Field(default=None, max_length=255)


def parse_asset_ref(raw: Optional[Union[str, Dict[str, Any], AssetRef]]) -> Optional[AssetRef]:
    """Parse JSON string, dict, or AssetRef into a validated AssetRef (or None if empty)."""
    if raw is None:
        return None
    if isinstance(raw, AssetRef):
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return None
        try:
            data = json.loads(stripped)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"asset_ref JSON không hợp lệ: {exc}")
    elif isinstance(raw, dict):
        data = raw
    else:
        raise HTTPException(status_code=400, detail="asset_ref không hợp lệ.")

    try:
        return AssetRef(**data)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"asset_ref thiếu hoặc sai trường: {exc}")


def _validate_segment(value: str, label: str) -> str:
    if not value or "/" in value or "\\" in value or ".." in value or value in (".", ".."):
        raise HTTPException(status_code=400, detail=f"Đường dẫn {label} không hợp lệ.")
    return value


def resolve_asset_path(asset_ref: Union[AssetRef, Dict[str, Any], str]) -> Path:
    """
    Resolve an AssetRef to a verified local Path under its allowed output directory.
    Enforces strict path-traversal protection (`is_relative_to`) and raises HTTP 400/403/404 cleanly.
    """
    ref = parse_asset_ref(asset_ref)
    if ref is None:
        raise HTTPException(status_code=400, detail="asset_ref rỗng.")

    base_dir = SOURCE_DIRS.get(ref.source)
    if base_dir is None:
        raise HTTPException(status_code=400, detail=f"Nguồn asset không hợp lệ: {ref.source}")

    allowed_root = base_dir.resolve()
    _validate_segment(ref.session_id, "session_id")

    # Note: uploads may store direct files (session_id = filename) OR session folders
    candidate_dir = (allowed_root / ref.session_id).resolve()
    if not candidate_dir.is_relative_to(allowed_root):
        raise HTTPException(status_code=403, detail="Truy cập đường dẫn bị từ chối (path traversal).")

    if ref.filename:
        _validate_segment(ref.filename, "filename")
        target = (candidate_dir / ref.filename).resolve() if candidate_dir.is_dir() else (allowed_root / ref.filename).resolve()
        if not target.is_relative_to(allowed_root):
            raise HTTPException(status_code=403, detail="Truy cập đường dẫn bị từ chối (path traversal).")
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail=f"Không tìm thấy tệp asset: {ref.source}/{ref.session_id}/{ref.filename}")
        return target

    # Auto-resolve primary media file inside session_id folder
    if candidate_dir.is_file():
        return candidate_dir

    if not candidate_dir.exists() or not candidate_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy phiên asset: {ref.source}/{ref.session_id}")

    # Check meta.json first if present (e.g., downloads/autocrop)
    meta_path = candidate_dir / "meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            pref_name = meta.get("filename")
            if pref_name and "/" not in pref_name and "\\" not in pref_name and ".." not in pref_name:
                pref_file = (candidate_dir / pref_name).resolve()
                if pref_file.is_relative_to(allowed_root) and pref_file.is_file():
                    return pref_file
        except Exception:
            pass

    for f in sorted(candidate_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in MEDIA_EXTENSIONS:
            resolved = f.resolve()
            if resolved.is_relative_to(allowed_root):
                return resolved

    raise HTTPException(status_code=404, detail=f"Không tìm thấy tệp media trong phiên: {ref.source}/{ref.session_id}")


def build_asset_url(source: str, session_id: str, filename: str) -> str:
    """Return the static HTTP URL for a resolved asset."""
    prefix_map = {
        "downloads": "/downloads",
        "autocrop": "/downloads",
        "scenes": "/scenes",
        "captures": "/captures",
        "watermark_clean": "/watermark-clean",
    }
    prefix = prefix_map.get(source)
    if not prefix:
        return ""
    return f"{prefix}/{session_id}/{filename}"
