import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import SAMPLE_VIDEOS_DIR, DOWNLOADS_DIR, UPLOADS_DIR
from app.core.assets import resolve_asset_path
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.modal_autocrop_service import (
    get_modal_endpoint, save_modal_endpoint, check_modal_health, process_autocrop_modal
)

router = APIRouter(prefix="/api/autocrop", tags=["AutoCrop Modal"])

@router.get("/config")
async def get_config():
    """Get current Modal endpoint configuration and test connection."""
    endpoint = get_modal_endpoint()
    health = await run_in_threadpool(check_modal_health, endpoint) if endpoint else {"online": False, "message": "Chưa cấu hình"}
    return JSONResponse({
        "endpoint_url": endpoint,
        "health": health
    })

@router.post("/config")
async def update_config(endpoint_url: str = Form(...)):
    """Save Modal endpoint URL."""
    clean_url = endpoint_url.strip()
    save_modal_endpoint(clean_url)
    health = await run_in_threadpool(check_modal_health, clean_url)
    return JSONResponse({
        "success": True,
        "endpoint_url": clean_url,
        "health": health
    })

@router.post("/process")
async def api_process_autocrop(
    request: Request,
    video_file: Optional[UploadFile] = File(None),
    video_url: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    sample_video: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    endpoint_url: Optional[str] = Form(None),
    ratio: str = Form("9:16"),
    quality: str = Form("balanced"),
    plan_only: bool = Form(False),
    async_mode: bool = Form(False)
):
    """
    Send video to Modal GPU cluster for AI Person-Tracking AutoCrop.
    Supports ratio ('9:16', '4:5', '1:1'), quality ('fast', 'balanced', 'high') and plan_only.
    """
    resolved_path = None

    # Handle local uploaded file or unified asset_ref
    if video_file:
        temp_upload = UPLOADS_DIR / f"upload_{video_file.filename}"
        with open(temp_upload, "wb") as f:
            content = await video_file.read()
            f.write(content)
        resolved_path = str(temp_upload)

    elif asset_ref and asset_ref.strip():
        resolved_path = str(resolve_asset_path(asset_ref))

    elif download_session_id and download_session_id.strip():
        d_dir = DOWNLOADS_DIR / download_session_id.strip()
        if not d_dir.exists():
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên tải.")
        for f in d_dir.iterdir():
            if f.is_file() and f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
                resolved_path = str(f)
                break
        if not resolved_path:
            raise HTTPException(status_code=404, detail="Không tìm thấy video trong phiên tải.")

    elif sample_video and sample_video.strip():
        sample_path = SAMPLE_VIDEOS_DIR / sample_video.strip()
        if not sample_path.exists():
            raise HTTPException(status_code=404, detail="Không tìm thấy video mẫu.")
        resolved_path = str(sample_path)

    elif not (video_url and video_url.strip()):
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp link video hoặc chọn tệp video.")

    if resolve_async_mode(request, async_mode):
        def _job_fn(job_id: str):
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 25, "processing", f"Đang xử lý AutoCrop ({ratio})...")
            res = process_autocrop_modal(
                video_path=resolved_path,
                video_url=video_url.strip() if video_url else None,
                endpoint_url=endpoint_url,
                ratio=ratio,
                quality=quality,
                plan_only=plan_only
            )
            update_job_progress(job_id, 95, "finalizing", "Đang hoàn tất...")
            return res

        job_id = submit_job(
            "autocrop_process",
            {"ratio": ratio, "quality": quality, "plan_only": plan_only, "sample_video": sample_video},
            _job_fn,
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        result = await run_in_threadpool(
            process_autocrop_modal,
            video_path=resolved_path,
            video_url=video_url.strip() if video_url else None,
            endpoint_url=endpoint_url,
            ratio=ratio,
            quality=quality,
            plan_only=plan_only
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

