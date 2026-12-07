import os
import re
import uuid
import zipfile
import tempfile
import subprocess
from typing import List, Dict, Any, Optional
import yt_dlp
from app.core.config import TRANSCRIPTS_DIR, SUBPROCESS_FLAGS
from app.services.youtube_downloader_service import (
    detect_platform,
    get_platform_label,
    fetch_media_info,
    STANDARD_USER_AGENT,
    YT_DLP_PATH
)
from app.services.whisper_service import transcribe_audio_whisper

def clean_vtt_cues(raw_vtt: str) -> List[Dict[str, Any]]:
    lines = raw_vtt.splitlines()
    cues = []
    time_pattern = re.compile(r"(\d{2}:\d{2}(?::\d{2})?(?:[.,]\d{3})?)\s*-->\s*(\d{2}:\d{2}(?::\d{2})?(?:[.,]\d{3})?)")
    
    current_time = None
    current_sec = 0.0
    current_texts = []
    
    def parse_time_to_sec(t_str: str) -> float:
        parts = t_str.replace(",", ".").split(":")
        if len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
        elif len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        return 0.0

    for line in lines:
        line_clean = line.strip()
        if not line_clean or line_clean.startswith("WEBVTT") or line_clean.startswith("Kind:") or line_clean.startswith("Language:"):
            continue
        
        match = time_pattern.search(line_clean)
        if match:
            if current_time and current_texts:
                full_text = " ".join(current_texts).strip()
                full_text = re.sub(r"<[^>]+>", "", full_text).strip()
                if full_text and (not cues or cues[-1]["text"] != full_text):
                    cues.append({
                        "timestamp": current_time,
                        "sec": current_sec,
                        "text": full_text
                    })
            current_time = match.group(1).split(".")[0].split(",")[0]
            current_sec = parse_time_to_sec(match.group(1))
            current_texts = []
        elif not line_clean.isdigit():
            cleaned_line = re.sub(r"<[^>]+>", "", line_clean).strip()
            if cleaned_line and cleaned_line not in current_texts:
                current_texts.append(cleaned_line)
                
    if current_time and current_texts:
        full_text = " ".join(current_texts).strip()
        full_text = re.sub(r"<[^>]+>", "", full_text).strip()
        if full_text and (not cues or cues[-1]["text"] != full_text):
            cues.append({
                "timestamp": current_time,
                "sec": current_sec,
                "text": full_text
            })
            
    deduped_cues = []
    for cue in cues:
        t = cue["text"]
        if not deduped_cues:
            deduped_cues.append(cue)
        else:
            prev = deduped_cues[-1]["text"]
            if t == prev:
                continue
            if t.startswith(prev):
                deduped_cues[-1] = cue
            elif prev.endswith(t):
                continue
            else:
                deduped_cues.append(cue)
                
    return deduped_cues

def cues_to_clean_text(cues: List[Dict[str, Any]]) -> str:
    paragraphs = []
    current_p = []
    for cue in cues:
        txt = cue["text"]
        current_p.append(txt)
        if txt.endswith((".", "!", "?")) or len(" ".join(current_p)) > 350:
            paragraphs.append(" ".join(current_p))
            current_p = []
    if current_p:
        paragraphs.append(" ".join(current_p))
    return "\n\n".join(paragraphs)

def cues_to_timestamped(cues: List[Dict[str, Any]]) -> str:
    lines = []
    for c in cues:
        ts = c["timestamp"]
        if ts.count(":") == 1:
            ts = f"00:{ts}"
        lines.append(f"[{ts}] {c['text']}")
    return "\n".join(lines)

def cues_to_srt(cues: List[Dict[str, Any]]) -> str:
    srt_blocks = []
    for idx, c in enumerate(cues, start=1):
        start_sec = c["sec"]
        end_sec = start_sec + 3.0
        if idx < len(cues):
            end_sec = max(start_sec + 0.5, cues[idx]["sec"])
        
        def srt_time(s: float) -> str:
            hrs = int(s // 3600)
            mins = int((s % 3600) // 60)
            secs = int(s % 60)
            millis = int(round((s - int(s)) * 1000))
            return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"
            
        srt_blocks.append(f"{idx}\n{srt_time(start_sec)} --> {srt_time(end_sec)}\n{c['text']}\n")
    return "\n".join(srt_blocks)

def fetch_youtube_transcript(
    url: str,
    lang: str = "en",
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    if not output_dir:
        output_dir = str(TRANSCRIPTS_DIR)
        
    with tempfile.TemporaryDirectory() as tmpdir:
        meta_opts = {
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
            "js_runtimes": {"node": {}}
        }
        
        title = "Unknown Video"
        video_id = ""
        duration = 0
        channel = ""
        chosen_lang = lang
        
        try:
            with yt_dlp.YoutubeDL(meta_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    return {"success": False, "url": url, "error": "Không thể lấy thông tin video."}
                title = info.get("title", "Unknown Title")
                video_id = info.get("id", "")
                duration = info.get("duration", 0)
                channel = info.get("uploader", "")
                
                manual_subs = list(info.get("subtitles", {}).keys())
                auto_subs = list(info.get("automatic_captions", {}).keys())
                all_subs = manual_subs + auto_subs
                
                target = lang.lower()
                matched = None
                
                if target in all_subs:
                    matched = target
                else:
                    for s in all_subs:
                        if s.startswith(target) or target.startswith(s):
                            matched = s
                            break
                            
                if not matched:
                    if "en" in all_subs:
                        matched = "en"
                    elif "vi" in all_subs:
                        matched = "vi"
                    elif all_subs:
                        matched = all_subs[0]
                        
                if matched:
                    chosen_lang = matched
                else:
                    return {
                        "success": False,
                        "url": url,
                        "title": title,
                        "error": "Video này không có phụ đề trên YouTube."
                    }
        except Exception as e:
            return {"success": False, "url": url, "error": f"Lỗi lấy thông tin video: {str(e)}"}

        dl_opts = {
            "skip_download": True,
            "writeautomaticsub": True,
            "writesubtitles": True,
            "subtitleslangs": [chosen_lang],
            "subtitlesformat": "vtt",
            "outtmpl": os.path.join(tmpdir, "%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
            "js_runtimes": {"node": {}}
        }
        
        try:
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                ydl.download([url])
        except Exception:
            pass
            
        vtt_files = [f for f in os.listdir(tmpdir) if f.endswith(".vtt")]
        if not vtt_files:
            return {
                "success": False,
                "url": url,
                "title": title,
                "video_id": video_id,
                "duration": duration,
                "channel": channel,
                "error": f"Không tải được phụ đề ({chosen_lang})."
            }
            
        vtt_path = os.path.join(tmpdir, vtt_files[0])
        with open(vtt_path, "r", encoding="utf-8", errors="ignore") as f:
            raw_vtt = f.read()
            
        cues = clean_vtt_cues(raw_vtt)
        clean_text = cues_to_clean_text(cues)
        timestamped_text = cues_to_timestamped(cues)
        srt_text = cues_to_srt(cues)
        
        result = {
            "success": True,
            "url": url,
            "title": title,
            "video_id": video_id,
            "channel": channel,
            "duration": duration,
            "duration_formatted": f"{int(duration // 60)}:{int(duration % 60):02d}" if duration else "00:00",
            "language": chosen_lang,
            "cues_count": len(cues),
            "word_count": len(clean_text.split()),
            "clean_text": clean_text,
            "timestamped_text": timestamped_text,
            "srt_text": srt_text
        }
        
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            safe_title = re.sub(r'[\\/*?:"<>|]', "_", title)[:60]
            txt_path = os.path.join(output_dir, f"{safe_title}_clean.txt")
            srt_path = os.path.join(output_dir, f"{safe_title}.srt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(clean_text)
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write(srt_text)
            result["saved_txt"] = txt_path
            result["saved_srt"] = srt_path
            
        return result

def fetch_universal_transcript(
    url: str,
    lang: str = "auto",
    engine: str = "auto",
    model_size: str = "base",
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """
    Universal transcript fetcher supporting YouTube, Instagram, Facebook, and TikTok.
    - If platform is YouTube and engine is 'auto' or 'subtitles': tries official CC first.
    - If platform is Instagram, Facebook, TikTok, or YouTube without CC: uses yt-dlp audio stream + Whisper AI.
    """
    if not output_dir:
        output_dir = str(TRANSCRIPTS_DIR)

    clean_url = url.strip()
    if not clean_url:
        return {"success": False, "url": url, "error": "Đường dẫn video không được để trống."}

    platform = detect_platform(clean_url)
    platform_name = get_platform_label(platform)

    # 1. Try native subtitles if YouTube and not strictly whisper_only
    if platform == "youtube" and engine in ("auto", "subtitles"):
        target_lang = "vi" if lang == "vi" else ("en" if lang == "en" else "en")
        yt_res = fetch_youtube_transcript(clean_url, lang=target_lang, output_dir=output_dir)
        if yt_res.get("success"):
            yt_res["platform"] = "youtube"
            yt_res["platform_label"] = "YouTube"
            yt_res["engine"] = "subtitles"
            yt_res["engine_label"] = "Phụ đề gốc YouTube"
            return yt_res
        
        # If user explicitly requested only native subtitles, return the error
        if engine == "subtitles":
            return yt_res

    # 2. Instagram, Facebook, TikTok, or YouTube fallback -> Whisper AI
    try:
        # Fetch metadata preview
        info = fetch_media_info(clean_url)
        title = info.get("title") or f"Video {platform_name}"
        uploader = info.get("uploader") or platform_name
        duration = info.get("duration", 0)
    except Exception:
        title = f"Video {platform_name}"
        uploader = platform_name
        duration = 0

    with tempfile.TemporaryDirectory() as tmpdir:
        audio_out = os.path.join(tmpdir, "audio.%(ext)s")
        cmd = [
            str(YT_DLP_PATH),
            "--no-playlist",
            "--user-agent", STANDARD_USER_AGENT,
            "-x",
            "--audio-format", "mp3",
            "-o", audio_out,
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
                timeout=180,
                creationflags=SUBPROCESS_FLAGS
            )
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "url": clean_url,
                "platform": platform,
                "platform_label": platform_name,
                "error": f"Quá thời gian tải âm thanh từ {platform_name} (180s)."
            }

        downloaded_audio = None
        for f in os.listdir(tmpdir):
            if f.endswith((".mp3", ".m4a", ".wav", ".opus", ".aac")):
                downloaded_audio = os.path.join(tmpdir, f)
                break

        if not downloaded_audio or not os.path.exists(downloaded_audio):
            err_msg = proc.stderr.strip()[:240] or "Không thể tải luồng âm thanh."
            return {
                "success": False,
                "url": clean_url,
                "platform": platform,
                "platform_label": platform_name,
                "error": f"Lỗi tải âm thanh {platform_name}: {err_msg}"
            }

        # Transcribe via Whisper AI
        w_lang = None if (not lang or lang == "auto") else lang
        whisper_res = transcribe_audio_whisper(downloaded_audio, model_size=model_size, language=w_lang)

        if not whisper_res.get("success"):
            return {
                "success": False,
                "url": clean_url,
                "platform": platform,
                "platform_label": platform_name,
                "error": whisper_res.get("error", "Whisper AI không thể nhận diện âm thanh.")
            }

        clean_text = whisper_res.get("clean_text", "")
        timestamped_text = whisper_res.get("timestamped_text", "")
        srt_text = whisper_res.get("srt_text", "")
        cues = whisper_res.get("cues", whisper_res.get("segments", []))
        detected_lang = whisper_res.get("detected_language", lang)

        result = {
            "success": True,
            "url": clean_url,
            "title": title,
            "channel": uploader,
            "platform": platform,
            "platform_label": platform_name,
            "engine": "whisper",
            "engine_label": "Whisper AI",
            "duration": duration,
            "duration_formatted": f"{int(duration // 60)}:{int(duration % 60):02d}" if duration else "00:00",
            "language": detected_lang,
            "cues_count": len(cues),
            "word_count": len(clean_text.split()),
            "clean_text": clean_text,
            "timestamped_text": timestamped_text,
            "srt_text": srt_text
        }

        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            safe_title = re.sub(r'[\\/*?:"<>|]', "_", title)[:60]
            txt_path = os.path.join(output_dir, f"[{platform_name}]_{safe_title}_clean.txt")
            srt_path = os.path.join(output_dir, f"[{platform_name}]_{safe_title}.srt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(clean_text)
            with open(srt_path, "w", encoding="utf-8") as f:
                f.write(srt_text)
            result["saved_txt"] = txt_path
            result["saved_srt"] = srt_path

        return result

def batch_fetch_transcripts(
    urls: List[str],
    lang: str = "auto",
    engine: str = "auto",
    model_size: str = "base",
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    if not output_dir:
        output_dir = str(TRANSCRIPTS_DIR)
        
    results = []
    session_id = uuid.uuid4().hex[:10]
    session_folder = os.path.join(output_dir, session_id)
    os.makedirs(session_folder, exist_ok=True)
        
    for url in urls:
        u = url.strip()
        if not u or not (u.startswith("http://") or u.startswith("https://")):
            continue
        res = fetch_universal_transcript(
            u,
            lang=lang,
            engine=engine,
            model_size=model_size,
            output_dir=session_folder
        )
        results.append(res)
        
    zip_path = None
    files_to_zip = os.listdir(session_folder)
    if files_to_zip:
        zip_path = os.path.join(output_dir, f"transcripts_{session_id}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname in files_to_zip:
                full_f = os.path.join(session_folder, fname)
                if os.path.isfile(full_f):
                    zf.write(full_f, arcname=fname)

    return {
        "session_id": session_id,
        "total": len(results),
        "success_count": sum(1 for r in results if r.get("success")),
        "results": results,
        "zip_url": f"/api/transcripts/zip/{session_id}" if zip_path and os.path.exists(zip_path) else None
    }

