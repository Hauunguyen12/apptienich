"""
Multi-step Preset Pipeline Engine running on top of the persistent SQLite Job Queue.
Calls existing service functions directly and preserves intermediate step outputs even on failure.
"""
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.assets import build_asset_url
from app.core.config import DOWNLOADS_DIR, SCENES_DIR, WATERMARK_DIR
from app.core.jobs import (
    JobCancelledError,
    is_job_cancelled,
    save_partial_job_result,
    update_job_progress,
)
from app.services.ai_clips_service import (
    batch_generate_viral_clips,
    fallback_heuristic_clips,
    suggest_viral_clips,
)
from app.services.modal_autocrop_service import process_autocrop_modal
from app.services.prompt_service import generate_comfyui_prompt
from app.services.scene_service import extract_scenes, get_video_info
from app.services.watermark_service import clean_watermark_from_video
from app.services.whisper_service import transcribe_audio_whisper
from app.services.youtube_downloader_service import download_media_video

PRESETS: List[Dict[str, Any]] = [
    {
        "id": "social_to_shorts",
        "name": "Social Video → AI Viral Shorts",
        "description": "Tải video (hoặc dùng video có sẵn) → Bóc băng Whisper → Phân tích đoạn Viral → Tự động cắt Top N Shorts.",
        "accepts": ["url", "asset_ref", "file", "sample"],
        "steps": ["Download / Resolve Media", "Whisper Transcribe", "AI Viral Clips"],
        "options": [
            {"key": "model_size", "label": "Whisper Model", "type": "select", "default": "base", "choices": ["tiny", "base", "small"]},
            {"key": "duration_mode", "label": "Độ dài Shorts", "type": "select", "default": "auto", "choices": ["auto", "short", "standard", "long"]},
            {"key": "auto_generate", "label": "Tự động cắt Top N clips", "type": "boolean", "default": False},
            {"key": "top_n", "label": "Số clip cắt tự động", "type": "number", "default": 2, "min": 1, "max": 5},
            {"key": "autocrop", "label": "AutoCrop 9:16 (Modal GPU)", "type": "boolean", "default": False},
        ],
    },
    {
        "id": "social_to_vertical",
        "name": "Social Video → Clean & Vertical 9:16",
        "description": "Tải video (hoặc dùng video có sẵn) → Tùy chọn xóa Watermark Gemini/Veo → AutoCrop 9:16 (Modal GPU).",
        "accepts": ["url", "asset_ref", "file", "sample"],
        "steps": ["Download / Resolve Media", "Watermark Clean (Optional)", "Modal AutoCrop 9:16"],
        "options": [
            {"key": "clean_watermark", "label": "Xóa Watermark Gemini/Veo trước", "type": "boolean", "default": False},
            {"key": "ratio", "label": "Tỉ lệ khung hình", "type": "select", "default": "9:16", "choices": ["9:16", "4:5", "1:1"]},
            {"key": "quality", "label": "Chất lượng AutoCrop", "type": "select", "default": "balanced", "choices": ["fast", "balanced", "high"]},
        ],
    },
    {
        "id": "video_to_prompts",
        "name": "Video → Keyframes → AI Prompts",
        "description": "Từ video → Tách cảnh / Keyframe → Sinh bộ Prompt ComfyUI / Flux / Motion cho Top K khung hình.",
        "accepts": ["url", "asset_ref", "file", "sample"],
        "steps": ["Resolve / Download Video", "Scene / Keyframe Extract", "AI Prompt Generator"],
        "options": [
            {"key": "scene_mode", "label": "Chế độ tách cảnh", "type": "select", "default": "smart_scene", "choices": ["smart_scene", "first_last", "keyframe", "count"]},
            {"key": "top_k", "label": "Số keyframe tạo Prompt", "type": "number", "default": 3, "min": 1, "max": 10},
            {"key": "style_preset", "label": "Phong cách Prompt", "type": "select", "default": "commercial", "choices": ["commercial", "ugc", "cinematic", "macro"]},
        ],
    },
]


def get_presets() -> List[Dict[str, Any]]:
    return PRESETS


def get_preset_by_id(preset_id: str) -> Optional[Dict[str, Any]]:
    for p in PRESETS:
        if p["id"] == preset_id:
            return p
    return None


def _check_cancel(job_id: str) -> None:
    if is_job_cancelled(job_id):
        raise JobCancelledError("Tác vụ đã bị hủy bởi người dùng.")


def _resolve_video_input(
    job_id: str,
    url: Optional[str],
    local_path: Optional[str],
    initial_asset_ref: Optional[Dict[str, Any]],
    steps: List[Dict[str, Any]],
    step_label: str,
    progress_pct: int,
) -> Dict[str, Any]:
    """Resolve local_path or download from URL, returning {video_path, asset_ref, download_result}."""
    _check_cancel(job_id)
    update_job_progress(job_id, progress_pct, step_label, "Đang chuẩn bị nguồn video...")

    if local_path and os.path.exists(local_path):
        step_entry = {
            "step": step_label,
            "status": "completed",
            "asset_ref": initial_asset_ref,
            "video_path": local_path,
        }
        steps.append(step_entry)
        return {"video_path": local_path, "asset_ref": initial_asset_ref, "download_result": None}

    if url and url.strip():
        dl_res = download_media_video(url=url.strip(), quality="1080", format_type="video")
        sess_id = dl_res["session_id"]
        fname = dl_res["filename"]
        vpath = str(DOWNLOADS_DIR / sess_id / fname)
        ref = {"source": "downloads", "session_id": sess_id, "filename": fname}
        steps.append({
            "step": step_label,
            "status": "completed",
            "asset_ref": ref,
            "file_url": dl_res.get("file_url"),
            "title": dl_res.get("title"),
            "file_size_mb": dl_res.get("file_size_mb"),
        })
        return {"video_path": vpath, "asset_ref": ref, "download_result": dl_res}

    raise ValueError("Vui lòng cung cấp URL video, tệp video, hoặc asset_ref hợp lệ.")


def run_pipeline_job(
    job_id: str,
    preset_id: str,
    url: Optional[str] = None,
    local_path: Optional[str] = None,
    initial_asset_ref: Optional[Dict[str, Any]] = None,
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute a preset pipeline sequentially inside a background job."""
    opts = options or {}
    steps: List[Dict[str, Any]] = []
    result: Dict[str, Any] = {"preset_id": preset_id, "steps": steps}

    try:
        if preset_id == "social_to_shorts":
            # Step 1: Download / Resolve Media
            media = _resolve_video_input(
                job_id, url, local_path, initial_asset_ref, steps,
                "Step 1/3: Resolve Media", 15,
            )
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            # Step 2: Whisper Transcribe
            model_size = str(opts.get("model_size", "base"))
            update_job_progress(job_id, 40, "Step 2/3: Whisper Transcribe", f"Đang bóc băng âm thanh ({model_size})...")
            w_res = transcribe_audio_whisper(media_path=media["video_path"], model_size=model_size)
            if not w_res.get("success"):
                raise RuntimeError(w_res.get("error", "Whisper transcribe thất bại"))

            transcript_text = w_res.get("timestamped_text") or w_res.get("clean_text") or ""
            steps.append({
                "step": "Step 2/3: Whisper Transcribe",
                "status": "completed",
                "detected_language": w_res.get("detected_language"),
                "cues_count": w_res.get("cues_count", 0),
                "clean_text": w_res.get("clean_text", ""),
                "timestamped_text": transcript_text,
                "srt_text": w_res.get("srt_text", ""),
            })
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            # Step 3: AI Viral Clips Analyze (+ optional auto-generate)
            update_job_progress(job_id, 72, "Step 3/3: AI Viral Clips", "Đang phân tích các đoạn Highlight Viral...")
            v_info = get_video_info(media["video_path"])
            duration_sec = float(v_info.get("duration") or w_res.get("duration") or 60.0)
            dur_mode = str(opts.get("duration_mode", "auto"))

            if transcript_text.strip():
                clips = suggest_viral_clips(
                    transcript_text=transcript_text,
                    duration_mode=dur_mode,
                    duration_sec=duration_sec,
                )
            else:
                clips = fallback_heuristic_clips(
                    transcript_text="",
                    duration_mode=dur_mode,
                    duration_sec=duration_sec,
                )

            step3_out: Dict[str, Any] = {
                "step": "Step 3/3: AI Viral Clips",
                "status": "completed",
                "clips": clips,
                "total": len(clips),
            }

            if opts.get("auto_generate") and clips:
                top_n = max(1, min(5, int(opts.get("top_n", 2))))
                update_job_progress(job_id, 85, "Step 3/3: Generating Top Clips", f"Đang cắt {min(top_n, len(clips))} clip viral...")
                batch_res = batch_generate_viral_clips(
                    clips=clips[:top_n],
                    video_path=media["video_path"],
                    default_ratio="9:16",
                    quality="balanced",
                    autocrop=bool(opts.get("autocrop", False)),
                    layout_mode="autocrop" if opts.get("autocrop") else "raw",
                )
                step3_out["generated_batch"] = batch_res
                if batch_res.get("session_id"):
                    step3_out["asset_ref"] = {
                        "source": "downloads",
                        "session_id": batch_res["session_id"],
                        "filename": batch_res.get("zip_filename"),
                    }

            steps.append(step3_out)
            save_partial_job_result(job_id, result)
            return result

        elif preset_id == "social_to_vertical":
            # Step 1: Download / Resolve
            media = _resolve_video_input(
                job_id, url, local_path, initial_asset_ref, steps,
                "Step 1/3: Resolve Media", 15,
            )
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            active_path = media["video_path"]
            active_ref = media["asset_ref"]

            # Step 2: Optional Watermark Clean
            if opts.get("clean_watermark"):
                update_job_progress(job_id, 42, "Step 2/3: Watermark Clean", "Đang xóa watermark Gemini/Veo...")
                wm_res = clean_watermark_from_video(
                    video_source_path=Path(active_path),
                    original_filename=Path(active_path).name,
                    size_mode="auto",
                )
                wm_ref = {
                    "source": "watermark_clean",
                    "session_id": wm_res["session_id"],
                    "filename": wm_res["filename"],
                }
                active_path = str(WATERMARK_DIR / wm_res["session_id"] / wm_res["filename"])
                active_ref = wm_ref
                steps.append({
                    "step": "Step 2/3: Watermark Clean",
                    "status": "completed",
                    "asset_ref": wm_ref,
                    "clean_url": wm_res.get("clean_url"),
                    "file_size_mb": wm_res.get("file_size_mb"),
                })
            else:
                steps.append({
                    "step": "Step 2/3: Watermark Clean",
                    "status": "skipped",
                    "asset_ref": active_ref,
                })
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            # Step 3: Modal AutoCrop 9:16
            ratio = str(opts.get("ratio", "9:16"))
            quality = str(opts.get("quality", "balanced"))
            update_job_progress(job_id, 70, f"Step 3/3: Modal AutoCrop {ratio}", "Đang gửi video lên Modal GPU...")
            ac_res = process_autocrop_modal(
                video_path=active_path,
                ratio=ratio,
                quality=quality,
                plan_only=False,
            )
            ac_ref = {
                "source": "downloads",
                "session_id": ac_res["session_id"],
                "filename": ac_res.get("filename"),
            }
            steps.append({
                "step": f"Step 3/3: Modal AutoCrop {ratio}",
                "status": "completed",
                "asset_ref": ac_ref,
                "file_url": ac_res.get("file_url"),
                "file_size_mb": ac_res.get("file_size_mb"),
                "elapsed_seconds": ac_res.get("elapsed_seconds"),
            })
            save_partial_job_result(job_id, result)
            return result

        elif preset_id == "video_to_prompts":
            # Step 1: Resolve / Download Video
            media = _resolve_video_input(
                job_id, url, local_path, initial_asset_ref, steps,
                "Step 1/3: Resolve Video", 15,
            )
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            # Step 2: Scene / Keyframe Extract
            scene_mode = str(opts.get("scene_mode", "smart_scene"))
            update_job_progress(job_id, 45, "Step 2/3: Scene Extract", f"Đang tách keyframe ({scene_mode})...")
            sc_res = extract_scenes(
                video_path=media["video_path"],
                output_dir=str(SCENES_DIR),
                mode=scene_mode,
            )
            scenes_list = sc_res.get("scenes", [])
            steps.append({
                "step": "Step 2/3: Scene Extract",
                "status": "completed",
                "session_id": sc_res.get("session_id"),
                "total_scenes": sc_res.get("total_scenes", len(scenes_list)),
                "zip_url": sc_res.get("zip_url"),
                "scenes": scenes_list,
                "video_info": sc_res.get("video_info"),
                "asset_ref": {
                    "source": "scenes",
                    "session_id": sc_res.get("session_id"),
                    "filename": scenes_list[0]["filename"] if scenes_list else None,
                },
            })
            save_partial_job_result(job_id, result)
            _check_cancel(job_id)

            # Step 3: AI Prompt Generator on top K keyframes
            top_k = max(1, min(10, int(opts.get("top_k", 3))))
            style_preset = str(opts.get("style_preset", "commercial"))
            selected_frames = scenes_list[:top_k]
            prompts_out: List[Dict[str, Any]] = []
            sess_id = sc_res.get("session_id")

            for idx, frame in enumerate(selected_frames):
                _check_cancel(job_id)
                pct = 70 + int(((idx + 1) / max(1, len(selected_frames))) * 25)
                update_job_progress(
                    job_id, pct,
                    "Step 3/3: AI Prompt Generator",
                    f"Đang tạo Prompt ({idx + 1}/{len(selected_frames)})...",
                )
                img_path = str(SCENES_DIR / sess_id / frame["filename"])
                p_res = generate_comfyui_prompt(image_path=img_path, style_preset=style_preset)
                prompts_out.append({
                    "frame": frame,
                    "asset_ref": {"source": "scenes", "session_id": sess_id, "filename": frame["filename"]},
                    "image_url": build_asset_url("scenes", sess_id, frame["filename"]),
                    "prompt": p_res,
                })

            steps.append({
                "step": "Step 3/3: AI Prompt Generator",
                "status": "completed",
                "count": len(prompts_out),
                "prompts": prompts_out,
            })
            save_partial_job_result(job_id, result)
            return result

        else:
            raise ValueError(f"Preset không tồn tại: {preset_id}")

    except JobCancelledError:
        save_partial_job_result(job_id, result)
        raise
    except Exception as exc:
        steps.append({"step": "error", "status": "failed", "error": str(exc)})
        save_partial_job_result(job_id, result)
        raise
