import os
import time
import uuid
import json
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, Dict, Any

from app.core.config import DOWNLOADS_DIR, YT_DLP_PATH

# Default or cached endpoint configuration file
CONFIG_FILE = Path(__file__).resolve().parent.parent / "core" / "modal_config.json"

def get_modal_endpoint() -> str:
    """Retrieve saved Modal endpoint URL or return empty string."""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("endpoint_url", "").strip()
        except Exception:
            pass
    return ""

def save_modal_endpoint(url: str):
    """Save Modal endpoint URL."""
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"endpoint_url": url.strip()}, f, indent=2)

def check_modal_health(endpoint_url: str) -> Dict[str, Any]:
    """Ping Modal endpoint to verify status."""
    clean_url = endpoint_url.strip().rstrip("/")
    if not clean_url:
        return {"online": False, "message": "Chưa cấu hình Modal endpoint"}

    try:
        req = urllib.request.Request(clean_url, headers={"User-Agent": "StudioClient"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            if resp.status == 200:
                body = json.loads(resp.read().decode("utf-8"))
                return {"online": True, "details": body}
    except Exception as e:
        return {"online": False, "message": str(e)}

    return {"online": False, "message": "Không nhận được phản hồi"}

def process_autocrop_modal(
    video_path: Optional[str] = None,
    video_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    ratio: str = "9:16",
    quality: str = "balanced",
    plan_only: bool = False
) -> Dict[str, Any]:
    """
    Send video file or online video URL to Modal.com T4 GPU cluster,
    retrieve the cropped vertical MP4 (or plan analysis), and save to local downloads.
    """
    modal_url = (endpoint_url or get_modal_endpoint()).strip().rstrip("/")
    if not modal_url:
        raise ValueError("Vui lòng nhập Modal Endpoint URL (Xem hướng dẫn thiết lập Modal bên dưới)")

    crop_api_url = f"{modal_url}/api/crop"

    safe_ratio = ratio.replace(":", "x")
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"dl_autocrop_{timestamp_str}_{rand_suffix}"
    session_dir = DOWNLOADS_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    output_filename = f"vertical_{safe_ratio}_{session_id}.mp4"
    local_target = session_dir / output_filename
    meta_path = session_dir / "meta.json"

    import requests

    try:
        t0 = time.time()
        form_data = {
            "ratio": ratio,
            "quality": quality,
            "plan_only": "true" if plan_only else "false"
        }

        if video_url and video_url.strip():
            form_data["video_url"] = video_url.strip()
            response = requests.post(crop_api_url, data=form_data, timeout=600, stream=not plan_only)
        elif video_path and os.path.exists(video_path):
            with open(video_path, "rb") as f_in:
                files = {"video_file": (Path(video_path).name, f_in, "video/mp4")}
                response = requests.post(crop_api_url, data=form_data, files=files, timeout=600, stream=not plan_only)
        else:
            raise ValueError("Vui lòng cung cấp file video hoặc liên kết video hợp lệ.")

        if response.status_code != 200:
            err_msg = response.text[:300]
            raise RuntimeError(f"Lỗi từ Modal Cloud ({response.status_code}): {err_msg}")

        if plan_only:
            return response.json()

        # Stream response bytes to disk
        with open(local_target, "wb") as f_out:
            for chunk in response.iter_content(chunk_size=1024 * 512):
                if chunk:
                    f_out.write(chunk)

        elapsed = round(time.time() - t0, 2)
        file_size_mb = round(local_target.stat().st_size / (1024 * 1024), 2)

        scenes_hdr = response.headers.get("X-AutoCrop-Scenes", "N/A")
        dims_hdr = response.headers.get("X-AutoCrop-Dimensions", "720x1280")

        result = {
            "success": True,
            "session_id": session_id,
            "filename": output_filename,
            "file_url": f"/downloads/{session_id}/{output_filename}",
            "file_size_mb": file_size_mb,
            "format_type": "video",
            "quality": f"AutoCrop {ratio}",
            "is_trimmed": True,
            "trim_range": f"AutoCrop {ratio} ({dims_hdr})",
            "scenes_detected": scenes_hdr,
            "elapsed_seconds": elapsed,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        return result

    except Exception as e:
        # Clean up on failure
        if local_target.exists():
            try:
                local_target.unlink()
            except Exception:
                pass
        raise RuntimeError(f"Lỗi xử lý AutoCrop trên Modal: {str(e)}")

