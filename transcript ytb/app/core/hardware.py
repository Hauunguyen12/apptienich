"""
Hardware probing and GPU acceleration helpers (FFmpeg NVENC + Faster-Whisper CUDA)
with automatic CPU fallback.
"""
import logging
import subprocess
import threading
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import SUBPROCESS_FLAGS

logger = logging.getLogger("studio.hardware")

_probe_lock = threading.Lock()
_cached_hardware: Optional[Dict[str, Any]] = None
_logged_once = False


def _probe_nvenc() -> bool:
    """Check if FFmpeg lists h264_nvenc AND can encode a test frame on GPU."""
    try:
        enc_res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="ignore",
            timeout=10,
            creationflags=SUBPROCESS_FLAGS,
        )
        if enc_res.returncode != 0 or "h264_nvenc" not in enc_res.stdout:
            return False

        # Verify actual driver/GPU usability (256x256 meets NVENC minimum dimensions)
        test_res = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
                "-c:v", "h264_nvenc", "-f", "null", "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="ignore",
            timeout=15,
            creationflags=SUBPROCESS_FLAGS,
        )
        return test_res.returncode == 0
    except Exception:
        return False


def _probe_cuda() -> Tuple[bool, str]:
    """Check if CUDA is available for Faster-Whisper via ctranslate2 or torch."""
    try:
        import ctranslate2
        if hasattr(ctranslate2, "get_cuda_device_count") and ctranslate2.get_cuda_device_count() > 0:
            return True, "ctranslate2"
    except Exception:
        pass

    try:
        import torch
        if torch.cuda.is_available():
            return True, "torch"
    except Exception:
        pass

    return False, "cpu"


def get_hardware_capabilities(force_refresh: bool = False) -> Dict[str, Any]:
    """Return cached singleton dictionary of detected GPU/CPU capabilities."""
    global _cached_hardware
    if _cached_hardware is not None and not force_refresh:
        return _cached_hardware

    with _probe_lock:
        if _cached_hardware is not None and not force_refresh:
            return _cached_hardware

        nvenc_ok = _probe_nvenc()
        cuda_ok, cuda_backend = _probe_cuda()

        _cached_hardware = {
            "nvenc": nvenc_ok,
            "cuda": cuda_ok,
            "cuda_backend": cuda_backend,
            "video_encoder": "h264_nvenc" if nvenc_ok else "libx264",
            "whisper_device": "cuda" if cuda_ok else "cpu",
            "whisper_compute_type": "float16" if cuda_ok else "int8",
        }
        return _cached_hardware


def log_hardware_capabilities() -> Dict[str, Any]:
    """Probe and log detected hardware capabilities once at server startup."""
    global _logged_once
    caps = get_hardware_capabilities()
    if not _logged_once:
        _logged_once = True
        msg = (
            f"[Hardware Probe] FFmpeg NVENC: {'ENABLED (h264_nvenc)' if caps['nvenc'] else 'UNAVAILABLE (libx264 fallback)'} | "
            f"Faster-Whisper CUDA: {'ENABLED (cuda/float16 via ' + caps['cuda_backend'] + ')' if caps['cuda'] else 'UNAVAILABLE (cpu/int8)'}"
        )
        logger.info(msg)
        print(msg, flush=True)
    return caps


def is_nvenc_available() -> bool:
    return bool(get_hardware_capabilities().get("nvenc"))


def is_cuda_available() -> bool:
    return bool(get_hardware_capabilities().get("cuda"))


def get_whisper_device_config() -> Tuple[str, str]:
    """Return (device, compute_type) for Faster-Whisper."""
    caps = get_hardware_capabilities()
    return caps["whisper_device"], caps["whisper_compute_type"]


def get_video_encoder_args(prefer_gpu: bool = True) -> List[str]:
    """
    Return FFmpeg video encoder arguments.
    Uses h264_nvenc when available and prefer_gpu=True, else libx264.
    """
    if prefer_gpu and is_nvenc_available():
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def run_ffmpeg_with_fallback(
    cmd_gpu: List[str],
    cmd_cpu: List[str],
    timeout: Optional[int] = None,
    prefer_gpu: bool = True,
) -> subprocess.CompletedProcess:
    """
    Run FFmpeg command using GPU (cmd_gpu) if NVENC is available, automatically
    retrying with CPU (cmd_cpu) if NVENC fails at runtime.
    """
    run_kwargs: Dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "creationflags": SUBPROCESS_FLAGS,
    }
    if timeout is not None:
        run_kwargs["timeout"] = timeout

    if prefer_gpu and is_nvenc_available():
        try:
            proc = subprocess.run(cmd_gpu, **run_kwargs)
            if proc.returncode == 0:
                return proc
            logger.warning(
                "FFmpeg NVENC failed (rc=%s), retrying with libx264 CPU fallback.",
                proc.returncode,
            )
        except Exception as exc:
            logger.warning("FFmpeg NVENC exception (%s), retrying with libx264 CPU fallback.", exc)

    return subprocess.run(cmd_cpu, **run_kwargs)
