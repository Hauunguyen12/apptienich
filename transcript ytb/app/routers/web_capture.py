import os
from pathlib import Path
from typing import Optional
import shutil
import uuid
from fastapi import APIRouter, Form, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool

from app.core.config import CAPTURES_DIR, UPLOADS_DIR
from app.services.web_capture_service import (
    capture_webpage_full,
    list_recent_captures,
    delete_capture_session,
    slice_image_aspect_ratio,
    check_chrome_debug_status,
    launch_chrome_debugging,
    capture_from_active_chrome,
    import_uploaded_image_capture
)

router = APIRouter(prefix="/api/capture", tags=["Web Capture"])

@router.post("")
async def api_capture_webpage(
    url: str = Form(...),
    device: str = Form("desktop"),
    export_format: str = Form("png"),
    auto_scroll: bool = Form(True),
    hide_popups: bool = Form(True),
    delay_seconds: float = Form(1.0),
    split_16x9: bool = Form(False)
):
    """
    Capture full-page web screenshot and optional PDF export.
    Runs asynchronously in threadpool to keep the server reactive.
    """
    clean_url = url.strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp URL trang web hợp lệ.")

    try:
        result = await run_in_threadpool(
            capture_webpage_full,
            url=clean_url,
            device=device,
            export_format=export_format,
            auto_scroll=auto_scroll,
            hide_popups=hide_popups,
            delay_seconds=delay_seconds,
            split_16x9=split_16x9
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể chụp trang web: {str(e)}")

@router.post("/slice")
async def api_slice_capture(
    session_id: str = Form(...),
    aspect_ratio: str = Form("16:9"),
    overlap_last: bool = Form(True)
):
    """
    Split an existing captured image into sequential 16:9 (or custom aspect ratio) slices.
    """
    clean_id = session_id.strip()
    session_dir = CAPTURES_DIR / clean_id
    png_path = session_dir / "full_page.png"

    if not png_path.exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy ảnh chụp gốc của phiên {clean_id}")

    try:
        slice_result = await run_in_threadpool(
            slice_image_aspect_ratio,
            image_path=png_path,
            aspect_ratio=aspect_ratio,
            overlap_last=overlap_last
        )
        return JSONResponse(slice_result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi chia nhỏ ảnh: {str(e)}")

@router.get("/history")
async def api_get_capture_history(limit: int = Query(24, ge=1, le=100)):
    """Retrieve list of recently captured web pages."""
    try:
        captures = await run_in_threadpool(list_recent_captures, limit=limit)
        return JSONResponse({"captures": captures})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi lấy lịch sử chụp: {str(e)}")

@router.delete("/{session_id}")
async def api_delete_capture(session_id: str):
    """Delete a captured web session."""
    try:
        success = await run_in_threadpool(delete_capture_session, session_id=session_id)
        if not success:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên chụp cần xóa.")
        return JSONResponse({"success": True, "message": "Đã xóa ảnh chụp thành công."})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xóa phiên chụp: {str(e)}")

@router.get("/download/{session_id}/{file_type}")
async def api_download_capture_file(session_id: str, file_type: str):
    """Download the full-page PNG or PDF file."""
    session_dir = CAPTURES_DIR / session_id
    if not session_dir.exists():
        raise HTTPException(status_code=404, detail="Phiên chụp không tồn tại.")

    if file_type == "png":
        file_path = session_dir / "full_page.png"
        filename = f"{session_id}_fullpage.png"
        media_type = "image/png"
    elif file_type == "pdf":
        file_path = session_dir / "document.pdf"
        filename = f"{session_id}_document.pdf"
        media_type = "application/pdf"
    else:
        raise HTTPException(status_code=400, detail="Loại tệp không hợp lệ (hỗ trợ 'png' hoặc 'pdf').")

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Tệp {file_type.upper()} không tồn tại cho phiên chụp này.")

    return FileResponse(path=str(file_path), filename=filename, media_type=media_type)



@router.get("/chrome-status")
async def api_get_chrome_debug_status(port: int = Query(9222)):
    """Check if Chrome is running in remote debugging mode and list open tabs."""
    try:
        status = await run_in_threadpool(check_chrome_debug_status, port=port)
        return JSONResponse(status)
    except Exception as e:
        return JSONResponse({"running": False, "error": str(e), "tabs": []})

@router.post("/chrome-launch")
async def api_launch_chrome_debug(port: int = Form(9222)):
    """Launch Chrome with --remote-debugging-port."""
    try:
        res = await run_in_threadpool(launch_chrome_debugging, port=port)
        return JSONResponse(res)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể khởi động Chrome: {str(e)}")

@router.post("/chrome-capture")
async def api_capture_from_chrome(
    tab_id: Optional[str] = Form(None),
    port: int = Form(9222),
    auto_scroll: bool = Form(True),
    hide_popups: bool = Form(True),
    delay_seconds: float = Form(1.0),
    split_16x9: bool = Form(False)
):
    """Capture full-page screenshot directly from user's live Chrome tab."""
    try:
        result = await run_in_threadpool(
            capture_from_active_chrome,
            port=port,
            tab_id=tab_id,
            auto_scroll=auto_scroll,
            hide_popups=hide_popups,
            delay_seconds=delay_seconds,
            split_16x9=split_16x9
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể chụp từ Chrome: {str(e)}")

@router.post("/upload")
async def api_upload_capture_image(
    file: UploadFile = File(...),
    split_16x9: bool = Form(False)
):
    """Import an uploaded or pasted full-page screenshot into Tab 5."""
    if not file or not file.filename:
        raise HTTPException(status_code=400, detail="Vui lòng chọn hoặc dán ảnh chụp.")

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    temp_name = f"temp_cap_{uuid.uuid4().hex[:6]}_{file.filename}"
    temp_path = UPLOADS_DIR / temp_name

    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        result = await run_in_threadpool(
            import_uploaded_image_capture,
            file_path=str(temp_path),
            original_filename=file.filename,
            split_16x9=split_16x9
        )
        return JSONResponse(result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi nạp ảnh chụp: {str(e)}")
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass
