import json
import shutil
import uuid
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from app.core.assets import parse_asset_ref, resolve_asset_path
from app.core.config import SAMPLE_VIDEOS_DIR, UPLOADS_DIR
from app.core.jobs import submit_job
from app.services.pipeline_service import get_preset_by_id, get_presets, run_pipeline_job

router = APIRouter(prefix="/api/pipelines", tags=["Preset Pipelines"])


@router.get("/presets")
async def api_list_pipeline_presets():
    """Return metadata and configurable options for all built-in 1-click preset pipelines."""
    return JSONResponse({"presets": get_presets()})


@router.post("/run")
async def api_run_pipeline(
    preset_id: str = Form(...),
    url: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    sample_filename: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    options_json: Optional[str] = Form(None),
):
    """Submit a multi-step preset pipeline job to the background worker pool."""
    preset = get_preset_by_id(preset_id.strip())
    if not preset:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy preset: {preset_id}")

    options = {}
    if options_json and options_json.strip():
        try:
            options = json.loads(options_json)
            if not isinstance(options, dict):
                raise ValueError("options_json phải là JSON object.")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"options_json không hợp lệ: {exc}")

    local_path: Optional[str] = None
    initial_ref = None
    clean_url = url.strip() if (url and url.strip()) else None

    if file and file.filename:
        temp_name = f"pipe_{uuid.uuid4().hex[:8]}_{file.filename}"
        target_path = UPLOADS_DIR / temp_name
        with open(target_path, "wb") as buf:
            shutil.copyfileobj(file.file, buf)
        local_path = str(target_path)
        initial_ref = {"source": "uploads", "session_id": temp_name, "filename": temp_name}
    elif asset_ref and asset_ref.strip():
        parsed = parse_asset_ref(asset_ref)
        resolved = resolve_asset_path(parsed)
        local_path = str(resolved)
        initial_ref = parsed.model_dump()
    elif sample_filename and sample_filename.strip():
        s_path = SAMPLE_VIDEOS_DIR / sample_filename.strip()
        if not s_path.exists():
            raise HTTPException(status_code=404, detail="Không tìm thấy video mẫu.")
        local_path = str(s_path)
    elif not clean_url:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp URL video, tệp video, video mẫu hoặc asset_ref.")

    job_id = submit_job(
        f"pipeline:{preset_id}",
        {"preset_id": preset_id, "url": clean_url, "asset_ref": initial_ref, "options": options},
        lambda jid: run_pipeline_job(
            job_id=jid,
            preset_id=preset_id,
            url=clean_url,
            local_path=local_path,
            initial_asset_ref=initial_ref,
            options=options,
        ),
    )
    return JSONResponse({"job_id": job_id, "status": "queued", "preset_id": preset_id}, status_code=202)
