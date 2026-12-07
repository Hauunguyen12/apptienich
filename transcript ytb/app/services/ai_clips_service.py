import os
import re
import json
import time
import uuid
import zipfile
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional
import urllib.request
import urllib.error

from app.core.config import DOWNLOADS_DIR, UPLOADS_DIR, YT_DLP_PATH, SUBPROCESS_FLAGS
from app.core.hardware import get_video_encoder_args, run_ffmpeg_with_fallback
from app.services.modal_autocrop_service import process_autocrop_modal
from app.services.youtube_downloader_service import download_media_video, parse_time_to_seconds, format_seconds_to_hms

AI_CONFIG_FILE = Path(__file__).resolve().parent.parent / "core" / "ai_config.json"

def get_ai_config() -> Dict[str, Any]:
    """Retrieve saved Gemini API Key or environment defaults."""
    env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    config = {
        "api_key": env_key,
        "model": "gemini-2.5-flash",
        "has_key": bool(env_key)
    }
    if AI_CONFIG_FILE.exists():
        try:
            with open(AI_CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                saved_key = saved.get("api_key", "").strip()
                if saved_key:
                    config["api_key"] = saved_key
                    config["has_key"] = True
                if saved.get("model"):
                    config["model"] = saved.get("model")
        except Exception:
            pass
    return config

def save_ai_config(api_key: str, model: str = "gemini-2.5-flash") -> Dict[str, Any]:
    """Save Gemini API Key to local configuration."""
    clean_key = api_key.strip()
    AI_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "api_key": clean_key,
        "model": model.strip() or "gemini-2.5-flash",
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    with open(AI_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return {"success": True, "has_key": bool(clean_key), "model": data["model"]}

def call_gemini_api(prompt: str, api_key: str, model: str = "gemini-2.5-flash") -> str:
    """Call Google Gemini REST API directly with automatic model fallback."""
    models_to_try = [model, "gemini-2.5-flash", "gemini-flash-latest", "gemini-1.5-flash", "gemini-2.0-flash"]
    seen = set()
    candidate_models = [m for m in models_to_try if not (m in seen or seen.add(m))]
    
    last_err = None
    for m in candidate_models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={api_key}"
        headers = {"Content-Type": "application/json"}
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.4,
                "topP": 0.95,
                "maxOutputTokens": 2048
            }
        }
        req_data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=req_data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                res_body = json.loads(response.read().decode("utf-8"))
                candidates = res_body.get("candidates", [])
                if candidates:
                    text_parts = candidates[0].get("content", {}).get("parts", [])
                    return "".join(p.get("text", "") for p in text_parts)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 404:
                continue
            err_msg = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Lỗi Gemini API ({e.code}): {err_msg[:200]}")
        except Exception as e:
            last_err = e
            continue

    if last_err:
        raise RuntimeError(f"Lỗi kết nối Gemini API: {str(last_err)}")
    raise RuntimeError("Không nhận được phản hồi từ Gemini.")

def fallback_heuristic_clips(
    transcript_text: str = "",
    duration_mode: str = "auto",
    duration_sec: float = 60.0,
    custom_min_sec: Optional[int] = None,
    custom_max_sec: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Fallback viral clip extractor when no API key is provided or video has no speech:
    Divides video into natural segments based on timestamps or video timeline according to duration_mode.
    """
    clips = []
    lines = [l.strip() for l in transcript_text.splitlines() if l.strip()]

    # Target slice range based on duration_mode
    if duration_mode == "short":
        target_min, target_max = 15, 45
    elif duration_mode == "standard":
        target_min, target_max = 45, 90
    elif duration_mode == "long":
        target_min, target_max = 90, 180
    elif duration_mode == "custom":
        target_min = int(custom_min_sec) if custom_min_sec and int(custom_min_sec) > 0 else 30
        target_max = int(custom_max_sec) if custom_max_sec and int(custom_max_sec) >= target_min else target_min + 60
    else:  # auto / flexible: no hard 60s limit, expands naturally to fit content
        target_min, target_max = 30, 150

    # Try parsing [MM:SS] timestamps
    time_entries = []
    time_rx = re.compile(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]")
    for l in lines:
        m = time_rx.search(l)
        if m:
            t_str = m.group(1)
            sec = parse_time_to_seconds(t_str)
            text_content = time_rx.sub("", l).strip()
            time_entries.append((sec, t_str, text_content))

    if len(time_entries) >= 4:
        step = max(1, len(time_entries) // 4)
        for i in range(0, min(len(time_entries) - 2, step * 4), step):
            start_s, start_fmt, text_start = time_entries[i]
            end_idx = min(len(time_entries) - 1, i + max(2, step - 1))
            end_s, end_fmt, text_end = time_entries[end_idx]

            dur = end_s - start_s
            max_limit = max(float(duration_sec or 3600.0), start_s + target_max)
            if dur < target_min:
                end_s = min(start_s + target_min, max_limit)
                end_fmt = format_seconds_to_hms(end_s)
                dur = end_s - start_s
            elif dur > target_max:
                end_s = min(start_s + target_max, max_limit)
                end_fmt = format_seconds_to_hms(end_s)
                dur = end_s - start_s

            clips.append({
                "title": f"Đoạn nổi bật #{len(clips)+1}: {text_start[:40]}...",
                "start_time": start_fmt,
                "end_time": end_fmt,
                "duration_sec": int(dur),
                "hook": f"Bắt đầu với: '{text_start[:60]}'",
                "summary": f"Nội dung cao trào từ {start_fmt} đến {end_fmt}",
                "viral_score": 85 + (len(clips) * 3) % 12
            })
            if len(clips) >= 5:
                break

    if not clips:
        # Generate smart timeline slices based on video duration and requested mode
        dur_total = max(15.0, float(duration_sec or 60.0))
        if dur_total <= target_min:
            clips = [
                {
                    "title": "Clip trọn vẹn toàn bộ ý",
                    "start_time": "00:00",
                    "end_time": format_seconds_to_hms(dur_total),
                    "duration_sec": int(dur_total),
                    "hook": "Khoảnh khắc chính của video",
                    "summary": "Toàn bộ diễn biến nổi bật",
                    "viral_score": 92
                }
            ]
        else:
            slice_dur = min(float(target_max), max(float(target_min), dur_total / 3.0))
            times = [
                (0.0, min(slice_dur, dur_total), "Mở đầu & Nêu vấn đề (Hook)", "Mở đầu video gây tò mò cho người xem", 94),
                (slice_dur * 0.8, min(slice_dur * 1.8, dur_total), "Nội dung trọng tâm nhiều thông tin", "Khoảnh khắc chia sẻ chi tiết và cuốn hút nhất", 91),
            ]
            if dur_total > slice_dur * 1.8:
                times.append((slice_dur * 1.6, min(slice_dur * 2.6, dur_total), "Đúc kết giá trị / Bài học sâu sắc", "Phần kết luận mang lại giá trị cao", 88))

            for s_sec, e_sec, title, hook, score in times:
                clips.append({
                    "title": title,
                    "start_time": format_seconds_to_hms(s_sec),
                    "end_time": format_seconds_to_hms(e_sec),
                    "duration_sec": int(e_sec - s_sec),
                    "hook": hook,
                    "summary": f"Trích đoạn từ {format_seconds_to_hms(s_sec)} đến {format_seconds_to_hms(e_sec)}",
                    "viral_score": score
                })

    return clips

def suggest_viral_clips(
    transcript_text: str,
    duration_mode: str = "auto",
    duration_sec: Optional[float] = None,
    custom_min_sec: Optional[int] = None,
    custom_max_sec: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Use Gemini AI (or heuristic fallback) to analyze the transcript and return
    the top 3-6 viral clip candidates with flexible timestamps based on user preference.
    """
    config = get_ai_config()
    api_key = config.get("api_key", "").strip()

    if not api_key:
        return fallback_heuristic_clips(
            transcript_text,
            duration_mode=duration_mode,
            duration_sec=duration_sec or 600.0,
            custom_min_sec=custom_min_sec,
            custom_max_sec=custom_max_sec
        )

    if duration_mode == "short":
        duration_instruction = """
3. THỜI LƯỢNG MONG MUỐN: Ngắn gọn, súc tích (từ 15 giây đến 45 giây). Ưu tiên các câu nói châm ngôn, hook nhanh, punchline bất ngờ.
"""
    elif duration_mode == "standard":
        duration_instruction = """
3. THỜI LƯỢNG MONG MUỐN: Tiêu chuẩn Shorts/Reels (từ 45 giây đến 90 giây). Cân bằng giữa hook mở đầu và nội dung chia sẻ.
"""
    elif duration_mode == "long":
        duration_instruction = """
3. THỜI LƯỢNG MONG MUỐN: Chuyên sâu, nhiều thông tin giá trị (từ 90 giây đến 3 phút / 180s hoặc dài hơn). Giữ trọn vẹn các câu chuyện, dẫn chứng thực tế, phân tích nguyên nhân - kết quả mà không sợ dài.
"""
    elif duration_mode == "custom":
        min_s = int(custom_min_sec) if custom_min_sec and int(custom_min_sec) > 0 else 30
        max_s = int(custom_max_sec) if custom_max_sec and int(custom_max_sec) >= min_s else min_s + 60
        duration_instruction = f"""
3. THỜI LƯỢNG MONG MUỐN: TÙY CHỈNH THEO YÊU CẦU CỦA NGƯỜI DÙNG (Từ {min_s} giây đến {max_s} giây).
- Các phân đoạn phải có thời lượng nằm trong khoảng {min_s}s - {max_s}s.
- Nếu đoạn có nhiều thông tin, luận điểm phức tạp, hãy lấy đủ thời gian để nói trọn vẹn ý, không ngắt cụt câu nói giữa chừng.
"""
    else:  # "auto" or flexible
        duration_instruction = """
3. THỜI LƯỢNG MONG MUỐN: HOÀN TOÀN LINH HOẠT THEO TÍNH TRỌN VẸN CỦA NỘI DUNG (DÀI BAO NHIÊU CŨNG ĐƯỢC).
- TUYỆT ĐỐI KHÔNG ép cứng 60s.
- Nếu một ý kiến/câu nói hay chỉ cần 20s thì cắt 20s.
- Nếu đoạn đó chứa nhiều thông tin giá trị, bài học, case study, dẫn chứng cần 90s, 2 phút hay 3 phút để nói hết ý thì PHẢI CẮT TRỌN VẸN đến khi người nói kết thúc ý đó.
- Tiêu chí tối thượng: KHÔNG BAO GIỜ cắt cụt câu nói hay bỏ lửng câu chuyện giữa chừng.
"""

    prompt = f"""
Bạn là chuyên gia biên tập video viral hàng đầu (tương tự thuật toán của Opus Clip, Klap, Dumme).
Nhiệm vụ của bạn: Đọc toàn bộ kịch bản phụ đề kèm mốc thời gian dưới đây và tìm ra từ 3 đến 6 đoạn ngắn hay nhất, cuốn hút nhất để cắt thành clip (TikTok, YouTube Shorts, Facebook Reels, Video chia sẻ kiến thức).

Tiêu chí chọn đoạn viral:
1. Có "Hook" ấn tượng trong 3 giây đầu tiên (câu nói gây sốc, câu hỏi mở, nghịch lý, lời khuyên bất ngờ).
2. Nội dung trọn vẹn ý nghĩa, có diễn biến và bài học/kết luận rõ ràng.
{duration_instruction}
4. Trả về đúng mốc thời gian start_time và end_time xuất hiện trong kịch bản (định dạng MM:SS hoặc HH:MM:SS).

Kịch bản video:
\"\"\"
{transcript_text[:14000]}
\"\"\"

BẮT BUỘC TRẢ VỀ DUY NHẤT một mảng JSON (không có chữ giải thích ngoài JSON), cấu trúc từng phần tử như sau:
[
  {{
    "title": "Tiêu đề giật tít tiếng Việt cho clip (dưới 10 từ)",
    "start_time": "01:25",
    "end_time": "02:10",
    "duration_sec": 45,
    "hook": "Câu nói mở đầu cuốn hút người xem",
    "summary": "Tóm tắt ngắn gọn 1 câu về giá trị của đoạn này",
    "viral_score": 94
  }}
]
"""
    raw_response = call_gemini_api(prompt, api_key=api_key, model=config.get("model", "gemini-1.5-flash"))
    
    # Clean JSON markdown fences
    clean_json = raw_response.strip()
    if clean_json.startswith("```json"):
        clean_json = clean_json[7:]
    elif clean_json.startswith("```"):
        clean_json = clean_json[3:]
    if clean_json.endswith("```"):
        clean_json = clean_json[:-3]
    clean_json = clean_json.strip()

    try:
        clips = json.loads(clean_json)
        if isinstance(clips, list) and len(clips) > 0:
            return clips
    except Exception:
        pass

    # If parsing failed, fallback
    return fallback_heuristic_clips(
        transcript_text,
        duration_mode=duration_mode,
        duration_sec=duration_sec or 600.0,
        custom_min_sec=custom_min_sec,
        custom_max_sec=custom_max_sec
    )

def cut_local_video_segment(
    video_path: str,
    start_time: str,
    end_time: str,
    output_path: str
) -> bool:
    """
    Cut video segment locally using FFmpeg stream copy (-c copy) in ~0.3 seconds without re-encoding.
    Gracefully fallbacks to ultrafast re-encoding if stream copy fails on unusual keyframe layouts.
    """
    cmd_fast = [
        "ffmpeg", "-y",
        "-ss", str(start_time),
        "-to", str(end_time),
        "-i", str(video_path),
        "-c", "copy",
        "-avoid_negative_ts", "make_zero",
        str(output_path)
    ]
    try:
        proc = subprocess.run(cmd_fast, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25, creationflags=SUBPROCESS_FLAGS)
        if proc.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
            return True
    except Exception:
        pass

    # Fallback to re-encoding (NVENC GPU with libx264 CPU fallback) if stream copy failed on unusual codecs
    base_args = [
        "ffmpeg", "-y",
        "-ss", str(start_time),
        "-to", str(end_time),
        "-i", str(video_path),
    ]
    tail_args = [
        "-c:a", "aac", "-b:a", "192k",
        "-avoid_negative_ts", "make_zero",
        str(output_path)
    ]
    cmd_gpu = base_args + get_video_encoder_args(prefer_gpu=True) + tail_args
    cmd_cpu = base_args + get_video_encoder_args(prefer_gpu=False) + tail_args
    try:
        proc2 = run_ffmpeg_with_fallback(cmd_gpu, cmd_cpu, timeout=60)
        return proc2.returncode == 0 and os.path.exists(output_path) and os.path.getsize(output_path) > 1000
    except Exception:
        return False

def generate_viral_clip_pipeline(
    start_time: str,
    end_time: str,
    clip_title: str = "Shorts Clip",
    video_path: Optional[str] = None,
    video_url: Optional[str] = None,
    ratio: str = "9:16",
    quality: str = "balanced",
    autocrop: bool = True,
    layout_mode: str = "autocrop"
) -> Dict[str, Any]:
    """
    Complete end-to-end clip generation pipeline:
    1. Fast Cut: Stream copy in <0.3s.
    2. Layout / Crop:
       - 'autocrop': AutoCrop 9:16 (Modal Cloud GPU face tracking)
       - 'raw': Keep original aspect ratio.
    3. Saves final MP4.
    """
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"ai_short_{timestamp_str}_{rand_suffix}"
    session_dir = DOWNLOADS_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    meta_path = session_dir / "meta.json"

    safe_title = re.sub(r'[^a-zA-Z0-9_\- ]', '_', clip_title)[:40].strip() or "Clip"
    safe_title = re.sub(r'\s+', '_', safe_title)
    raw_cut_filename = f"raw_{safe_title}_{session_id}.mp4"
    raw_cut_path = session_dir / raw_cut_filename

    t0 = time.time()
    effective_start = start_time
    effective_end = end_time

    # Step 1: Fast cut segment
    if video_path and os.path.exists(video_path):
        cut_success = cut_local_video_segment(video_path, effective_start, effective_end, str(raw_cut_path))
        if not cut_success:
            raise RuntimeError("Không thể cắt đoạn video bằng FFmpeg. Hãy kiểm tra mốc thời gian.")
    elif video_url and video_url.strip():
        dl_res = download_media_video(
            url=video_url.strip(),
            quality="1080",
            format_type="video",
            start_time=effective_start,
            end_time=effective_end,
            cut_mode="fast"
        )
        src_path = DOWNLOADS_DIR / dl_res["session_id"] / dl_res["filename"]
        if src_path.exists():
            import shutil
            shutil.copy(src_path, raw_cut_path)
        else:
            raise RuntimeError("Không thể tải đoạn video theo mốc thời gian từ URL.")
    else:
        raise ValueError("Cần cung cấp file video gốc hoặc URL video hợp lệ.")

    # Determine effective layout mode
    eff_layout = layout_mode
    if eff_layout not in ("autocrop", "raw"):
        eff_layout = "autocrop" if autocrop else "raw"

    dest_path = raw_cut_path
    out_filename = raw_cut_filename
    quality_label = "Clip gốc 16:9"
    final_ratio = "16:9"

    # Step 2: Modal AutoCrop if requested
    if eff_layout == "autocrop":
        crop_res = process_autocrop_modal(
            video_path=str(raw_cut_path),
            ratio=ratio,
            quality=quality,
            plan_only=False
        )
        temp_crop_dir = DOWNLOADS_DIR / crop_res["session_id"]
        final_filename = crop_res["filename"]
        final_path = temp_crop_dir / final_filename

        out_filename = f"{safe_title}_{ratio.replace(':', 'x')}_{session_id}.mp4"
        cropped_dest = session_dir / out_filename
        if final_path.exists():
            import shutil
            shutil.move(final_path, cropped_dest)
            shutil.rmtree(temp_crop_dir, ignore_errors=True)
            dest_path = cropped_dest
            quality_label = f"AI AutoCrop ({ratio})"
            final_ratio = ratio
            if raw_cut_path.exists():
                try:
                    raw_cut_path.unlink()
                except Exception:
                    pass

    elapsed = round(time.time() - t0, 2)
    file_size_mb = round(dest_path.stat().st_size / (1024 * 1024), 2)

    result = {
        "success": True,
        "session_id": session_id,
        "title": clip_title,
        "filename": out_filename,
        "file_url": f"/downloads/{session_id}/{out_filename}",
        "file_size_mb": file_size_mb,
        "format_type": "video",
        "quality": quality_label,
        "platform_label": "Short 9:16" if final_ratio == "9:16" else "Clip 16:9",
        "is_trimmed": True,
        "trim_range": f"{effective_start} → {effective_end}",
        "elapsed_seconds": elapsed,
        "ratio": final_ratio,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    return result

def batch_generate_viral_clips(
    clips: List[Dict[str, Any]],
    video_path: Optional[str] = None,
    video_url: Optional[str] = None,
    default_ratio: str = "9:16",
    quality: str = "balanced",
    autocrop: bool = False,
    layout_mode: str = "autocrop"
) -> Dict[str, Any]:
    """
    Process multiple viral clips in batch, package into a single ZIP file,
    and return individual and batch download links.
    """
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    batch_session_id = f"batch_shorts_{timestamp_str}_{rand_suffix}"
    batch_dir = DOWNLOADS_DIR / batch_session_id
    batch_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    generated_clips = []

    resolved_video_path = video_path
    if not resolved_video_path and video_url and video_url.strip():
        dl_res = download_media_video(url=video_url.strip(), quality="1080", format_type="video")
        resolved_video_path = str(DOWNLOADS_DIR / dl_res["session_id"] / dl_res["filename"])

    if not resolved_video_path or not os.path.exists(resolved_video_path):
        raise ValueError("Không tìm thấy file video nguồn để thực hiện cắt hàng loạt.")

    eff_layout = layout_mode
    if eff_layout not in ("autocrop", "raw"):
        eff_layout = "autocrop" if autocrop else "raw"

    # Phase 1: Fast cut all segments locally via stream copy (~0.2s per clip)
    cut_tasks = []
    for idx, c in enumerate(clips):
        start_time = c.get("start_time", "00:00")
        end_time = c.get("end_time", "00:45")
        clip_title = c.get("title", f"Clip_{idx+1}")
        ratio = c.get("ratio", default_ratio)
        safe_title = re.sub(r'[^a-zA-Z0-9_\- ]', '_', clip_title)[:35].strip() or f"clip_{idx+1}"
        safe_title = re.sub(r'\s+', '_', safe_title)

        raw_cut_name = f"Clip_{idx+1:02d}_{safe_title}.mp4"
        raw_cut_path = batch_dir / raw_cut_name

        cut_ok = cut_local_video_segment(resolved_video_path, start_time, end_time, str(raw_cut_path))
        if cut_ok:
            cut_tasks.append({
                "idx": idx,
                "clip_title": clip_title,
                "safe_title": safe_title,
                "start_time": start_time,
                "end_time": end_time,
                "ratio": ratio,
                "raw_cut_path": raw_cut_path,
                "raw_cut_name": raw_cut_name,
                "viral_score": c.get("viral_score", 90),
                "hook": c.get("hook", ""),
                "summary": c.get("summary", "")
            })

    if not cut_tasks:
        raise RuntimeError("Không thể cắt được phân đoạn nào. Vui lòng kiểm tra lại mốc thời gian.")

    # Phase 2: Layout Processing (Modal AutoCrop OR Raw)
    if eff_layout == "autocrop":
        from concurrent.futures import ThreadPoolExecutor

        def process_single_crop(task):
            raw_path = task["raw_cut_path"]
            try:
                crop_res = process_autocrop_modal(
                    video_path=str(raw_path),
                    ratio=task["ratio"],
                    quality=quality,
                    plan_only=False
                )
                temp_crop_dir = DOWNLOADS_DIR / crop_res["session_id"]
                crop_out = temp_crop_dir / crop_res["filename"]
                if crop_out.exists():
                    cropped_name = f"Clip_{task['idx']+1:02d}_{task['safe_title']}_{task['ratio'].replace(':', 'x')}.mp4"
                    cropped_path = batch_dir / cropped_name
                    import shutil
                    shutil.move(crop_out, cropped_path)
                    shutil.rmtree(temp_crop_dir, ignore_errors=True)
                    if raw_path.exists():
                        try:
                            raw_path.unlink()
                        except Exception:
                            pass
                    return {
                        "index": task["idx"] + 1,
                        "title": task["clip_title"],
                        "filename": cropped_name,
                        "file_path": cropped_path,
                        "start_time": task["start_time"],
                        "end_time": task["end_time"],
                        "ratio": task["ratio"],
                        "platform_label": f"Short #{task['idx']+1} (9:16)",
                        "task": task
                    }
            except Exception as ex:
                print(f"Lỗi crop song song clip #{task['idx']+1}: {ex}")

            return {
                "index": task["idx"] + 1,
                "title": task["clip_title"],
                "filename": task["raw_cut_name"],
                "file_path": task["raw_cut_path"],
                "start_time": task["start_time"],
                "end_time": task["end_time"],
                "ratio": "16:9",
                "platform_label": f"Clip #{task['idx']+1} (16:9)",
                "task": task
            }

        max_workers = min(4, len(cut_tasks))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(process_single_crop, task) for task in cut_tasks]
            processed_results = [f.result() for f in futures]
            processed_results.sort(key=lambda x: x["index"])

    else:
        # Raw 16:9
        processed_results = [
            {
                "index": task["idx"] + 1,
                "title": task["clip_title"],
                "filename": task["raw_cut_name"],
                "file_path": task["raw_cut_path"],
                "start_time": task["start_time"],
                "end_time": task["end_time"],
                "ratio": "16:9",
                "platform_label": f"Clip #{task['idx']+1} (16:9)",
                "task": task
            }
            for task in cut_tasks
        ]

    for item in processed_results:
        f_path = item["file_path"]
        f_size_mb = round(f_path.stat().st_size / (1024 * 1024), 2) if f_path.exists() else 0.0
        task_data = item.get("task", {})
        generated_clips.append({
            "index": item["index"],
            "title": item["title"],
            "filename": item["filename"],
            "file_url": f"/downloads/{batch_session_id}/{item['filename']}",
            "file_size_mb": f_size_mb,
            "start_time": item["start_time"],
            "end_time": item["end_time"],
            "ratio": item["ratio"],
            "platform_label": item.get("platform_label", f"Short #{item['index']} (9:16)"),
            "viral_score": task_data.get("viral_score", 90),
            "hook": task_data.get("hook", ""),
            "summary": task_data.get("summary", "")
        })

    if not generated_clips:
        raise RuntimeError("Không thể cắt được phân đoạn nào. Vui lòng kiểm tra lại mốc thời gian.")

    # Phase 3: Create ZIP archive containing all batch clips
    zip_filename = f"batch_shorts_{timestamp_str}.zip"
    zip_path = batch_dir / zip_filename
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for c in generated_clips:
            clip_file = batch_dir / c["filename"]
            if clip_file.exists():
                zf.write(clip_file, arcname=c["filename"])

    zip_size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2) if zip_path.exists() else 0.0
    elapsed = round(time.time() - t0, 2)

    meta_result = {
        "success": True,
        "session_id": batch_session_id,
        "batch": True,
        "total_clips": len(generated_clips),
        "filename": zip_filename,
        "file_url": f"/downloads/{batch_session_id}/{zip_filename}",
        "file_size_mb": zip_size_mb,
        "zip_url": f"/downloads/{batch_session_id}/{zip_filename}",
        "zip_filename": zip_filename,
        "format_type": "archive",
        "quality": f"Batch Shorts ({len(generated_clips)} clips) - {eff_layout.upper()}",
        "layout_mode": eff_layout,
        "is_trimmed": True,
        "trim_range": f"{len(generated_clips)} clips",
        "elapsed_seconds": elapsed,
        "clips": generated_clips,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    with open(batch_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta_result, f, ensure_ascii=False, indent=2)

    return meta_result
