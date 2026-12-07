import os
import uuid
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool
from app.core.config import SCENES_DIR, UPLOADS_DIR, SAMPLE_VIDEOS_DIR, DOWNLOADS_DIR
from app.core.assets import resolve_asset_path
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.scene_service import extract_scenes, create_scenes_zip, get_video_info, save_captured_frame

router = APIRouter(prefix="/api/scenes", tags=["Scenes"])

@router.get("/samples")
async def list_sample_videos():
    """List sample videos available in sample_videos directory."""
    samples = []
    if SAMPLE_VIDEOS_DIR.exists():
        for fname in sorted(os.listdir(SAMPLE_VIDEOS_DIR)):
            if fname.lower().endswith((".mp4", ".mov", ".mkv", ".webm")):
                fpath = SAMPLE_VIDEOS_DIR / fname
                info = get_video_info(str(fpath))
                samples.append({
                    "filename": fname,
                    "name": fname.replace("-da-xoa-watermark", "").replace("_", " ").replace(".mp4", ""),
                    "size_mb": info.get("size_mb", 0),
                    "duration": info.get("duration_formatted", "00:00"),
                    "resolution": info.get("resolution", "Unknown"),
                    "url": f"/sample-media/{fname}"
                })
    return {"samples": samples}

@router.post("/extract")
async def api_extract_scenes(
    request: Request,
    file: Optional[UploadFile] = File(None),
    sample_filename: Optional[str] = Form(None),
    youtube_url: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    mode: str = Form("smart_scene"),
    threshold: float = Form(0.28),
    interval: float = Form(2.0),
    count: int = Form(15),
    image_format: str = Form("jpg"),
    fps: float = Form(2.0),
    start_time: Optional[str] = Form(None),
    end_time: Optional[str] = Form(None),
    timestamps: Optional[str] = Form(None),
    include_middle: bool = Form(False),
    max_frames: int = Form(120),
    async_mode: bool = Form(False)
):
    """
    Extract scenes, first/last frames, or frame sequences from uploaded video, sample file, YouTube URL, or downloaded clip.
    """
    session_id = uuid.uuid4().hex[:10]
    use_async = resolve_async_mode(request, async_mode)

    try:
        video_input = None
        yt_url_clean = youtube_url.strip() if youtube_url and youtube_url.strip() else None

        if file and file.filename:
            safe_name = f"{session_id}_{file.filename}"
            target_path = UPLOADS_DIR / safe_name
            with open(target_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            video_input = str(target_path)

        elif asset_ref and asset_ref.strip():
            video_input = str(resolve_asset_path(asset_ref))

        elif sample_filename:
            sample_path = SAMPLE_VIDEOS_DIR / sample_filename
            if not sample_path.exists():
                raise HTTPException(status_code=404, detail="Không tìm thấy file mẫu.")
            video_input = str(sample_path)

        elif download_session_id and download_session_id.strip():
            d_dir = DOWNLOADS_DIR / download_session_id.strip()
            if not d_dir.exists():
                raise HTTPException(status_code=404, detail="Không tìm thấy thư mục clip đã tải.")
            found_media = None
            for f in d_dir.iterdir():
                if f.is_file() and f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
                    found_media = str(f)
                    break
            if not found_media:
                raise HTTPException(status_code=404, detail="Không tìm thấy file video trong phiên tải này.")
            video_input = found_media

        elif not yt_url_clean:
            raise HTTPException(status_code=400, detail="Vui lòng ném video, chọn video mẫu hoặc dán link YouTube.")

        def _download_yt_sync():
            import yt_dlp
            download_tmpl = str(UPLOADS_DIR / f"{session_id}_%(id)s.%(ext)s")
            ydl_opts = {
                "format": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
                "outtmpl": download_tmpl,
                "quiet": True,
                "no_warnings": True,
                "concurrent_fragment_downloads": 5,
                "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
                "js_runtimes": {"node": {}}
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(yt_url_clean, download=True)
                downloaded_file = ydl.prepare_filename(info)
                if not os.path.exists(downloaded_file):
                    base_stem = str(UPLOADS_DIR / f"{session_id}_{info.get('id')}")
                    for ext in [".mp4", ".mkv", ".webm"]:
                        if os.path.exists(base_stem + ext):
                            downloaded_file = base_stem + ext
                            break
            return downloaded_file

        if use_async:
            def _job_fn(job_id: str):
                if is_job_cancelled(job_id):
                    raise JobCancelledError()
                resolved_video = video_input
                if not resolved_video and yt_url_clean:
                    update_job_progress(job_id, 15, "downloading", "Đang tải video từ YouTube...")
                    resolved_video = _download_yt_sync()
                if is_job_cancelled(job_id):
                    raise JobCancelledError()
                update_job_progress(job_id, 45, "extracting", f"Đang tách cảnh ({mode})...")
                res = extract_scenes(
                    video_path=resolved_video,
                    output_dir=str(SCENES_DIR),
                    mode=mode,
                    threshold=threshold,
                    interval=interval,
                    count=count,
                    session_id=session_id,
                    image_format=image_format,
                    fps=fps,
                    start_time=start_time,
                    end_time=end_time,
                    timestamps=timestamps,
                    include_middle=include_middle,
                    max_frames=max_frames,
                )
                update_job_progress(job_id, 95, "finalizing", "Đang hoàn tất...")
                return res

            job_id = submit_job(
                "scenes_extract",
                {"mode": mode, "session_id": session_id, "sample_filename": sample_filename, "youtube_url": yt_url_clean},
                _job_fn,
            )
            return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

        if not video_input and yt_url_clean:
            video_input = await run_in_threadpool(_download_yt_sync)

        result = await run_in_threadpool(
            extract_scenes,
            video_path=video_input,
            output_dir=str(SCENES_DIR),
            mode=mode,
            threshold=threshold,
            interval=interval,
            count=count,
            session_id=session_id,
            image_format=image_format,
            fps=fps,
            start_time=start_time,
            end_time=end_time,
            timestamps=timestamps,
            include_middle=include_middle,
            max_frames=max_frames
        )
        return JSONResponse(result)

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi cắt video: {str(e)}")

@router.post("/save-frame")
async def api_save_captured_frame(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    timestamp_sec: float = Form(0.0),
    label: Optional[str] = Form(None),
    image_format: str = Form("png"),
    index: int = Form(1)
):
    """Save a manually captured frame from the live video preview player."""
    try:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Dữ liệu ảnh trống.")
        result = await run_in_threadpool(
            save_captured_frame,
            file_bytes=raw_bytes,
            session_id=session_id.strip() if session_id and session_id.strip() else None,
            timestamp_sec=timestamp_sec,
            label=label,
            image_format=image_format,
            index=index,
            output_dir=str(SCENES_DIR)
        )
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi lưu frame: {str(e)}")

@router.get("/zip/{session_id}")
async def download_scenes_zip(session_id: str):
    """Download all extracted scenes as a ZIP file."""
    zip_path = await run_in_threadpool(create_scenes_zip, session_id, str(SCENES_DIR))
    if not zip_path or not os.path.exists(zip_path):
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh của phiên này.")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"scenes_{session_id}.zip"
    )

