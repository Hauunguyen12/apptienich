import os
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import JSONResponse
from app.core.config import SCENES_DIR, OUTPUT_DIR, BASE_DIR
from app.core.assets import resolve_asset_path
from app.services.prompt_service import generate_comfyui_prompt

router = APIRouter(prefix="/api/prompts", tags=["Prompts"])

@router.post("/generate")
async def api_generate_prompt(
    image_url: Optional[str] = Form(None),
    asset_ref: Optional[str] = Form(None),
    style_preset: str = Form("commercial"),
    target_engine: str = Form("flux"),
    custom_subject: Optional[str] = Form(None),
    api_key: Optional[str] = Form(None)
):
    """
    Generate ComfyUI / Midjourney / Video AI prompts from an extracted scene image or asset_ref.
    """
    try:
        if asset_ref and asset_ref.strip():
            full_path = resolve_asset_path(asset_ref)
        elif image_url and image_url.strip():
            # Resolve image_url (e.g. /scenes/session_id/scene_0001.jpg) to local filesystem path
            clean_url = image_url.strip()
            if clean_url.startswith("/scenes/"):
                rel_path = clean_url.replace("/scenes/", "")
                full_path = SCENES_DIR / rel_path
            elif clean_url.startswith("/sample-media/"):
                rel_path = clean_url.replace("/sample-media/", "")
                full_path = BASE_DIR / "sample_videos" / rel_path
            elif clean_url.startswith("/captures/"):
                from app.core.config import CAPTURES_DIR
                rel_path = clean_url.replace("/captures/", "")
                full_path = CAPTURES_DIR / rel_path
            elif clean_url.startswith("/watermark-clean/"):
                from app.core.config import WATERMARK_DIR
                rel_path = clean_url.replace("/watermark-clean/", "")
                full_path = WATERMARK_DIR / rel_path
            elif clean_url.startswith("/static/"):
                from app.core.config import STATIC_DIR
                rel_path = clean_url.replace("/static/", "")
                full_path = STATIC_DIR / rel_path
            else:
                full_path = Path(clean_url)
        else:
            raise HTTPException(status_code=400, detail="Vui lòng cung cấp image_url hoặc asset_ref.")

        if not full_path.exists():
            raise HTTPException(status_code=404, detail=f"Không tìm thấy tệp ảnh scene: {image_url or asset_ref}")

        result = generate_comfyui_prompt(
            image_path=str(full_path),
            style_preset=style_preset,
            target_engine=target_engine,
            custom_subject=custom_subject,
            api_key=api_key
        )
        return JSONResponse(result)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi tạo prompt: {str(e)}")
