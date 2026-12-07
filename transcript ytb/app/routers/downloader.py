import os
import re
import uuid
import shutil
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Form, HTTPException, Query, UploadFile, File, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import DOWNLOADS_DIR, TRANSCRIPTS_DIR, UPLOADS_DIR
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.youtube_downloader_service import (
    fetch_media_info,
    download_media_video,
    trim_local_video,
    list_recent_downloads,
    delete_download_session,
    batch_delete_downloads,
    clear_all_downloads,
    create_batch_zip_archive,
    get_recent_download_errors
)
from app.services.whisper_service import transcribe_audio_whisper

router = APIRouter(prefix="/api/downloader", tags=["Social Video Downloader"])

@router.post("/cut-local")
async def api_cut_local_video(
    file: UploadFile = File(...),
    quality: str = Form("1080"),
    format_type: str = Form("video"),
    start_time: Optional[str] = Form(None),
    end_time: Optional[str] = Form(None),
    cut_mode: str = Form("fast")
):
    """
    Upload a local video file from user's computer and cut/trim it instantly,
    matching the exact experience and features of downloading from URL.
    """
    if not file or not file.filename:
        raise HTTPException(status_code=400, detail="Vui lòng chọn tệp video cần cắt.")

    temp_id = uuid.uuid4().hex[:8]
    safe_name = f"upload_{temp_id}_{file.filename}"
    temp_path = UPLOADS_DIR / safe_name
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        result = await run_in_threadpool(
            trim_local_video,
            file_path=str(temp_path),
            original_filename=file.filename,
            quality=quality,
            format_type=format_type,
            start_time=start_time,
            end_time=end_time,
            cut_mode=cut_mode
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể cắt video cục bộ: {str(e)}")
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass

@router.post("/info")
async def api_get_video_info(url: str = Form(...)):
    """Fetch video metadata (YouTube, Instagram, Facebook, TikTok)."""
    clean_url = url.strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp URL video hợp lệ.")

    try:
        info = await run_in_threadpool(fetch_media_info, url=clean_url)
        return JSONResponse(info)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể kiểm tra video: {str(e)}")

@router.post("/download")
async def api_download_video(
    request: Request,
    url: str = Form(...),
    quality: str = Form("1080"),
    format_type: str = Form("video"),
    start_time: Optional[str] = Form(None),
    end_time: Optional[str] = Form(None),
    cut_mode: str = Form("fast"),
    async_mode: bool = Form(False)
):
    """
    Download video or trim a segment before downloading using yt-dlp & FFmpeg.
    Supports cut_mode='fast' (stream copy ~3-5s) or 'accurate' (frame-accurate).
    """
    clean_url = url.strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp URL video hợp lệ.")

    if resolve_async_mode(request, async_mode):
        def _job_fn(job_id: str):
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 20, "downloading", "Đang tải video từ URL...")
            res = download_media_video(
                url=clean_url,
                quality=quality,
                format_type=format_type,
                start_time=start_time,
                end_time=end_time,
                cut_mode=cut_mode,
            )
            update_job_progress(job_id, 95, "finalizing", "Đang hoàn tất...")
            return res

        job_id = submit_job(
            "downloader_download",
            {"url": clean_url, "quality": quality, "format_type": format_type},
            _job_fn,
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        result = await run_in_threadpool(
            download_media_video,
            url=clean_url,
            quality=quality,
            format_type=format_type,
            start_time=start_time,
            end_time=end_time,
            cut_mode=cut_mode
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể tải video: {str(e)}")

@router.get("/history")
async def api_get_download_history(limit: int = Query(24, ge=1, le=100)):
    """Retrieve list of recently downloaded clips/audios."""
    try:
        items = await run_in_threadpool(list_recent_downloads, limit=limit)
        return JSONResponse({"downloads": items})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi lấy lịch sử tải: {str(e)}")

@router.get("/errors")
async def api_get_download_errors():
    """Retrieve recent download failure logs."""
    try:
        errors = await run_in_threadpool(get_recent_download_errors, limit=20)
        return JSONResponse({"errors": errors})
    except Exception as e:
        return JSONResponse({"errors": [], "error": str(e)})

@router.delete("/{session_id}")
async def api_delete_download(
    session_id: str,
    filename: Optional[str] = Query(None)
):
    """Delete a downloaded video session or an individual file."""
    try:
        success = await run_in_threadpool(delete_download_session, session_id=session_id, filename=filename)
        if not success:
            raise HTTPException(status_code=404, detail="Không tìm thấy tệp tải cần xóa.")
        return JSONResponse({"success": True, "message": "Đã xóa video thành công."})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xóa video: {str(e)}")

@router.post("/batch-delete")
async def api_batch_delete_downloads(items_json: str = Form(...)):
    """Delete multiple items from download history."""
    import json
    try:
        items = json.loads(items_json)
        if not isinstance(items, list):
            raise ValueError("Danh sách mục xóa không hợp lệ.")
        count = await run_in_threadpool(batch_delete_downloads, items=items)
        return JSONResponse({"success": True, "deleted_count": count})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xóa hàng loạt: {str(e)}")

@router.post("/batch-zip")
async def api_batch_zip_downloads(items_json: str = Form(...)):
    """
    Package multiple downloaded items into a single ZIP archive for instant 1-click batch download.
    """
    import json
    try:
        items = json.loads(items_json)
        if not isinstance(items, list) or len(items) == 0:
            raise HTTPException(status_code=400, detail="Không có tệp nào được chọn để đóng gói ZIP.")
        result = await run_in_threadpool(create_batch_zip_archive, items=items)
        return JSONResponse(result)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi đóng gói ZIP: {str(e)}")

@router.post("/clear-all")
async def api_clear_all_downloads():
    """Clear all download sessions and files."""
    try:
        count = await run_in_threadpool(clear_all_downloads)
        return JSONResponse({"success": True, "cleared_count": count})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xóa sạch lịch sử: {str(e)}")

@router.get("/file/{session_id}")
async def api_download_raw_file(session_id: str, filename: Optional[str] = Query(None)):
    """Direct attachment download for the media file or ZIP archive."""
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', session_id)
    session_dir = DOWNLOADS_DIR / clean_id
    if not session_dir.exists():
        raise HTTPException(status_code=404, detail="Phiên tải không tồn tại.")

    # 1. If a specific filename is requested
    if filename:
        clean_fn = Path(filename).name
        target_f = session_dir / clean_fn
        if target_f.exists() and target_f.is_file():
            media_type = "application/zip" if target_f.suffix.lower() == ".zip" else ("audio/mpeg" if target_f.suffix.lower() == ".mp3" else "video/mp4")
            return FileResponse(path=str(target_f), filename=target_f.name, media_type=media_type)

    # 2. Check meta.json for the primary file
    meta_path = session_dir / "meta.json"
    if meta_path.exists():
        try:
            import json
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            pref_name = meta.get("zip_filename") or meta.get("filename")
            if pref_name:
                pref_f = session_dir / pref_name
                if pref_f.exists() and pref_f.is_file():
                    media_type = "application/zip" if pref_f.suffix.lower() == ".zip" else ("audio/mpeg" if pref_f.suffix.lower() == ".mp3" else "video/mp4")
                    return FileResponse(path=str(pref_f), filename=pref_f.name, media_type=media_type)
        except Exception:
            pass

    # 3. Fallback: search for zip or media
    for f in session_dir.iterdir():
        if f.is_file() and f.suffix.lower() in (".zip", ".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
            media_type = "application/zip" if f.suffix.lower() == ".zip" else ("audio/mpeg" if f.suffix.lower() == ".mp3" else "video/mp4")
            return FileResponse(path=str(f), filename=f.name, media_type=media_type)

    raise HTTPException(status_code=404, detail="Không tìm thấy tệp media hoặc zip trong thư mục.")

@router.post("/transcribe/{session_id}")
async def api_transcribe_downloaded_clip(
    request: Request,
    session_id: str,
    model_size: str = Form("base"),
    language: str = Form("auto"),
    async_mode: bool = Form(False)
):
    """
    1-Click Whisper transcription for any downloaded video or audio clip.
    """
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', session_id)
    session_dir = DOWNLOADS_DIR / clean_id
    if not session_dir.exists():
        raise HTTPException(status_code=404, detail="Phiên tải không tồn tại.")

    target_media = None
    for f in session_dir.iterdir():
        if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
            target_media = f
            break

    if not target_media:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp media đã tải.")

    lang_param = None if (not language or language == "auto") else language

    def _run_transcribe_sync(job_id: Optional[str] = None):
        if job_id:
            if is_job_cancelled(job_id):
                raise JobCancelledError()
            update_job_progress(job_id, 25, "transcribing", f"Đang bóc băng Whisper ({model_size})...")
        res = transcribe_audio_whisper(
            media_path=str(target_media),
            model_size=model_size,
            language=lang_param
        )
        if not res.get("success"):
            raise RuntimeError(res.get("error", "Lỗi bóc băng Whisper."))

        if job_id:
            update_job_progress(job_id, 85, "saving", "Đang lưu file transcript TXT/SRT...")

        title = target_media.stem[:60]
        safe_title = re.sub(r'[\\/*?:"<>|]', "_", title)
        txt_path = TRANSCRIPTS_DIR / f"[Downloaded]_{safe_title}_clean.txt"
        srt_path = TRANSCRIPTS_DIR / f"[Downloaded]_{safe_title}.srt"

        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(res.get("clean_text", ""))
        with open(srt_path, "w", encoding="utf-8") as f:
            f.write(res.get("srt_text", ""))

        res["title"] = target_media.stem
        res["filename"] = target_media.name
        res["saved_txt"] = str(txt_path)
        res["saved_srt"] = str(srt_path)
        res["session_id"] = clean_id
        return res

    if resolve_async_mode(request, async_mode):
        job_id = submit_job(
            "downloader_transcribe",
            {"session_id": clean_id, "model_size": model_size, "language": language},
            lambda jid: _run_transcribe_sync(job_id=jid),
        )
        return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

    try:
        res = await run_in_threadpool(_run_transcribe_sync)
        return JSONResponse(res)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi bóc băng video đã tải: {str(e)}")
