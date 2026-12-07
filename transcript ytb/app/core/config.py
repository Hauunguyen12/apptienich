import os
import sys
import subprocess
from pathlib import Path

# Windows silent background flags (suppresses console/terminal popups for ffmpeg, yt-dlp, ffprobe)
SUBPROCESS_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# Paths
APP_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = APP_DIR.parent
OUTPUT_DIR = BASE_DIR / "output"
SCENES_DIR = OUTPUT_DIR / "scenes"
TRANSCRIPTS_DIR = OUTPUT_DIR / "transcripts"
UPLOADS_DIR = OUTPUT_DIR / "uploads"
CAPTURES_DIR = OUTPUT_DIR / "captures"
DOWNLOADS_DIR = OUTPUT_DIR / "downloads"
WATERMARK_DIR = OUTPUT_DIR / "watermark_clean"
SAMPLE_VIDEOS_DIR = BASE_DIR / "sample_videos"
LINKS_TXT_PATH = BASE_DIR / "links.txt"
TEMPLATES_DIR = APP_DIR / "templates"
STATIC_DIR = APP_DIR / "static"
YT_DLP_PATH = BASE_DIR / "yt-dlp.exe"

# Ensure all critical folders exist
for p in [SCENES_DIR, TRANSCRIPTS_DIR, UPLOADS_DIR, CAPTURES_DIR, DOWNLOADS_DIR, WATERMARK_DIR, SAMPLE_VIDEOS_DIR, TEMPLATES_DIR]:
    p.mkdir(parents=True, exist_ok=True)

# App Configuration
APP_TITLE = "Video Scene & Transcript Studio"
APP_VERSION = "2.1.0"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

# Smart Storage Management Defaults
AUTO_CLEANUP_HOURS = 24  # Automatically clean temp uploads older than 24h
CLEANUP_INTERVAL_MINUTES = 60  # Check every hour

# Background Job Queue & Worker Pool
JOBS_DB_PATH = OUTPUT_DIR / "jobs.db"
MAX_CONCURRENT_JOBS = int(os.environ.get("MAX_CONCURRENT_JOBS", "2"))

