import os
import time
import shutil
import threading
from typing import Dict, Any, List
from pathlib import Path
from app.core.config import UPLOADS_DIR, SCENES_DIR, TRANSCRIPTS_DIR, CAPTURES_DIR, DOWNLOADS_DIR, AUTO_CLEANUP_HOURS

def get_dir_size_and_count(dir_path: Path, older_than_hours: float = 0) -> Dict[str, Any]:
    """Calculate total size and file count for a directory, optionally filtered by age."""
    total_size = 0
    file_count = 0
    now = time.time()
    cutoff_time = now - (older_than_hours * 3600) if older_than_hours > 0 else 0

    if not dir_path.exists():
        return {"size_bytes": 0, "size_mb": 0.0, "file_count": 0}

    for root, dirs, files in os.walk(dir_path):
        for f in files:
            fp = os.path.join(root, f)
            try:
                stat = os.stat(fp)
                if older_than_hours == 0 or stat.st_mtime < cutoff_time:
                    total_size += stat.st_size
                    file_count += 1
            except (OSError, FileNotFoundError):
                continue

    return {
        "size_bytes": total_size,
        "size_mb": round(total_size / (1024 * 1024), 2),
        "size_gb": round(total_size / (1024 * 1024 * 1024), 3),
        "file_count": file_count
    }

def scan_storage() -> Dict[str, Any]:
    """Comprehensive storage scanner report across all output categories."""
    uploads_stat = get_dir_size_and_count(UPLOADS_DIR)
    scenes_stat = get_dir_size_and_count(SCENES_DIR)
    transcripts_stat = get_dir_size_and_count(TRANSCRIPTS_DIR)
    captures_stat = get_dir_size_and_count(CAPTURES_DIR)
    downloads_stat = get_dir_size_and_count(DOWNLOADS_DIR)

    # Calculate sub-stats for items older than 24 hours
    uploads_old_24h = get_dir_size_and_count(UPLOADS_DIR, older_than_hours=24)
    scenes_old_24h = get_dir_size_and_count(SCENES_DIR, older_than_hours=24)
    captures_old_24h = get_dir_size_and_count(CAPTURES_DIR, older_than_hours=24)
    downloads_old_24h = get_dir_size_and_count(DOWNLOADS_DIR, older_than_hours=24)

    total_bytes = uploads_stat["size_bytes"] + scenes_stat["size_bytes"] + transcripts_stat["size_bytes"] + captures_stat["size_bytes"] + downloads_stat["size_bytes"]
    total_files = uploads_stat["file_count"] + scenes_stat["file_count"] + transcripts_stat["file_count"] + captures_stat["file_count"] + downloads_stat["file_count"]
    total_mb = round(total_bytes / (1024 * 1024), 2)

    return {
        "total_mb": total_mb,
        "total_formatted": f"{total_mb} MB" if total_mb < 1024 else f"{round(total_mb / 1024, 2)} GB",
        "total_files": total_files,
        "categories": {
            "uploads": {
                "name": "Video Gốc Tạm (Uploads)",
                "description": "Video tải lên hoặc tải từ YouTube để cắt scene. Rất nặng, có thể xóa sau khi đã cắt xong.",
                "size_mb": uploads_stat["size_mb"],
                "file_count": uploads_stat["file_count"],
                "older_than_24h_mb": uploads_old_24h["size_mb"]
            },
            "downloads": {
                "name": "Video Đã Tải & Cắt (Downloads)",
                "description": "Các đoạn video và âm thanh tải từ YouTube.",
                "size_mb": downloads_stat["size_mb"],
                "file_count": downloads_stat["file_count"],
                "older_than_24h_mb": downloads_old_24h["size_mb"]
            },
            "scenes": {
                "name": "Ảnh Scene & File ZIP (Scenes)",
                "description": "Các khung hình đã cắt và file nén ZIP.",
                "size_mb": scenes_stat["size_mb"],
                "file_count": scenes_stat["file_count"],
                "older_than_24h_mb": scenes_old_24h["size_mb"]
            },
            "captures": {
                "name": "Ảnh Chụp Web & PDF (Captures)",
                "description": "Ảnh full-page chụp từ các trang web và tệp PDF xuất ra.",
                "size_mb": captures_stat["size_mb"],
                "file_count": captures_stat["file_count"],
                "older_than_24h_mb": captures_old_24h["size_mb"]
            },
            "transcripts": {
                "name": "Nội Dung Bóc Băng (Transcripts)",
                "description": "File văn bản .txt và phụ đề .srt.",
                "size_mb": transcripts_stat["size_mb"],
                "file_count": transcripts_stat["file_count"],
                "older_than_24h_mb": 0
            }
        }
    }

def clean_storage(target: str = "all", older_than_hours: float = 0) -> Dict[str, Any]:
    """
    Clean storage based on category target and age threshold.
    targets: 'all', 'uploads', 'scenes', 'transcripts'
    older_than_hours: 0 = everything, 24 = >24h, 72 = >3d, 168 = >7d
    """
    now = time.time()
    cutoff_time = now - (older_than_hours * 3600) if older_than_hours > 0 else 0

    target_dirs = []
    if target in ("all", "uploads"):
        target_dirs.append(UPLOADS_DIR)
    if target in ("all", "downloads"):
        target_dirs.append(DOWNLOADS_DIR)
    if target in ("all", "scenes"):
        target_dirs.append(SCENES_DIR)
    if target in ("all", "captures"):
        target_dirs.append(CAPTURES_DIR)
    if target in ("all", "transcripts"):
        target_dirs.append(TRANSCRIPTS_DIR)

    freed_bytes = 0
    deleted_files = 0
    deleted_dirs = 0

    for d in target_dirs:
        if not d.exists():
            continue

        for item in d.iterdir():
            try:
                stat = item.stat()
                is_expired = (older_than_hours == 0) or (stat.st_mtime < cutoff_time)
                
                # Automatically prune empty ghost folders in downloads regardless of cutoff
                if d == DOWNLOADS_DIR and item.is_dir():
                    has_media = any(f.is_file() and f.suffix.lower() in ('.mp4', '.mkv', '.webm', '.mp3', '.zip') for f in item.iterdir())
                    if not has_media:
                        shutil.rmtree(item, ignore_errors=True)
                        deleted_dirs += 1
                        continue

                if is_expired:
                    if item.is_file():
                        sz = stat.st_size
                        item.unlink()
                        freed_bytes += sz
                        deleted_files += 1
                    elif item.is_dir():
                        dir_sz = get_dir_size_and_count(item)["size_bytes"]
                        shutil.rmtree(item)
                        freed_bytes += dir_sz
                        deleted_dirs += 1
            except Exception as e:
                print(f"Error removing {item}: {e}")

    freed_mb = round(freed_bytes / (1024 * 1024), 2)
    return {
        "success": True,
        "freed_mb": freed_mb,
        "freed_formatted": f"{freed_mb} MB" if freed_mb < 1024 else f"{round(freed_mb / 1024, 2)} GB",
        "deleted_files": deleted_files,
        "deleted_dirs": deleted_dirs,
        "target": target,
        "older_than_hours": older_than_hours
    }

def auto_clean_worker():
    """Background worker that silently purges old temporary uploads."""
    while True:
        try:
            time.sleep(3600) # Check every hour
            # Only clean raw uploads older than 24h automatically
            res = clean_storage(target="uploads", older_than_hours=AUTO_CLEANUP_HOURS)
            if res["freed_mb"] > 0:
                print(f"[AutoCleaner] Tự động giải phóng {res['freed_formatted']} từ video tạm cũ.")
        except Exception as e:
            print(f"[AutoCleaner] Lỗi: {e}")

def start_auto_cleanup():
    """Start background auto-cleanup thread daemon."""
    t = threading.Thread(target=auto_clean_worker, daemon=True)
    t.start()

