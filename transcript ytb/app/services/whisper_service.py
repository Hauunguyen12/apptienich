import os
import subprocess
import tempfile
import threading
from typing import Dict, Any, List, Optional, Tuple

from app.core.config import SUBPROCESS_FLAGS
from app.core.hardware import get_whisper_device_config

_model_cache: Dict[Tuple[str, str, str], Any] = {}
_model_cache_lock = threading.Lock()


def _get_cached_whisper_model(model_size: str, device: str, compute_type: str):
    """Return a cached WhisperModel instance for (model_size, device, compute_type)."""
    from faster_whisper import WhisperModel

    key = (model_size, device, compute_type)
    with _model_cache_lock:
        model = _model_cache.get(key)
        if model is None:
            model = WhisperModel(model_size, device=device, compute_type=compute_type)
            _model_cache[key] = model
        return model

def extract_audio_from_video(video_path: str, output_wav: str) -> bool:
    try:
        cmd = [
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            output_wav
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore", creationflags=SUBPROCESS_FLAGS)
        return res.returncode == 0 and os.path.exists(output_wav)
    except Exception as e:
        print(f"Error extracting audio: {e}")
        return False

def transcribe_audio_whisper(
    media_path: str,
    model_size: str = "base",
    language: Optional[str] = None
) -> Dict[str, Any]:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return {
            "success": False,
            "error": "faster-whisper chưa được cài đặt."
        }
        
    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = os.path.join(tmpdir, "audio.wav")
        if not media_path.lower().endswith((".wav", ".mp3")):
            ok = extract_audio_from_video(media_path, wav_path)
            target_audio = wav_path if ok else media_path
        else:
            target_audio = media_path
            
        try:
            device, compute_type = get_whisper_device_config()
            try:
                model = _get_cached_whisper_model(model_size, device, compute_type)
            except Exception as gpu_err:
                if device != "cpu":
                    print(f"[Whisper] GPU ({device}/{compute_type}) failed ({gpu_err}), falling back to cpu/int8.")
                    device, compute_type = "cpu", "int8"
                    model = _get_cached_whisper_model(model_size, device, compute_type)
                else:
                    raise

            lang_param = None if (not language or language == "auto") else language
            segments, info = model.transcribe(target_audio, language=lang_param, beam_size=3)
            
            cues = []
            clean_lines = []
            srt_blocks = []
            
            def fmt_time(s: float) -> str:
                hrs = int(s // 3600)
                mins = int((s % 3600) // 60)
                secs = int(s % 60)
                return f"{hrs:02d}:{mins:02d}:{secs:02d}"

            def srt_time(s: float) -> str:
                hrs = int(s // 3600)
                mins = int((s % 3600) // 60)
                secs = int(s % 60)
                millis = int(round((s - int(s)) * 1000))
                return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"
                
            for idx, seg in enumerate(segments, start=1):
                txt = seg.text.strip()
                if txt:
                    cues.append({
                        "start": seg.start,
                        "end": seg.end,
                        "timestamp": fmt_time(seg.start),
                        "text": txt
                    })
                    clean_lines.append(txt)
                    srt_blocks.append(f"{idx}\n{srt_time(seg.start)} --> {srt_time(seg.end)}\n{txt}\n")
                    
            return {
                "success": True,
                "detected_language": info.language,
                "language_probability": round(info.language_probability, 2),
                "duration": round(info.duration, 2),
                "cues_count": len(cues),
                "clean_text": " ".join(clean_lines),
                "timestamped_text": "\n".join([f"[{c['timestamp']}] {c['text']}" for c in cues]),
                "srt_text": "\n".join(srt_blocks),
                "segments": cues,
                "cues": cues
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Lỗi bóc băng Whisper: {str(e)}"
            }

