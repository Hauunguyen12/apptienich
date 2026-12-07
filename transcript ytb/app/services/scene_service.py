import os
import re
import json
import uuid
import zipfile
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional
from app.core.config import SCENES_DIR, SUBPROCESS_FLAGS

def format_timestamp(seconds: float) -> str:
    """Format seconds into HH:MM:SS or MM:SS."""
    seconds = max(0.0, seconds)
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"

def format_timestamp_ms(seconds: float) -> str:
    """Format seconds into HH:MM:SS.mmm or MM:SS.mmm for frame-level precision."""
    seconds = max(0.0, float(seconds))
    total_ms = int(round(seconds * 1000))
    ms = total_ms % 1000
    total_secs = total_ms // 1000
    hrs = total_secs // 3600
    mins = (total_secs % 3600) // 60
    secs = total_secs % 60
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}.{ms:03d}"
    return f"{mins:02d}:{secs:02d}.{ms:03d}"

def parse_timestamp_to_sec(ts_str: Optional[str], duration: float = 0.0) -> Optional[float]:
    """Parse flexible timestamp strings ('12.5', '01:23.4', '01:02:03', 'start', 'middle', 'end')."""
    if ts_str is None:
        return None
    raw = str(ts_str).strip().lower()
    if not raw:
        return None
    if raw in ("start", "first", "dau", "đầu"):
        return 0.0
    if raw in ("mid", "middle", "giua", "giữa"):
        return round(duration / 2.0, 3) if duration > 0 else 0.0
    if raw in ("end", "last", "cuoi", "cuối"):
        return -1.0  # Sentinel for exact last frame

    raw = raw.rstrip("s").strip()
    if ":" in raw:
        parts = raw.split(":")
        try:
            if len(parts) == 2:
                return max(0.0, int(parts[0]) * 60 + float(parts[1]))
            elif len(parts) == 3:
                return max(0.0, int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
        except ValueError:
            return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None

def _normalize_image_format(image_format: str) -> tuple:
    """Return normalized (extension, ffmpeg_quality_args)."""
    fmt = (image_format or "jpg").strip().lower()
    if fmt == "png":
        return "png", []
    return "jpg", ["-q:v", "2"]

def _extract_last_frame_file(video_path: str, out_path: str, duration: float, fps: float, quality_args: List[str]) -> float:
    """Extract the exact last frame of a video reliably using -sseof + -update 1 with fallbacks."""
    seek_back = min(2.0, max(0.5, duration)) if duration > 0 else 2.0
    cmd = [
        "ffmpeg", "-y",
        "-sseof", f"-{seek_back:.2f}",
        "-i", video_path,
        "-update", "1",
        *quality_args,
        out_path
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)

    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        fallback_t = max(0.0, duration - (1.0 / max(1.0, fps)) - 0.05) if duration > 0 else 0.0
        cmd_fb = [
            "ffmpeg", "-y",
            "-ss", f"{fallback_t:.3f}",
            "-i", video_path,
            "-vframes", "1",
            *quality_args,
            out_path
        ]
        subprocess.run(cmd_fb, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)

    if duration > 0:
        frame_dur = 1.0 / max(1.0, fps or 24.0)
        return round(max(0.0, duration - frame_dur), 3)
    return 0.0

def get_video_info(video_path: str) -> Dict[str, Any]:
    """Retrieve video metadata using ffprobe."""
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size,bit_rate:stream=width,height,codec_name,r_frame_rate",
            "-of", "json",
            video_path
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
        if res.returncode == 0:
            data = json.loads(res.stdout)
            format_info = data.get("format", {})
            duration = float(format_info.get("duration", 0.0))
            size_bytes = int(format_info.get("size", 0)) if format_info.get("size") else os.path.getsize(video_path)
            
            width, height, codec, fps = 0, 0, "unknown", 24.0
            for s in data.get("streams", []):
                if s.get("width") and s.get("height"):
                    width = int(s["width"])
                    height = int(s["height"])
                    codec = s.get("codec_name", "unknown")
                    fps_str = s.get("r_frame_rate", "24/1")
                    if "/" in fps_str:
                        num, den = fps_str.split("/")
                        fps = round(float(num) / float(den), 2) if float(den) != 0 else 24.0
                    else:
                        fps = float(fps_str)
                    break
            
            return {
                "duration": duration,
                "duration_formatted": format_timestamp(duration),
                "width": width,
                "height": height,
                "resolution": f"{width}x{height}" if width else "Unknown",
                "codec": codec,
                "fps": fps,
                "size_mb": round(size_bytes / (1024 * 1024), 2)
            }
    except Exception as e:
        print(f"Error reading video info: {e}")
    
    return {
        "duration": 0.0,
        "duration_formatted": "00:00",
        "width": 0,
        "height": 0,
        "resolution": "Unknown",
        "codec": "unknown",
        "fps": 24.0,
        "size_mb": round(os.path.getsize(video_path) / (1024 * 1024), 2) if os.path.exists(video_path) else 0.0
    }

def extract_scenes(
    video_path: str,
    output_dir: Optional[str] = None,
    mode: str = "smart_scene",
    threshold: float = 0.28,
    interval: float = 2.0,
    count: int = 15,
    session_id: Optional[str] = None,
    image_format: str = "jpg",
    fps: float = 2.0,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    timestamps: Optional[str] = None,
    include_middle: bool = False,
    max_frames: int = 120
) -> Dict[str, Any]:
    """
    Extract scenes or image frames from a video with robust fallbacks.
    Supported modes:
      - smart_scene: Scene change detection
      - first_last: Exact first frame & exact last frame (optionally middle frame)
      - frames_fps: Extract frame sequence at specified FPS (or all frames if fps <= 0) within optional time range
      - timestamps: Extract exact frames at comma/newline-separated timestamps
      - interval: Fixed interval in seconds
      - count: Fixed N evenly spaced frames
      - keyframe: Native I-frames
    """
    if not output_dir:
        output_dir = str(SCENES_DIR)
        
    if not session_id:
        session_id = uuid.uuid4().hex[:10]
    
    session_folder = os.path.join(output_dir, session_id)
    os.makedirs(session_folder, exist_ok=True)
    
    info = get_video_info(video_path)
    duration = info.get("duration", 0.0)
    video_fps = info.get("fps", 24.0)
    ext, quality_args = _normalize_image_format(image_format)
    
    scenes: List[Dict[str, Any]] = []
    truncated = False

    if mode == "first_last":
        idx = 1
        # 1. Exact First Frame (frame index 0)
        first_fname = f"frame_0001_dau.{ext}"
        first_path = os.path.join(session_folder, first_fname)
        cmd_first = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-vf", "select=eq(n\\,0)",
            "-vframes", "1",
            *quality_args,
            first_path
        ]
        subprocess.run(cmd_first, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
        if os.path.exists(first_path) and os.path.getsize(first_path) > 0:
            scenes.append({
                "id": idx,
                "filename": first_fname,
                "url": f"/scenes/{session_id}/{first_fname}",
                "timestamp_sec": 0.0,
                "timestamp": format_timestamp_ms(0.0),
                "label": "Frame Đầu",
                "type": "first_frame"
            })
            idx += 1

        # 2. Optional Middle Frame
        if include_middle and duration > 0.2:
            mid_t = round(duration / 2.0, 3)
            mid_fname = f"frame_{idx:04d}_giua.{ext}"
            mid_path = os.path.join(session_folder, mid_fname)
            cmd_mid = [
                "ffmpeg", "-y",
                "-ss", f"{mid_t:.3f}",
                "-i", video_path,
                "-vframes", "1",
                *quality_args,
                mid_path
            ]
            subprocess.run(cmd_mid, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
            if os.path.exists(mid_path) and os.path.getsize(mid_path) > 0:
                scenes.append({
                    "id": idx,
                    "filename": mid_fname,
                    "url": f"/scenes/{session_id}/{mid_fname}",
                    "timestamp_sec": mid_t,
                    "timestamp": format_timestamp_ms(mid_t),
                    "label": "Frame Giữa",
                    "type": "middle_frame"
                })
                idx += 1

        # 3. Exact Last Frame
        last_fname = f"frame_{idx:04d}_cuoi.{ext}"
        last_path = os.path.join(session_folder, last_fname)
        last_t = _extract_last_frame_file(video_path, last_path, duration, video_fps, quality_args)
        if os.path.exists(last_path) and os.path.getsize(last_path) > 0:
            scenes.append({
                "id": idx,
                "filename": last_fname,
                "url": f"/scenes/{session_id}/{last_fname}",
                "timestamp_sec": last_t,
                "timestamp": format_timestamp_ms(last_t),
                "label": "Frame Cuối",
                "type": "last_frame"
            })

    elif mode == "frames_fps":
        safe_max = max(1, min(300, int(max_frames)))
        start_sec = parse_timestamp_to_sec(start_time, duration)
        end_sec = parse_timestamp_to_sec(end_time, duration)
        if start_sec is not None and start_sec < 0:
            start_sec = 0.0
        if end_sec is not None and end_sec < 0:
            end_sec = duration if duration > 0 else None

        start_offset = start_sec if start_sec is not None else 0.0
        out_pattern = os.path.join(session_folder, f"frame_%04d.{ext}")

        cmd = ["ffmpeg", "-y", "-threads", "0"]
        if start_sec is not None and start_sec > 0:
            cmd.extend(["-ss", f"{start_sec:.3f}"])
        cmd.extend(["-i", video_path])
        if end_sec is not None and end_sec > start_offset:
            cmd.extend(["-t", f"{(end_sec - start_offset):.3f}"])

        target_fps = float(fps) if fps is not None else 2.0
        if target_fps > 0:
            vf_filter = f"fps={target_fps},showinfo"
        else:
            # Native / all frames in range
            vf_filter = "showinfo"

        cmd.extend([
            "-vf", vf_filter,
            "-fps_mode", "vfr",
            "-frames:v", str(safe_max + 1),
            *quality_args,
            out_pattern
        ])
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)

        pts_times = []
        for line in proc.stderr.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9.]+)", line)
                if m:
                    pts_times.append(float(m.group(1)))

        files = sorted([f for f in os.listdir(session_folder) if f.startswith("frame_") and f.endswith(f".{ext}")])
        if len(files) > safe_max:
            truncated = True
            extra_file = os.path.join(session_folder, files[-1])
            if os.path.exists(extra_file):
                os.remove(extra_file)
            files = files[:safe_max]

        eff_fps = target_fps if target_fps > 0 else max(1.0, video_fps)
        for idx, fname in enumerate(files):
            rel_t = pts_times[idx] if idx < len(pts_times) else round(idx / eff_fps, 3)
            t_sec = round(start_offset + rel_t, 3)
            scenes.append({
                "id": idx + 1,
                "filename": fname,
                "url": f"/scenes/{session_id}/{fname}",
                "timestamp_sec": t_sec,
                "timestamp": format_timestamp_ms(t_sec),
                "label": f"Frame #{idx + 1}",
                "type": "frame_fps"
            })

    elif mode == "timestamps":
        raw_tokens = re.split(r"[,;\n]+", timestamps or "")
        tokens = [t.strip() for t in raw_tokens if t.strip()]
        if not tokens:
            tokens = ["0", "end"]

        for idx, tok in enumerate(tokens[:100], start=1):
            parsed = parse_timestamp_to_sec(tok, duration)
            if parsed is None:
                continue
            fname = f"frame_{idx:04d}.{ext}"
            out_path = os.path.join(session_folder, fname)
            if parsed < 0:
                t_sec = _extract_last_frame_file(video_path, out_path, duration, video_fps, quality_args)
                lbl = "Frame Cuối"
            else:
                t_sec = round(min(parsed, duration) if duration > 0 else parsed, 3)
                cmd_ts = [
                    "ffmpeg", "-y",
                    "-ss", f"{t_sec:.3f}",
                    "-i", video_path,
                    "-vframes", "1",
                    *quality_args,
                    out_path
                ]
                subprocess.run(cmd_ts, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
                lbl = "Frame Đầu" if t_sec == 0 else f"Mốc #{idx}"

            if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                scenes.append({
                    "id": len(scenes) + 1,
                    "filename": fname,
                    "url": f"/scenes/{session_id}/{fname}",
                    "timestamp_sec": t_sec,
                    "timestamp": format_timestamp_ms(t_sec),
                    "label": lbl,
                    "type": "timestamp_frame"
                })

    elif mode == "interval":
        interval = max(0.2, float(interval))
        fps_val = f"1/{interval}" if interval >= 1 else f"{round(1/interval, 3)}"
        out_pattern = os.path.join(session_folder, f"scene_%04d.{ext}")
        cmd = [
            "ffmpeg", "-y",
            "-threads", "0",
            "-i", video_path,
            "-vf", f"fps={fps_val}",
            "-fps_mode", "vfr",
            *quality_args,
            out_pattern
        ]
        subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
        
        files = sorted([f for f in os.listdir(session_folder) if f.startswith("scene_") and f.endswith(f".{ext}")])
        for idx, fname in enumerate(files):
            t_sec = round(idx * interval, 2)
            if duration > 0 and t_sec > duration:
                t_sec = duration
            scenes.append({
                "id": idx + 1,
                "filename": fname,
                "url": f"/scenes/{session_id}/{fname}",
                "timestamp_sec": t_sec,
                "timestamp": format_timestamp_ms(t_sec) if interval < 1.0 else format_timestamp(t_sec),
                "type": "interval"
            })

    elif mode == "count":
        target_count = max(2, min(200, int(count)))
        if duration <= 0:
            duration = 10.0
            
        step = duration / (target_count + 1)
        for i in range(1, target_count + 1):
            t_sec = round(i * step, 2)
            fname = f"scene_{i:04d}.{ext}"
            out_path = os.path.join(session_folder, fname)
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(t_sec),
                "-i", video_path,
                "-vframes", "1",
                *quality_args,
                out_path
            ]
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
            if os.path.exists(out_path):
                scenes.append({
                    "id": i,
                    "filename": fname,
                    "url": f"/scenes/{session_id}/{fname}",
                    "timestamp_sec": t_sec,
                    "timestamp": format_timestamp(t_sec),
                    "type": "fixed_count"
                })

    elif mode == "keyframe":
        out_pattern = os.path.join(session_folder, f"scene_%04d.{ext}")
        cmd = [
            "ffmpeg", "-y",
            "-threads", "0",
            "-i", video_path,
            "-vf", "select='eq(pict_type\\,I)',showinfo",
            "-fps_mode", "vfr",
            *quality_args,
            out_pattern
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
        
        pts_times = []
        for line in proc.stderr.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9.]+)", line)
                if m:
                    pts_times.append(float(m.group(1)))
                    
        files = sorted([f for f in os.listdir(session_folder) if f.startswith("scene_") and f.endswith(f".{ext}")])
        for idx, fname in enumerate(files):
            t_sec = pts_times[idx] if idx < len(pts_times) else round(idx * (duration / max(1, len(files))), 2)
            scenes.append({
                "id": idx + 1,
                "filename": fname,
                "url": f"/scenes/{session_id}/{fname}",
                "timestamp_sec": round(t_sec, 2),
                "timestamp": format_timestamp(t_sec),
                "type": "keyframe"
            })

    else:
        # Default: smart_scene
        th = float(threshold)
        th = max(0.1, min(0.9, th))
        out_pattern = os.path.join(session_folder, f"scene_%04d.{ext}")
        cmd = [
            "ffmpeg", "-y",
            "-threads", "0",
            "-i", video_path,
            "-vf", f"select='gt(scene\\,{th})',showinfo",
            "-fps_mode", "vfr",
            *quality_args,
            out_pattern
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
        
        pts_times = []
        for line in proc.stderr.splitlines():
            if "pts_time:" in line:
                m = re.search(r"pts_time:([0-9.]+)", line)
                if m:
                    pts_times.append(float(m.group(1)))
                    
        files = sorted([f for f in os.listdir(session_folder) if f.startswith("scene_") and f.endswith(f".{ext}")])
        
        if len(files) == 0:
            fallback_interval = 2.0 if duration <= 30 else (5.0 if duration <= 120 else 10.0)
            fps_val = f"1/{fallback_interval}"
            cmd_fallback = [
                "ffmpeg", "-y",
                "-threads", "0",
                "-i", video_path,
                "-vf", f"fps={fps_val}",
                "-fps_mode", "vfr",
                *quality_args,
                out_pattern
            ]
            subprocess.run(cmd_fallback, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore", creationflags=SUBPROCESS_FLAGS)
            files = sorted([f for f in os.listdir(session_folder) if f.startswith("scene_") and f.endswith(f".{ext}")])
            for idx, fname in enumerate(files):
                t_sec = round(idx * fallback_interval, 2)
                scenes.append({
                    "id": idx + 1,
                    "filename": fname,
                    "url": f"/scenes/{session_id}/{fname}",
                    "timestamp_sec": t_sec,
                    "timestamp": format_timestamp(t_sec),
                    "type": "smart_fallback"
                })
        else:
            for idx, fname in enumerate(files):
                t_sec = pts_times[idx] if idx < len(pts_times) else round(idx * 2.0, 2)
                scenes.append({
                    "id": idx + 1,
                    "filename": fname,
                    "url": f"/scenes/{session_id}/{fname}",
                    "timestamp_sec": round(t_sec, 2),
                    "timestamp": format_timestamp(t_sec),
                    "type": "scene_cut"
                })

    return {
        "session_id": session_id,
        "video_info": info,
        "total_scenes": len(scenes),
        "truncated": truncated,
        "image_format": ext,
        "scenes": scenes,
        "zip_url": f"/api/scenes/zip/{session_id}"
    }

def save_captured_frame(
    file_bytes: bytes,
    session_id: Optional[str] = None,
    timestamp_sec: float = 0.0,
    label: Optional[str] = None,
    image_format: str = "png",
    index: int = 1,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """Save a manually captured video frame into a scenes session folder."""
    if not output_dir:
        output_dir = str(SCENES_DIR)
    if not session_id:
        session_id = uuid.uuid4().hex[:10]

    session_folder = os.path.join(output_dir, session_id)
    os.makedirs(session_folder, exist_ok=True)

    ext = "png" if (image_format or "").lower() == "png" else "jpg"
    existing = [f for f in os.listdir(session_folder) if f.lower().endswith((".jpg", ".png", ".webp"))]
    seq_num = max(index, len(existing) + 1)
    fname = f"capture_{seq_num:04d}.{ext}"
    out_path = os.path.join(session_folder, fname)
    with open(out_path, "wb") as f:
        f.write(file_bytes)

    t_sec = round(max(0.0, float(timestamp_sec)), 3)
    scene_item = {
        "id": seq_num,
        "filename": fname,
        "url": f"/scenes/{session_id}/{fname}",
        "timestamp_sec": t_sec,
        "timestamp": format_timestamp_ms(t_sec),
        "label": label or f"Chụp thủ công #{seq_num}",
        "type": "manual_capture"
    }
    return {
        "session_id": session_id,
        "scene": scene_item,
        "zip_url": f"/api/scenes/zip/{session_id}"
    }

def create_scenes_zip(session_id: str, scenes_base_dir: Optional[str] = None) -> Optional[str]:
    """Package all scene images of a session into a zip archive."""
    if not scenes_base_dir:
        scenes_base_dir = str(SCENES_DIR)
        
    session_dir = os.path.join(scenes_base_dir, session_id)
    if not os.path.exists(session_dir):
        return None
    
    zip_path = os.path.join(scenes_base_dir, f"scenes_{session_id}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in sorted(os.listdir(session_dir)):
            if fname.lower().endswith((".jpg", ".png", ".webp")):
                file_full = os.path.join(session_dir, fname)
                zf.write(file_full, arcname=fname)
                
    return zip_path

