import os
import uuid
import shutil
import tempfile
import subprocess
from typing import Optional
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import UPLOADS_DIR, SAMPLE_VIDEOS_DIR, DOWNLOADS_DIR, YT_DLP_PATH, SUBPROCESS_FLAGS
from app.core.assets import resolve_asset_path
from app.core.jobs import submit_job, update_job_progress, is_job_cancelled, JobCancelledError, resolve_async_mode
from app.services.whisper_service import transcribe_audio_whisper
from app.services.youtube_downloader_service import STANDARD_USER_AGENT, detect_platform, get_platform_label

router = APIRouter(prefix="/api/whisper", tags=["Whisper"])

@router.post("/transcribe")
async def api_whisper_transcribe(
    request: Request,
    file: Optional[UploadFile] = File(None),
    sample_filename: Optional[str] = Form(None),
    download_session_id: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    media_url: Optional[str] = Form(None),
    model_size: str = Form("base"),
    language: str = Form("auto"),
    async_mode: bool = Form(False)
):
    """
    Offline Whisper transcription supporting uploaded files, sample videos,
    previously downloaded clips, or direct online URLs (YouTube, Instagram, Facebook, TikTok).
    """
    use_async = resolve_async_mode(request, async_mode)
    try:
        clean_lang = None if (not language or language == "auto") else language
        media_input: Optional[str] = None
        clean_url: Optional[str] = None

        # 1. From uploaded file
        if file and file.filename:
            target_path = UPLOADS_DIR / f"whisper_{uuid.uuid4().hex[:8]}_{file.filename}"
            with open(target_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
            media_input = str(target_path)

        # 1b. From unified asset_ref
        elif asset_ref and asset_ref.strip():
            media_input = str(resolve_asset_path(asset_ref))

        # 2. From sample file
        elif sample_filename:
            target_path = SAMPLE_VIDEOS_DIR / sample_filename
            if not target_path.exists():
                raise HTTPException(status_code=404, detail="Không tìm thấy file mẫu.")
            media_input = str(target_path)

        # 3. From downloaded session clip
        elif download_session_id:
            session_dir = DOWNLOADS_DIR / download_session_id.strip()
            if not session_dir.exists():
                raise HTTPException(status_code=404, detail="Phiên tải không tồn tại.")
            target_media = None
            for f in session_dir.iterdir():
                if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
                    target_media = f
                    break
            if not target_media:
                raise HTTPException(status_code=404, detail="Không tìm thấy tệp media của phiên tải này.")
            media_input = str(target_media)

        # 4. From direct URL (YouTube, Instagram, Facebook, TikTok)
        elif media_url and media_url.strip():
            clean_url = media_url.strip()
        else:
            raise HTTPException(status_code=400, detail="Vui lòng cung cấp file, URL video hoặc phiên tải.")

        def _transcribe_url_sync(url_str: str, job_id: Optional[str] = None):
            platform = detect_platform(url_str)
            platform_name = get_platform_label(platform)
            with tempfile.TemporaryDirectory() as tmpdir:
                audio_out = os.path.join(tmpdir, "audio.%(ext)s")
                cmd = [
                    str(YT_DLP_PATH),
                    "--no-playlist",
                    "--user-agent", STANDARD_USER_AGENT,
                    "-x",
                    "--audio-format", "mp3",
                    "-o", audio_out,
                    url_str
                ]
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    errors="replace",
                    timeout=180,
                    creationflags=SUBPROCESS_FLAGS
                )
                downloaded_audio = None
                for f in os.listdir(tmpdir):
                    if f.endswith((".mp3", ".m4a", ".wav", ".opus", ".aac")):
                        downloaded_audio = os.path.join(tmpdir, f)
                        break
                if not downloaded_audio or not os.path.exists(downloaded_audio):
                    err_msg = proc.stderr.strip()[:200] or "Không tải được âm thanh từ URL."
                    raise RuntimeError(f"Lỗi tải {platform_name}: {err_msg}")
                if job_id:
                    if is_job_cancelled(job_id):
                        raise JobCancelledError()
                    update_job_progress(job_id, 50, "transcribing", f"Đang bóc băng Whisper ({model_size})...")
                res = transcribe_audio_whisper(
                    media_path=downloaded_audio,
                    model_size=model_size,
                    language=clean_lang
                )
                res["platform"] = platform
                res["platform_label"] = platform_name
                return res

        if use_async:
            def _job_fn(job_id: str):
                if is_job_cancelled(job_id):
                    raise JobCancelledError()
                if clean_url:
                    update_job_progress(job_id, 20, "downloading", "Đang tải âm thanh từ URL...")
                    return _transcribe_url_sync(clean_url, job_id=job_id)
                update_job_progress(job_id, 30, "transcribing", f"Đang bóc băng Whisper ({model_size})...")
                res = transcribe_audio_whisper(media_path=media_input, model_size=model_size, language=clean_lang)
                update_job_progress(job_id, 95, "finalizing", "Đang hoàn tất...")
                return res

            job_id = submit_job(
                "whisper_transcribe",
                {"model_size": model_size, "language": language, "media_url": clean_url, "sample_filename": sample_filename},
                _job_fn,
            )
            return JSONResponse({"job_id": job_id, "status": "queued"}, status_code=202)

        if clean_url:
            try:
                res = await run_in_threadpool(_transcribe_url_sync, clean_url)
            except RuntimeError as re_err:
                raise HTTPException(status_code=500, detail=str(re_err))
            return JSONResponse(res)

        res = await run_in_threadpool(transcribe_audio_whisper, media_path=media_input, model_size=model_size, language=clean_lang)
        return JSONResponse(res)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi Whisper: {str(e)}")
