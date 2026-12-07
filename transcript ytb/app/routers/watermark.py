import os
import re
import cv2
import json
import uuid
import shutil
import urllib.request
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Form, HTTPException, Query, UploadFile, File, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import WATERMARK_DIR
from app.core.assets import resolve_asset_path
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.watermark_service import (
    clean_watermark_from_bytes,
    clean_watermark_from_video,
    create_demo_sample_image,
    create_demo_sample_video,
    create_batch_zip,
    clean_watermark_cache,
    get_watermark_cache_stats
)

router = APIRouter(prefix="/api/watermark", tags=["Gemini Watermark Remover"])

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

@router.post("/clean")
async def api_clean_watermark(
    request: Request,
    files: Optional[List[UploadFile]] = File(None),
    image_urls: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    size_mode: str = Form("auto"),
    auto_detect: bool = Form(True),
    async_mode: bool = Form(False)
):
    """
    Remove Google Gemini / Imagen / Veo star watermarks from uploaded images OR videos.
    Uses reverse alpha blending to mathematically restore original pixels beneath the logo.
    """
    uploaded_items: List[tuple] = [] # (bytes, filename, is_video)

    # 0. Collect from unified asset_ref if provided
    if asset_ref and asset_ref.strip():
        resolved_path = resolve_asset_path(asset_ref)
        ext = resolved_path.suffix.lower()
        is_vid = ext in VIDEO_EXTENSIONS
        uploaded_items.append((resolved_path.read_bytes(), resolved_path.name, is_vid))

    # 1. Collect files from upload
    if files:
        for f in files:
            if f and f.filename:
                content = await f.read()
                if len(content) > 0:
                    ext = Path(f.filename).suffix.lower()
                    is_vid = ext in VIDEO_EXTENSIONS
                    uploaded_items.append((content, f.filename, is_vid))

    # 2. Collect files from online URLs if provided
    if image_urls and image_urls.strip():
        urls = [u.strip() for u in re.split(r'[\r\n,;\t]+', image_urls) if u.strip().startswith("http")]
        for u in urls:
            try:
                req = urllib.request.Request(
                    u,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    data = resp.read()
                    name = u.split("/")[-1].split("?")[0] or "web_media.png"
                    ext = Path(name).suffix.lower()
                    if not any(ext == e for e in (VIDEO_EXTENSIONS | IMAGE_EXTENSIONS)):
                        name += ".png"
                        ext = ".png"
                    is_vid = ext in VIDEO_EXTENSIONS
                    uploaded_items.append((data, name, is_vid))
            except Exception:
                pass

    if not uploaded_items:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng chọn hoặc kéo thả ít nhất 1 tệp video (MP4, WebM, MOV) hoặc ảnh (PNG, JPG, WebP)."
        )

    def _process_items_sync(job_id: Optional[str] = None):
        results: List[dict] = []
        errors: List[str] = []
        total = len(uploaded_items)

        for idx, (b_data, fn, is_vid) in enumerate(uploaded_items):
            if job_id:
                if is_job_cancelled(job_id):
                    raise JobCancelledError()
                pct = int(15 + (idx / max(1, total)) * 75)
                update_job_progress(job_id, pct, "cleaning", f"Đang xóa watermark ({idx + 1}/{total}): {fn}")

            try:
                if is_vid:
                    temp_video_path = WATERMARK_DIR / f"temp_{uuid.uuid4().hex[:8]}_{fn}"
                    with open(temp_video_path, "wb") as vf:
                        vf.write(b_data)
                    try:
                        res = clean_watermark_from_video(
                            video_source_path=temp_video_path,
                            original_filename=fn,
                            size_mode=size_mode
                        )
                    finally:
                        if temp_video_path.exists():
                            try:
                                temp_video_path.unlink()
                            except Exception:
                                pass
                    results.append(res)
                else:
                    res = clean_watermark_from_bytes(
                        image_bytes=b_data,
                        original_filename=fn,
                        size_mode=size_mode,
                        auto_detect=auto_detect
                    )
                    results.append(res)
            except Exception as e:
                errors.append(f"{fn}: {str(e)}")

        if not results:
            raise RuntimeError(f"Không thể xử lý tệp: {'; '.join(errors)}")

        batch_zip = None
        if len(results) >= 2:
            try:
                zip_items = [{"session_id": r["session_id"], "filename": r["filename"]} for r in results]
                batch_zip = create_batch_zip(zip_items)
            except Exception:
                pass

        return {
            "success": True,
            "count": len(results),
            "total_requested": total,
            "images": results,
            "results": results,
            "batch_zip": batch_zip,
            "errors": errors
        }

    if resolve_async_mode(request, async_mode):
        job_id = submit_job(
            "watermark_clean",
            {"count": len(uploaded_items), "size_mode": size_mode, "auto_detect": auto_detect},
            lambda jid: _process_items_sync(job_id=jid),
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        res_data = await run_in_threadpool(_process_items_sync)
        return JSONResponse(res_data)
    except RuntimeError as re_err:
        raise HTTPException(status_code=500, detail=str(re_err))

@router.get("/sample")
async def api_get_sample_demo():
    """Generate and clean an authentic Gemini image watermark demo canvas."""
    try:
        sample = await run_in_threadpool(create_demo_sample_image)
        res = await run_in_threadpool(
            clean_watermark_from_bytes,
            image_bytes=sample["bytes"],
            original_filename=sample["filename"],
            size_mode="auto",
            auto_detect=True
        )
        return JSONResponse({
            "success": True,
            "demo": True,
            "image": res
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi tạo ảnh mẫu: {str(e)}")

@router.get("/sample-video")
async def api_get_sample_video():
    """Process the authentic Gemini Veo sample video and return clean result."""
    try:
        res = await run_in_threadpool(create_demo_sample_video)
        return JSONResponse({
            "success": True,
            "demo": True,
            "video": res,
            "image": res # compatibility fallback
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý video mẫu Veo: {str(e)}")

@router.delete("/cache")
async def api_clean_cache(older_than_minutes: int = Query(0)):
    """Wipe temporary watermark cache directory to reclaim storage space."""
    res = clean_watermark_cache(older_than_minutes=older_than_minutes)
    return JSONResponse(res)

@router.get("/cache-stats")
async def api_get_cache_stats():
    """Return cache storage statistics."""
    stats = get_watermark_cache_stats()
    return JSONResponse(stats)

@router.get("/file/{session_id}/{filename}")
async def api_download_clean_file(session_id: str, filename: str):
    """Serve or download a clean image, video, or batch ZIP package."""
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', session_id)
    clean_fn = Path(filename).name

    target_path = WATERMARK_DIR / clean_id / clean_fn
    if not target_path.exists() or not target_path.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp trên máy chủ.")

    ext = target_path.suffix.lower()
    if ext == ".zip":
        media_type = "application/zip"
    elif ext in [".mp4", ".m4v"]:
        media_type = "video/mp4"
    elif ext == ".webm":
        media_type = "video/webm"
    elif ext == ".mov":
        media_type = "video/quicktime"
    elif ext == ".png":
        media_type = "image/png"
    elif ext in [".jpg", ".jpeg"]:
        media_type = "image/jpeg"
    elif ext == ".webp":
        media_type = "image/webp"
    else:
        media_type = "application/octet-stream"

    return FileResponse(path=str(target_path), filename=clean_fn, media_type=media_type)
