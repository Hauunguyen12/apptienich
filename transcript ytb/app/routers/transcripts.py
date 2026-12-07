from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import TRANSCRIPTS_DIR, LINKS_TXT_PATH
from app.services.transcript_service import (
    fetch_youtube_transcript,
    fetch_universal_transcript,
    batch_fetch_transcripts
)

router = APIRouter(prefix="/api/transcripts", tags=["Transcripts"])

@router.get("/saved-links")
async def get_saved_links():
    """Load saved YouTube links from links.txt."""
    if LINKS_TXT_PATH.exists():
        with open(LINKS_TXT_PATH, "r", encoding="utf-8", errors="ignore") as f:
            lines = [l.strip() for l in f if l.strip().startswith("http")]
        return {
            "found": True,
            "total": len(lines),
            "links": lines[:50],
            "all_count": len(lines)
        }
    return {"found": False, "total": 0, "links": []}

@router.post("/fetch")
async def api_fetch_transcript(
    url: Optional[str] = Form(None),
    batch_urls: Optional[str] = Form(None),
    lang: str = Form("auto"),
    engine: str = Form("auto"),
    model_size: str = Form("base"),
    from_file: bool = Form(False)
):
    """
    Fetch transcripts for YouTube, Instagram, Facebook, or TikTok videos (single or batch).
    """
    try:
        urls_list = []
        if from_file and LINKS_TXT_PATH.exists():
            with open(LINKS_TXT_PATH, "r", encoding="utf-8", errors="ignore") as f:
                urls_list = [l.strip() for l in f if l.strip().startswith("http")]
        elif batch_urls and batch_urls.strip():
            urls_list = [l.strip() for l in batch_urls.splitlines() if l.strip().startswith("http")]
        elif url and url.strip():
            urls_list = [url.strip()]
            
        if not urls_list:
            raise HTTPException(status_code=400, detail="Vui lòng nhập ít nhất 1 đường link video (YouTube, Facebook, Instagram, TikTok).")

        if len(urls_list) == 1:
            res = await run_in_threadpool(
                fetch_universal_transcript,
                url=urls_list[0],
                lang=lang,
                engine=engine,
                model_size=model_size,
                output_dir=str(TRANSCRIPTS_DIR)
            )
            return JSONResponse({"single": True, "data": res})
        else:
            urls_to_run = urls_list[:30]
            batch_res = await run_in_threadpool(
                batch_fetch_transcripts,
                urls=urls_to_run,
                lang=lang,
                engine=engine,
                model_size=model_size,
                output_dir=str(TRANSCRIPTS_DIR)
            )
            batch_res["single"] = False
            batch_res["warning"] = f"Đã xử lý {len(urls_to_run)} link (tối đa 30 link/lần)." if len(urls_list) > 30 else None
            return JSONResponse(batch_res)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi bóc băng: {str(e)}")

@router.get("/zip/{session_id}")
async def download_transcript_zip(session_id: str):
    """Download batch transcripts as a ZIP file."""
    zip_path = TRANSCRIPTS_DIR / f"transcripts_{session_id}.zip"
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file zip.")
    return FileResponse(
        str(zip_path),
        media_type="application/zip",
        filename=f"transcripts_{session_id}.zip"
    )
