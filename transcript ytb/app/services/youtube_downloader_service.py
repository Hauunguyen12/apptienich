import os
import re
import json
import time
import shutil
import uuid
import subprocess
import zipfile
from pathlib import Path
from typing import Dict, Any, List, Optional

from app.core.config import DOWNLOADS_DIR, YT_DLP_PATH, SUBPROCESS_FLAGS
from app.core.hardware import get_video_encoder_args, run_ffmpeg_with_fallback

STANDARD_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

def _log_download_error(url: str, error_detail: str):
    """Write failure to downloader_errors.log for audit and debugging."""
    try:
        err_log = DOWNLOADS_DIR.parent / "downloader_errors.log"
        with open(err_log, "a", encoding="utf-8") as elf:
            elf.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] URL: {url}\nERROR: {error_detail}\n{'-'*50}\n")
    except Exception:
        pass

def get_recent_download_errors(limit: int = 15) -> List[Dict[str, str]]:
    """Retrieve recent download errors for audit."""
    err_log = DOWNLOADS_DIR.parent / "downloader_errors.log"
    if not err_log.exists():
        return []
    try:
        content = err_log.read_text(encoding="utf-8", errors="replace")
        blocks = [b.strip() for b in content.split("-" * 50) if b.strip()]
        results = []
        for b in reversed(blocks[-limit:]):
            results.append({"entry": b})
        return results
    except Exception:
        return []

def detect_platform(url: str) -> str:
    """
    Detect whether the URL is from YouTube, Instagram, Facebook, TikTok, or generic.
    """
    u = url.lower().strip()
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "instagram.com" in u or "instagr.am" in u:
        return "instagram"
    if "facebook.com" in u or "fb.watch" in u or "fb.com" in u:
        return "facebook"
    if "tiktok.com" in u:
        return "tiktok"
    return "video"

def get_platform_label(platform: str) -> str:
    labels = {
        "youtube": "YouTube",
        "instagram": "Instagram",
        "facebook": "Facebook",
        "tiktok": "TikTok",
        "video": "Đa Nền Tảng"
    }
    return labels.get(platform, "Đa Nền Tảng")

def format_seconds_to_hms(seconds: float) -> str:
    """Format total seconds into HH:MM:SS or MM:SS string."""
    try:
        s = int(round(float(seconds)))
        m, sec = divmod(s, 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h:02d}:{m:02d}:{sec:02d}"
        return f"{m:02d}:{sec:02d}"
    except Exception:
        return "00:00"

def parse_time_to_seconds(time_str: str) -> float:
    """
    Convert flexible time representations ('01:25', '00:02:10', '95', '95.5')
    into seconds float.
    """
    if not time_str:
        return 0.0
    clean = time_str.strip()
    if clean.isdigit():
        return float(clean)
    try:
        return float(clean)
    except ValueError:
        pass

    parts = clean.split(":")
    if len(parts) == 2:
        return float(parts[0]) * 60 + float(parts[1])
    elif len(parts) == 3:
        return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    return 0.0

def fetch_media_info(url: str) -> Dict[str, Any]:
    """
    Fetch metadata, thumbnail, duration, and channel for YouTube, Instagram, Facebook, or TikTok
    without downloading media bytes.
    """
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("URL video không được để trống")

    platform = detect_platform(clean_url)

    cmd = [
        str(YT_DLP_PATH),
        "--js-runtimes", "node",
        "--user-agent", STANDARD_USER_AGENT,
        "--dump-single-json",
        "--no-playlist",
        "--skip-download",
        clean_url
    ]

    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=40,
            creationflags=SUBPROCESS_FLAGS
        )
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise RuntimeError(f"Không thể lấy thông tin video ({get_platform_label(platform)}): {err[:220]}")

        data = json.loads(proc.stdout)
        duration_sec = data.get("duration", 0) or 0

        # Best thumbnail
        thumbnails = data.get("thumbnails", [])
        thumb_url = data.get("thumbnail") or ""
        if thumbnails and not thumb_url:
            thumb_url = thumbnails[-1].get("url", "")

        raw_title = data.get("title") or ""
        raw_desc = data.get("description") or ""
        video_id = data.get("id") or ""

        if not raw_title or raw_title.strip() == "":
            if raw_desc:
                raw_title = raw_desc.split("\n")[0][:90]
            else:
                raw_title = f"Video {get_platform_label(platform)} ({video_id})"

        uploader = (
            data.get("uploader")
            or data.get("channel")
            or data.get("uploader_id")
            or get_platform_label(platform)
        )

        return {
            "success": True,
            "id": video_id,
            "url": clean_url,
            "platform": platform,
            "platform_label": get_platform_label(platform),
            "title": raw_title,
            "uploader": uploader,
            "duration": duration_sec,
            "duration_formatted": format_seconds_to_hms(duration_sec),
            "thumbnail": thumb_url,
            "view_count": data.get("view_count", 0),
            "webpage_url": data.get("webpage_url", clean_url)
        }
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"Quá thời gian kết nối {get_platform_label(platform)} (40s). Vui lòng thử lại.")
    except Exception as e:
        raise RuntimeError(f"Lỗi truy vấn thông tin video: {str(e)}")

def download_media_video(
    url: str,
    quality: str = "1080",
    format_type: str = "video",
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    cut_mode: str = "fast"
) -> Dict[str, Any]:
    """
    Download a video (YouTube, Instagram, Facebook, TikTok) or trim a specific segment
    before downloading via yt-dlp & FFmpeg.
    Supports cut_mode='fast' (stream copy ~3-5s) or 'accurate' (--force-keyframes-at-cuts).
    """
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("URL video không được để trống")

    platform = detect_platform(clean_url)

    # Generate session folder
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"dl_{timestamp_str}_{rand_suffix}"
    session_dir = DOWNLOADS_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    meta_path = session_dir / "meta.json"

    # Base command optimized for maximum download & cut speed
    cmd = [
        str(YT_DLP_PATH),
        "--js-runtimes", "node",
        "--user-agent", STANDARD_USER_AGENT,
        "--no-playlist",
        "--concurrent-fragments", "5",
        "--extractor-args", "youtube:player_client=android,web"
    ]

    # Handle Trimming before download
    is_trimmed = False
    start_sec = 0.0
    end_sec = None
    trim_desc = None

    if start_time or end_time:
        start_sec = parse_time_to_seconds(start_time) if start_time else 0.0
        s_fmt = format_seconds_to_hms(start_sec)
        
        if end_time and end_time.strip():
            end_sec = parse_time_to_seconds(end_time)
            e_fmt = format_seconds_to_hms(end_sec)
            section_arg = f"*{s_fmt}-{e_fmt}"
            trim_desc = f"{s_fmt} → {e_fmt}"
        else:
            section_arg = f"*{s_fmt}-inf"
            trim_desc = f"{s_fmt} → Hết video"

        cmd.extend([
            "--download-sections", section_arg
        ])
        if cut_mode == "accurate":
            cmd.append("--force-keyframes-at-cuts")

        is_trimmed = True

    # Format & Quality Selection (compatible with YT, IG, FB, TikTok)
    if format_type == "audio":
        cmd.extend([
            "-x",
            "--audio-format", "mp3",
            "--audio-quality", "0",
            "-o", "%(title).80s [%(id)s].%(ext)s"
        ])
    else:
        # Video MP4 output
        if quality == "720":
            fmt_selector = "bestvideo[height<=720]+bestaudio/best[height<=720]/best"
        elif quality == "1080":
            fmt_selector = "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best"
        else: # best / 4K
            fmt_selector = "bestvideo+bestaudio/best"

        cmd.extend([
            "-f", fmt_selector,
            "--merge-output-format", "mp4",
            "-o", "%(title).80s [%(id)s].%(ext)s"
        ])

    cmd.append(clean_url)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(session_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            creationflags=SUBPROCESS_FLAGS
        )

        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise RuntimeError(f"Tải video {get_platform_label(platform)} thất bại: {err[:300]}")

        # Locate downloaded media file in session directory
        target_file = None
        for f in session_dir.iterdir():
            if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
                target_file = f
                break

        if not target_file:
            raise FileNotFoundError("Không tìm thấy tệp video sau khi tải về.")

        file_stat = target_file.stat()
        file_size_mb = round(file_stat.st_size / (1024 * 1024), 2)
        media_name = target_file.name

        clip_duration_formatted = None
        if is_trimmed and end_sec and end_sec > start_sec:
            clip_duration_formatted = format_seconds_to_hms(end_sec - start_sec)

        result = {
            "success": True,
            "session_id": session_id,
            "url": clean_url,
            "platform": platform,
            "platform_label": get_platform_label(platform),
            "filename": media_name,
            "file_url": f"/downloads/{session_id}/{media_name}",
            "file_size_mb": file_size_mb,
            "format_type": format_type,
            "quality": quality,
            "is_trimmed": is_trimmed,
            "cut_mode": cut_mode,
            "trim_range": trim_desc,
            "clip_duration": clip_duration_formatted,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }

        # Save metadata to meta.json
        try:
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

        return result

    except subprocess.TimeoutExpired:
        shutil.rmtree(session_dir, ignore_errors=True)
        err_msg = f"Quá thời gian tải {get_platform_label(platform)} (vượt quá 5 phút). Hãy chọn đoạn ngắn hơn hoặc 720p."
        _log_download_error(clean_url, err_msg)
        raise TimeoutError(err_msg)
    except Exception as e:
        shutil.rmtree(session_dir, ignore_errors=True)
        err_msg = f"Lỗi tải video {get_platform_label(platform)}: {str(e)}"
        _log_download_error(clean_url, err_msg)
        raise RuntimeError(err_msg)

def list_recent_downloads(limit: int = 24) -> List[Dict[str, Any]]:
    """Retrieve list of saved downloads sorted by creation date descending."""
    downloads = []
    if not DOWNLOADS_DIR.exists():
        return downloads

    for item in DOWNLOADS_DIR.iterdir():
        if item.is_dir() and (item.name.startswith("dl_") or item.name.startswith("batch_shorts_") or item.name.startswith("ai_short_") or item.name.startswith("local_")):
            # Check if there is actual media or zip in the directory
            media_files = [f for f in item.iterdir() if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".zip")]
            if not media_files:
                # Skip empty temporary/ghost folders
                continue

            meta_file = item / "meta.json"
            if meta_file.exists():
                try:
                    with open(meta_file, "r", encoding="utf-8") as f:
                        meta = json.load(f)

                    # Ensure target file in meta actually exists
                    target_name = meta.get("filename")
                    if not target_name or not (item / target_name).exists():
                        target_name = media_files[0].name
                        meta["filename"] = target_name
                        meta["file_url"] = f"/downloads/{item.name}/{target_name}"

                    if item.name.startswith("batch_shorts_"):
                        meta["platform"] = "batch_shorts"
                        meta["platform_label"] = meta.get("platform_label") or "Shorts ZIP"
                        downloads.append(meta)
                        # Also expose each individual clip as a playable video card in history
                        for c in meta.get("clips", []):
                            c_fn = c.get("filename")
                            if c_fn and (item / c_fn).exists():
                                downloads.append({
                                    "success": True,
                                    "session_id": item.name,
                                    "clip_id": f"{item.name}_{c.get('index', 1)}",
                                    "is_batch_item": True,
                                    "title": c.get("title", c_fn),
                                    "filename": c_fn,
                                    "file_url": c.get("file_url") or f"/downloads/{item.name}/{c_fn}",
                                    "file_size_mb": c.get("file_size_mb", round((item / c_fn).stat().st_size / (1024 * 1024), 2)),
                                    "format_type": "video",
                                    "platform": "short_clip",
                                    "platform_label": c.get("platform_label") or f"Short #{c.get('index', 1)} (9:16)",
                                    "is_trimmed": True,
                                    "trim_range": f"{c.get('start_time', '')} → {c.get('end_time', '')}" if c.get("start_time") else "Short 9:16",
                                    "headline_hooks": c.get("headline_hooks", []),
                                    "caption": c.get("caption", ""),
                                    "hashtags": c.get("hashtags", []),
                                    "broll_keywords": c.get("broll_keywords", []),
                                    "viral_score": c.get("viral_score"),
                                    "summary": c.get("summary", ""),
                                    "created_at": meta.get("created_at")
                                })
                    elif item.name.startswith("ai_short_"):
                        meta["platform"] = "ai_short"
                        meta["platform_label"] = meta.get("platform_label") or "AI Short"
                        downloads.append(meta)
                    elif "platform" not in meta:
                        meta["platform"] = detect_platform(meta.get("url", ""))
                        meta["platform_label"] = get_platform_label(meta["platform"])
                        downloads.append(meta)
                    else:
                        downloads.append(meta)
                except Exception:
                    continue
            else:
                for f in media_files:
                    stat = f.stat()
                    is_zip = f.suffix.lower() == ".zip"
                    downloads.append({
                        "success": True,
                        "session_id": item.name,
                        "url": "Video",
                        "platform": "batch_shorts" if is_zip else "video",
                        "platform_label": "Shorts ZIP" if is_zip else "Video",
                        "filename": f.name,
                        "file_url": f"/downloads/{item.name}/{f.name}",
                        "file_size_mb": round(stat.st_size / (1024 * 1024), 2),
                        "format_type": "archive" if is_zip else ("audio" if f.suffix.lower() == ".mp3" else "video"),
                        "quality": "HD",
                        "is_trimmed": False,
                        "trim_range": None,
                        "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime))
                    })
                    break

    downloads.sort(key=lambda x: x.get("created_at", x.get("session_id", "")), reverse=True)
    return downloads[:limit]

def delete_download_session(session_id: str, filename: Optional[str] = None) -> bool:
    """
    Delete a downloaded video session or an individual file within a batch session.
    If filename is provided, removes only that file and updates meta.json.
    If no media files remain, removes the entire directory.
    """
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', session_id)
    session_dir = DOWNLOADS_DIR / clean_id
    if not session_dir.exists() or not session_dir.is_dir():
        return False

    if filename and filename.strip():
        clean_fn = Path(filename.strip()).name
        target_f = session_dir / clean_fn
        if target_f.exists() and target_f.is_file():
            try:
                target_f.unlink()
            except Exception:
                pass

        # Update meta.json if it exists
        meta_p = session_dir / "meta.json"
        if meta_p.exists():
            try:
                with open(meta_p, "r", encoding="utf-8") as mf:
                    meta = json.load(mf)
                if "clips" in meta and isinstance(meta["clips"], list):
                    meta["clips"] = [c for c in meta["clips"] if c.get("filename") != clean_fn]
                    meta["total_clips"] = len(meta["clips"])
                    with open(meta_p, "w", encoding="utf-8") as mf:
                        json.dump(meta, mf, ensure_ascii=False, indent=2)
            except Exception:
                pass

        # If no media files left, delete the directory
        remaining = [f for f in session_dir.iterdir() if f.is_file() and f.suffix.lower() in ('.mp4', '.mkv', '.webm', '.mp3', '.zip')]
        if not remaining:
            shutil.rmtree(session_dir, ignore_errors=True)
        return True
    else:
        shutil.rmtree(session_dir, ignore_errors=True)
        return True

def batch_delete_downloads(items: List[Dict[str, Any]]) -> int:
    """Delete multiple downloaded items (sessions or specific files)."""
    deleted_count = 0
    for item in items:
        sid = item.get("session_id", "")
        fn = item.get("filename")
        is_batch = item.get("is_batch_item", False)
        if sid:
            ok = delete_download_session(sid, filename=fn if is_batch else None)
            if ok:
                deleted_count += 1
    return deleted_count

def clear_all_downloads() -> int:
    """Clear all downloaded videos and batch archives."""
    deleted_count = 0
    if DOWNLOADS_DIR.exists():
        for item in DOWNLOADS_DIR.iterdir():
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
                deleted_count += 1
    return deleted_count

def create_batch_zip_archive(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Bundle multiple downloaded videos/clips into a single ZIP archive for instant 1-click batch download.
    Returns session dict with download URL, file_size_mb, etc.
    """
    if not items:
        raise ValueError("Danh sách mục cần đóng gói ZIP rỗng.")

    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    batch_id = f"batch_{timestamp_str}_{rand_suffix}"
    batch_dir = DOWNLOADS_DIR / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)
    zip_filename = f"video_batch_{timestamp_str}.zip"
    zip_path = batch_dir / zip_filename

    added_files = []
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for item in items:
            raw_sid = item.get("session_id", "")
            sid = re.sub(r'[^a-zA-Z0-9_-]', '', str(raw_sid))
            fn = item.get("filename")
            if not sid:
                continue

            s_dir = DOWNLOADS_DIR / sid
            if not s_dir.exists():
                continue

            target_file = None
            if fn:
                cand = s_dir / Path(fn).name
                if cand.exists() and cand.is_file():
                    target_file = cand

            if not target_file:
                for f in s_dir.iterdir():
                    if f.is_file() and f.suffix.lower() in (".mp4", ".mkv", ".webm", ".mp3", ".m4a"):
                        target_file = f
                        break

            if target_file and target_file.exists() and target_file.is_file():
                arcname = target_file.name
                base_stem = target_file.stem
                ext = target_file.suffix
                dupe_idx = 1
                existing_names = [zi.filename for zi in zf.infolist()]
                while arcname in existing_names:
                    arcname = f"{base_stem}_{dupe_idx}{ext}"
                    dupe_idx += 1

                zf.write(target_file, arcname=arcname)
                added_files.append({
                    "filename": arcname,
                    "original_name": target_file.name,
                    "file_size_mb": round(target_file.stat().st_size / (1024 * 1024), 2)
                })

    if not added_files:
        shutil.rmtree(batch_dir, ignore_errors=True)
        raise ValueError("Không tìm thấy tệp video nào hợp lệ trên máy chủ để nén ZIP.")

    zip_size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)
    meta = {
        "success": True,
        "session_id": batch_id,
        "filename": zip_filename,
        "zip_filename": zip_filename,
        "file_url": f"/downloads/{batch_id}/{zip_filename}",
        "file_size_mb": zip_size_mb,
        "format_type": "archive",
        "platform": "batch_archive",
        "platform_label": f"Gói ZIP ({len(added_files)} video)",
        "title": f"Gói ZIP {len(added_files)} video ({time.strftime('%H:%M %d/%m')})",
        "total_files": len(added_files),
        "files": added_files,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    meta_file = batch_dir / "meta.json"
    with open(meta_file, "w", encoding="utf-8") as mf:
        json.dump(meta, mf, ensure_ascii=False, indent=2)

    return {
        "success": True,
        "session_id": batch_id,
        "filename": zip_filename,
        "zip_filename": zip_filename,
        "file_url": f"/downloads/{batch_id}/{zip_filename}",
        "download_url": f"/api/downloader/file/{batch_id}?filename={zip_filename}",
        "file_size_mb": zip_size_mb,
        "total_files": len(added_files),
        "platform_label": meta["platform_label"],
        "title": meta["title"]
    }

def trim_local_video(
    file_path: str,
    original_filename: str,
    quality: str = "1080",
    format_type: str = "video",
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    cut_mode: str = "fast"
) -> Dict[str, Any]:
    """
    Cut or convert a locally uploaded video file into DOWNLOADS_DIR,
    matching the exact metadata and capabilities of downloaded media.
    """
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"local_{timestamp_str}_{rand_suffix}"
    session_dir = DOWNLOADS_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    meta_path = session_dir / "meta.json"

    clean_base = Path(original_filename).stem
    safe_base = re.sub(r'[^a-zA-Z0-9_\- ]', '_', clean_base)[:50].strip() or "video"
    safe_base = re.sub(r'\s+', '_', safe_base)

    t0 = time.time()
    ext = "mp3" if format_type == "audio" else "mp4"
    out_filename = f"Cut_{safe_base}_{session_id}.{ext}"
    out_path = session_dir / out_filename

    # Format timestamps
    start_sec = parse_time_to_seconds(start_time) if start_time else 0.0
    s_fmt = format_seconds_to_hms(start_sec)
    trim_desc = None
    is_trimmed = bool(start_time or end_time)

    cmd = ["ffmpeg", "-y"]
    if start_time and str(start_time).strip():
        cmd.extend(["-ss", str(start_time).strip()])
    if end_time and str(end_time).strip():
        cmd.extend(["-to", str(end_time).strip()])
        trim_desc = f"{s_fmt} → {str(end_time).strip()}"
    elif is_trimmed:
        trim_desc = f"{s_fmt} → Hết video"

    cmd.extend(["-i", str(file_path)])

    if format_type == "audio":
        cmd.extend([
            "-vn",
            "-c:a", "libmp3lame",
            "-q:a", "2",
            str(out_path)
        ])
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=SUBPROCESS_FLAGS)
        if proc.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"Lỗi trích xuất audio: {proc.stderr.decode('utf-8', errors='ignore')[:300]}")
    else:
        # Video output
        if cut_mode == "fast":
            # Stream copy (ultra fast, ~0.2-0.5s)
            cmd_fast = cmd + ["-c", "copy", "-avoid_negative_ts", "make_zero", str(out_path)]
            proc = subprocess.run(cmd_fast, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=SUBPROCESS_FLAGS)

            # Fallback to re-encode (NVENC GPU with libx264 CPU fallback) if stream copy fails on unusual keyframe layouts
            if proc.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 1000:
                tail_args = ["-c:a", "aac", "-b:a", "192k", "-avoid_negative_ts", "make_zero", str(out_path)]
                cmd_gpu = cmd + get_video_encoder_args(prefer_gpu=True) + tail_args
                cmd_cpu = cmd + get_video_encoder_args(prefer_gpu=False) + tail_args
                proc2 = run_ffmpeg_with_fallback(cmd_gpu, cmd_cpu)
                if proc2.returncode != 0 or not out_path.exists():
                    raise RuntimeError(f"Lỗi cắt video: {proc2.stderr.decode('utf-8', errors='ignore')[:300]}")
        else:
            # Frame-accurate re-encode (NVENC GPU with libx264 CPU fallback)
            tail_args = ["-c:a", "aac", "-b:a", "192k", "-avoid_negative_ts", "make_zero", str(out_path)]
            cmd_gpu = cmd + get_video_encoder_args(prefer_gpu=True) + tail_args
            cmd_cpu = cmd + get_video_encoder_args(prefer_gpu=False) + tail_args
            proc = run_ffmpeg_with_fallback(cmd_gpu, cmd_cpu)
            if proc.returncode != 0 or not out_path.exists():
                raise RuntimeError(f"Lỗi cắt video chính xác: {proc.stderr.decode('utf-8', errors='ignore')[:300]}")

    elapsed = round(time.time() - t0, 2)
    file_size_mb = round(out_path.stat().st_size / (1024 * 1024), 2) if out_path.exists() else 0.0

    meta_data = {
        "session_id": session_id,
        "title": original_filename,
        "filename": out_filename,
        "file_url": f"/downloads/{session_id}/{out_filename}",
        "file_size_mb": file_size_mb,
        "platform": "local",
        "platform_label": "Tệp cục bộ",
        "format_type": format_type,
        "quality": f"Cắt tệp ({quality})" if format_type == "video" else "Audio MP3",
        "is_trimmed": is_trimmed,
        "trim_range": trim_desc or "Toàn bộ video",
        "elapsed_seconds": elapsed,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_data, f, ensure_ascii=False, indent=2)

    return meta_data

# Backward compatibility aliases
fetch_youtube_info = fetch_media_info
download_youtube_video = download_media_video
