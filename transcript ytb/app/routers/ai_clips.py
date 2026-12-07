import os
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import DOWNLOADS_DIR, SAMPLE_VIDEOS_DIR, UPLOADS_DIR
from app.core.assets import resolve_asset_path
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.ai_clips_service import (
    get_ai_config, save_ai_config, suggest_viral_clips, generate_viral_clip_pipeline, batch_generate_viral_clips
)
from app.services.transcript_service import fetch_universal_transcript

router = APIRouter(prefix="/api/ai-clips", tags=["AI Viral Shorts Studio"])

@router.get("/config")
async def api_get_ai_config():
    """Retrieve current Gemini API Key status and model."""
    config = get_ai_config()
    raw_key = config.get("api_key", "")
    masked_key = f"{raw_key[:4]}...{raw_key[-4:]}" if len(raw_key) > 8 else ("***" if raw_key else "")
    return JSONResponse({
        "has_key": config.get("has_key", False),
        "masked_key": masked_key,
        "model": config.get("model", "gemini-1.5-flash")
    })

@router.post("/config")
async def api_save_ai_config(
    api_key: str = Form(...),
    model: str = Form("gemini-1.5-flash")
):
    """Save Gemini API Key to enable AI Viral Clip Suggestions."""
    res = save_ai_config(api_key=api_key, model=model)
    return JSONResponse(res)

@router.post("/analyze")
async def api_analyze_for_viral_clips(
    request: Request,
    transcript_text: Optional[str] = Form(None),
    video_url: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    duration_mode: str = Form("auto"),
    custom_min_sec: Optional[int] = Form(None),
    custom_max_sec: Optional[int] = Form(None),
    async_mode: bool = Form(False)
):
    """
    Analyze transcript text (or fetch/extract it from video URL/session) and return
    3-6 viral clip suggestions with flexible start/end timestamps based on duration_mode.
    """
    from app.services.scene_service import get_video_info
    from app.services.whisper_service import transcribe_audio_whisper
    from app.services.ai_clips_service import fallback_heuristic_clips, suggest_viral_clips

    resolved_asset_path = str(resolve_asset_path(asset_ref)) if (asset_ref and asset_ref.strip()) else None

    def _run_analyze_sync(job_id: Optional[str] = None):
        text_to_analyze = transcript_text.strip() if transcript_text else ""
        target_video_path = resolved_asset_path
        video_duration = 60.0

        if job_id:
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 15, "preparing", "Đang chuẩn bị nội dung phân tích...")

        # 1. Resolve local video path if download session ID is provided
        if download_session_id and download_session_id.strip():
            d_dir = DOWNLOADS_DIR / download_session_id.strip()
            if d_dir.exists():
                for f in d_dir.iterdir():
                    if f.is_file() and f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
                        target_video_path = str(f)
                        break
                txt_files = list(d_dir.glob("*.txt"))
                if txt_files and not text_to_analyze:
                    text_to_analyze = txt_files[0].read_text(encoding="utf-8", errors="ignore")

        # 2. If no text yet and we have a local video file, run Whisper or extract duration
        if not text_to_analyze and target_video_path and os.path.exists(target_video_path):
            v_info = get_video_info(target_video_path)
            video_duration = v_info.get("duration", 60.0)
            if job_id:
                update_job_progress(job_id, 35, "transcribing", "Đang bóc băng âm thanh bằng Whisper...")
            try:
                whisper_res = transcribe_audio_whisper(target_video_path, model_size="tiny")
                if whisper_res.get("success") and whisper_res.get("clean_text"):
                    text_to_analyze = whisper_res.get("timestamped_text") or whisper_res.get("clean_text")
                    try:
                        (Path(target_video_path).parent / "transcript.txt").write_text(text_to_analyze, encoding="utf-8")
                    except Exception:
                        pass
            except Exception:
                pass

        # 3. If online URL is provided and still no text
        if not text_to_analyze and video_url and video_url.strip():
            if job_id:
                update_job_progress(job_id, 45, "fetching_transcript", "Đang lấy transcript từ URL...")
            try:
                t_res = fetch_universal_transcript(video_url.strip())
                if t_res.get("success") and t_res.get("transcript"):
                    text_to_analyze = t_res.get("transcript")
            except Exception:
                pass

        if job_id:
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 70, "analyzing", "Đang phân tích điểm nhấn viral bằng AI...")

        # 4. If we have text, run Gemini analysis or fallback heuristics
        if text_to_analyze:
            clips = suggest_viral_clips(
                transcript_text=text_to_analyze,
                duration_mode=duration_mode,
                duration_sec=video_duration,
                custom_min_sec=custom_min_sec,
                custom_max_sec=custom_max_sec
            )
        else:
            clips = fallback_heuristic_clips(
                transcript_text="",
                duration_mode=duration_mode,
                duration_sec=video_duration,
                custom_min_sec=custom_min_sec,
                custom_max_sec=custom_max_sec
            )
        return {"success": True, "clips": clips, "total": len(clips)}

    if resolve_async_mode(request, async_mode):
        job_id = submit_job(
            "ai_clips_analyze",
            {"duration_mode": duration_mode, "video_url": video_url, "download_session_id": download_session_id},
            lambda jid: _run_analyze_sync(job_id=jid),
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        res = await run_in_threadpool(_run_analyze_sync)
        return JSONResponse(res)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/generate")
async def api_generate_viral_clip(
    request: Request,
    start_time: str = Form(...),
    end_time: str = Form(...),
    clip_title: str = Form("Shorts Clip"),
    video_url: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    sample_video: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    ratio: str = Form("9:16"),
    quality: str = Form("balanced"),
    autocrop: bool = Form(True),
    layout_mode: str = Form("autocrop"),
    async_mode: bool = Form(False)
):
    """
    Cut video segment at exact timestamps with optional AutoCrop 9:16.
    """
    resolved_path = None
    if asset_ref and asset_ref.strip():
        resolved_path = str(resolve_asset_path(asset_ref))
    elif download_session_id and download_session_id.strip():
        d_dir = DOWNLOADS_DIR / download_session_id.strip()
        if d_dir.exists():
            for f in d_dir.iterdir():
                if f.is_file() and f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
                    resolved_path = str(f)
                    break

    elif sample_video and sample_video.strip():
        s_path = SAMPLE_VIDEOS_DIR / sample_video.strip()
        if s_path.exists():
            resolved_path = str(s_path)

    if not resolved_path and not (video_url and video_url.strip()):
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp file video hoặc URL video hợp lệ.")

    if resolve_async_mode(request, async_mode):
        def _job_fn(job_id: str):
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 25, "generating", f"Đang cắt & tạo clip '{clip_title.strip()}'...")
            res = generate_viral_clip_pipeline(
                start_time=start_time.strip(),
                end_time=end_time.strip(),
                clip_title=clip_title.strip(),
                video_path=resolved_path,
                video_url=video_url.strip() if video_url else None,
                ratio=ratio,
                quality=quality,
                autocrop=autocrop,
                layout_mode=layout_mode
            )
            update_job_progress(job_id, 95, "finalizing", "Đang hoàn tất...")
            return res

        job_id = submit_job(
            "ai_clips_generate",
            {"clip_title": clip_title, "start_time": start_time, "end_time": end_time, "ratio": ratio},
            _job_fn,
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        result = await run_in_threadpool(
            generate_viral_clip_pipeline,
            start_time=start_time.strip(),
            end_time=end_time.strip(),
            clip_title=clip_title.strip(),
            video_path=resolved_path,
            video_url=video_url.strip() if video_url else None,
            ratio=ratio,
            quality=quality,
            autocrop=autocrop,
            layout_mode=layout_mode
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/batch-generate")
async def api_batch_generate_viral_clips(
    request: Request,
    clips_json: str = Form(...),
    video_url: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    sample_video: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    ratio: str = Form("9:16"),
    quality: str = Form("balanced"),
    autocrop: bool = Form(False),
    layout_mode: str = Form("autocrop"),
    async_mode: bool = Form(False)
):
    """
    Cut multiple viral clips in batch, package into a single ZIP file.
    """
    import json
    try:
        clips_list = json.loads(clips_json)
        if not isinstance(clips_list, list) or len(clips_list) == 0:
            raise ValueError("Danh sách clip không hợp lệ.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Lỗi định dạng danh sách clip: {str(e)}")

    resolved_path = None
    if asset_ref and asset_ref.strip():
        resolved_path = str(resolve_asset_path(asset_ref))
    elif download_session_id and download_session_id.strip():
        d_dir = DOWNLOADS_DIR / download_session_id.strip()
        if d_dir.exists():
            for f in d_dir.iterdir():
                if f.is_file() and f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
                    resolved_path = str(f)
                    break

    elif sample_video and sample_video.strip():
        s_path = SAMPLE_VIDEOS_DIR / sample_video.strip()
        if s_path.exists():
            resolved_path = str(s_path)

    if not resolved_path and not (video_url and video_url.strip()):
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp file video hoặc URL video hợp lệ.")

    if resolve_async_mode(request, async_mode):
        def _job_fn(job_id: str):
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 20, "batch_generating", f"Đang xử lý hàng loạt {len(clips_list)} clips...")
            res = batch_generate_viral_clips(
                clips=clips_list,
                video_path=resolved_path,
                video_url=video_url.strip() if video_url else None,
                default_ratio=ratio,
                quality=quality,
                autocrop=autocrop,
                layout_mode=layout_mode
            )
            update_job_progress(job_id, 95, "finalizing", "Đang đóng gói ZIP...")
            return res

        job_id = submit_job(
            "ai_clips_batch_generate",
            {"clips_count": len(clips_list), "ratio": ratio, "quality": quality},
            _job_fn,
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        result = await run_in_threadpool(
            batch_generate_viral_clips,
            clips=clips_list,
            video_path=resolved_path,
            video_url=video_url.strip() if video_url else None,
            default_ratio=ratio,
            quality=quality,
            autocrop=autocrop,
            layout_mode=layout_mode
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
