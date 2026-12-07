import subprocess
import os
import re
import json
import time
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Dict, Any, List, Optional
from PIL import Image
from playwright.sync_api import sync_playwright

from app.core.config import CAPTURES_DIR

DEVICE_PRESETS = {
    "desktop": {
        "width": 1920,
        "height": 1080,
        "name": "Desktop (1920×1080)",
        "scale": 1,
        "is_mobile": False
    },
    "laptop": {
        "width": 1440,
        "height": 900,
        "name": "MacBook / Laptop (1440×900)",
        "scale": 1,
        "is_mobile": False
    },
    "tablet": {
        "width": 768,
        "height": 1024,
        "name": "Tablet iPad (768×1024)",
        "scale": 2,
        "is_mobile": False
    },
    "mobile": {
        "width": 390,
        "height": 844,
        "name": "Mobile iPhone (390×844)",
        "scale": 2,
        "is_mobile": True
    }
}

USER_AGENTS = {
    "desktop": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "mobile": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
}

def normalize_url(raw_url: str) -> str:
    """Ensure url has a valid http/https scheme."""
    url = raw_url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
    return url

def get_browser_instance(playwright_ctx):
    """Launch best available browser instance with fallback priority."""
    # Priority 1: Google Chrome
    try:
        return playwright_ctx.chromium.launch(channel="chrome", headless=True)
    except Exception:
        pass

    # Priority 2: Built-in Chromium
    try:
        return playwright_ctx.chromium.launch(headless=True)
    except Exception:
        pass

    # Priority 3: Microsoft Edge
    try:
        return playwright_ctx.chromium.launch(channel="msedge", headless=True)
    except Exception as e:
        raise RuntimeError(f"Không thể khởi chạy trình duyệt trên hệ thống: {str(e)}")

def capture_webpage_full(
    url: str,
    device: str = "desktop",
    export_format: str = "png",
    auto_scroll: bool = True,
    hide_popups: bool = True,
    delay_seconds: float = 1.0,
    split_16x9: bool = False
) -> Dict[str, Any]:
    """
    Capture full-page web screenshot and optional PDF export using Playwright.
    """
    target_url = normalize_url(url)
    preset = DEVICE_PRESETS.get(device, DEVICE_PRESETS["desktop"])
    is_mobile = preset.get("is_mobile", False)
    user_agent = USER_AGENTS["mobile"] if is_mobile else USER_AGENTS["desktop"]

    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"cap_{timestamp_str}_{rand_suffix}"
    session_dir = CAPTURES_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    png_path = session_dir / "full_page.png"
    pdf_path = session_dir / "document.pdf"
    meta_path = session_dir / "meta.json"

    with sync_playwright() as p:
        browser = get_browser_instance(p)
        try:
            context = browser.new_context(
                viewport={"width": preset["width"], "height": preset["height"]},
                device_scale_factor=preset["scale"],
                is_mobile=is_mobile,
                has_touch=is_mobile,
                user_agent=user_agent
            )
            page = context.new_page()
            page.set_default_timeout(35000)

            # Navigate to URL
            try:
                page.goto(target_url, wait_until="networkidle", timeout=25000)
            except Exception:
                # If networkidle times out due to persistent sockets/trackers, fallback to load
                page.goto(target_url, wait_until="load", timeout=20000)

            # Enhanced popup & modal suppression (including Facebook/Instagram login overlays)
            if hide_popups:
                try:
                    page.evaluate("""() => {
                        // 1. Click close buttons on dialogs
                        const closeBtnSelectors = [
                            '[aria-label="Đóng"]', '[aria-label="Close"]', '[aria-label="Dismiss"]',
                            'div[aria-label*="Đóng"]', 'div[aria-label*="Close"]'
                        ];
                        closeBtnSelectors.forEach(sel => {
                            document.querySelectorAll(sel).forEach(b => {
                                try { b.click(); } catch(e) {}
                            });
                        });

                        // 2. Hide generic cookie and consent banners
                        const selectors = [
                            '#cookie-banner', '.cookie-banner', '#onetrust-banner-sdk', 
                            '.cmp-banner', '.fc-consent-root', '[id*="cookie"]', 
                            '[class*="cookie"]', '[aria-label*="cookie"]',
                            '[id*="consent"]', '[class*="consent"]', '.modal-backdrop'
                        ];
                        selectors.forEach(sel => {
                            try {
                                document.querySelectorAll(sel).forEach(el => {
                                    el.style.setProperty('display', 'none', 'important');
                                });
                            } catch(e) {}
                        });

                        // 3. Remove Facebook / Instagram login blocking dialogs
                        document.querySelectorAll('div[role="dialog"], div[aria-modal="true"]').forEach(el => {
                            const t = (el.innerText || '');
                            if (t.includes('Xem thêm trên Facebook') || t.includes('Đăng nhập') || t.includes('Log In') || t.includes('See more on Facebook')) {
                                el.remove();
                            }
                        });

                        // 4. Force unlock scroll
                        document.documentElement.style.setProperty('overflow', 'auto', 'important');
                        document.body.style.setProperty('overflow', 'auto', 'important');
                    }""")
                except Exception:
                    pass

            # Auto-scroll to trigger lazy-loaded images (Medium, Substack, landing pages, etc.)
            if auto_scroll:
                try:
                    page.evaluate("""async () => {
                        await new Promise((resolve) => {
                            let totalHeight = 0;
                            const distance = 400;
                            const maxScroll = 25000; // prevent infinite scroll freeze
                            const timer = setInterval(() => {
                                const scrollHeight = document.body.scrollHeight;
                                window.scrollBy(0, distance);
                                totalHeight += distance;
                                if (totalHeight >= scrollHeight || totalHeight >= maxScroll) {
                                    clearInterval(timer);
                                    resolve();
                                }
                            }, 80);
                        });
                    }""")
                    time.sleep(max(0.5, delay_seconds))
                    # Scroll back to top
                    page.evaluate("window.scrollTo(0, 0)")
                    time.sleep(0.3)
                except Exception:
                    pass

            # Extract Page Title
            try:
                raw_title = page.title() or ""
                page_title = re.sub(r'[\\/*?:"<>|]', '', raw_title).strip() or "Web Page"
            except Exception:
                page_title = "Web Page"

            # 1. Capture Full Page PNG
            page.screenshot(path=str(png_path), full_page=True, type="png")

            # 2. Capture PDF if requested
            has_pdf = False
            if export_format in ("pdf", "both"):
                try:
                    page.pdf(path=str(pdf_path), print_background=True, format="A4")
                    has_pdf = pdf_path.exists()
                except Exception:
                    has_pdf = False

        finally:
            browser.close()

    # Measure image pixel dimensions & file size
    with Image.open(png_path) as img:
        img_width, img_height = img.size

    png_size_bytes = png_path.stat().st_size
    png_size_kb = round(png_size_bytes / 1024, 1)
    png_size_mb = round(png_size_bytes / (1024 * 1024), 2)

    pdf_size_kb = round(pdf_path.stat().st_size / 1024, 1) if has_pdf and pdf_path.exists() else None

    result = {
        "success": True,
        "session_id": session_id,
        "url": target_url,
        "title": page_title,
        "device": device,
        "device_name": preset["name"],
        "width": img_width,
        "height": img_height,
        "dimensions": f"{img_width} × {img_height} px",
        "png_size_kb": png_size_kb,
        "png_size_mb": png_size_mb,
        "pdf_size_kb": pdf_size_kb,
        "has_pdf": has_pdf,
        "image_url": f"/captures/{session_id}/full_page.png",
        "pdf_url": f"/captures/{session_id}/document.pdf" if has_pdf else None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    # Automatically split into 16:9 slices if requested
    if split_16x9:
        try:
            slices_data = slice_image_aspect_ratio(
                image_path=png_path,
                aspect_ratio="16:9",
                overlap_last=True
            )
            result["slices_data"] = slices_data
        except Exception as e:
            print(f"Error auto-slicing image: {e}")

    # Save meta.json
    try:
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return result

def slice_image_aspect_ratio(
    image_path: Path,
    aspect_ratio: str = "16:9",
    overlap_last: bool = True
) -> Dict[str, Any]:
    """
    Split a long image into sequential slices matching an aspect ratio (e.g. 16:9).
    aspect_ratio: '16:9', '9:16', '1:1', '4:3'
    Guarantees every slide has the exact aspect ratio frame.
    """
    if not image_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file ảnh: {image_path}")

    ratio_map = {
        "16:9": (16, 9),
        "9:16": (9, 16),
        "1:1": (1, 1),
        "4:3": (4, 3)
    }
    rx, ry = ratio_map.get(aspect_ratio, (16, 9))

    session_dir = image_path.parent
    session_id = session_dir.name
    folder_name = f"slices_{rx}x{ry}"
    slices_dir = session_dir / folder_name
    slices_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(image_path) as img:
        img = img.convert("RGB")
        w, h = img.size

        # Target slice height based on image width
        slice_height = int(round(w * ry / rx))
        if slice_height <= 0 or slice_height > h:
            slice_height = h

        slices = []
        y = 0
        idx = 1

        while y < h:
            y_end = y + slice_height

            if y_end > h:
                if overlap_last and h >= slice_height:
                    # Shift start upward to capture bottom footer cleanly in exact aspect ratio
                    y_start = h - slice_height
                    crop_box = (0, y_start, w, h)
                else:
                    crop_box = (0, y, w, h)
            else:
                crop_box = (0, y, w, y_end)

            slice_img = img.crop(crop_box)
            slice_filename = f"slice_{idx:02d}.png"
            slice_path = slices_dir / slice_filename
            slice_img.save(slice_path, format="PNG", optimize=True)

            slices.append({
                "index": idx,
                "filename": slice_filename,
                "url": f"/captures/{session_id}/{folder_name}/{slice_filename}",
                "dimensions": f"{slice_img.width} × {slice_img.height} px",
                "width": slice_img.width,
                "height": slice_img.height,
                "size_kb": round(slice_path.stat().st_size / 1024, 1)
            })

            if y_end >= h:
                break
            y += slice_height
            idx += 1

        # Build ZIP file containing all slices
        zip_filename = f"{session_id}_slices_{rx}x{ry}.zip"
        zip_path = session_dir / zip_filename
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for s in slices:
                f_path = slices_dir / s["filename"]
                zf.write(f_path, arcname=s["filename"])

        zip_url = f"/captures/{session_id}/{zip_filename}"
        zip_size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)

        slice_result = {
            "success": True,
            "session_id": session_id,
            "aspect_ratio": aspect_ratio,
            "total_slices": len(slices),
            "slice_dimensions": f"{w} × {slice_height} px",
            "slice_width": w,
            "slice_height": slice_height,
            "slices": slices,
            "zip_url": zip_url,
            "zip_size_mb": zip_size_mb
        }

        # Update meta.json if it exists
        meta_path = session_dir / "meta.json"
        if meta_path.exists():
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                meta["slices_data"] = slice_result
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(meta, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

        return slice_result

def list_recent_captures(limit: int = 24) -> List[Dict[str, Any]]:
    """Retrieve list of saved captures sorted by creation date descending."""
    captures = []
    if not CAPTURES_DIR.exists():
        return captures

    for item in CAPTURES_DIR.iterdir():
        if item.is_dir() and item.name.startswith("cap_"):
            meta_file = item / "meta.json"
            png_file = item / "full_page.png"
            if meta_file.exists():
                try:
                    with open(meta_file, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                    captures.append(meta)
                except Exception:
                    continue
            elif png_file.exists():
                stat = png_file.stat()
                captures.append({
                    "success": True,
                    "session_id": item.name,
                    "url": "Website",
                    "title": item.name,
                    "device": "desktop",
                    "device_name": "Desktop (1920×1080)",
                    "width": 1920,
                    "height": 1080,
                    "dimensions": "1920 × 1080 px",
                    "png_size_kb": round(stat.st_size / 1024, 1),
                    "png_size_mb": round(stat.st_size / (1024 * 1024), 2),
                    "has_pdf": (item / "document.pdf").exists(),
                    "image_url": f"/captures/{item.name}/full_page.png",
                    "pdf_url": f"/captures/{item.name}/document.pdf" if (item / "document.pdf").exists() else None,
                    "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime))
                })

    # Sort descending by creation timestamp or session_id
    captures.sort(key=lambda x: x.get("created_at", x.get("session_id", "")), reverse=True)
    return captures[:limit]

def delete_capture_session(session_id: str) -> bool:
    """Delete a captured session folder."""
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', session_id)
    session_dir = CAPTURES_DIR / clean_id
    if session_dir.exists() and session_dir.is_dir():
        shutil.rmtree(session_dir)
        return True
    return False



def check_chrome_debug_status(port: int = 9222) -> Dict[str, Any]:
    """Check if Google Chrome is running with --remote-debugging-port on localhost."""
    import urllib.request
    try:
        req = urllib.request.Request(f"http://localhost:{port}/json/version", headers={"User-Agent": "StudioApp"})
        with urllib.request.urlopen(req, timeout=1.0) as resp:
            ver_data = json.loads(resp.read().decode("utf-8"))
        
        req_list = urllib.request.Request(f"http://localhost:{port}/json/list", headers={"User-Agent": "StudioApp"})
        with urllib.request.urlopen(req_list, timeout=1.5) as resp_list:
            tabs_raw = json.loads(resp_list.read().decode("utf-8"))
        
        tabs = []
        for t in tabs_raw:
            if t.get("type") == "page" and not (t.get("url", "").startswith("devtools://")):
                tabs.append({
                    "id": t.get("id"),
                    "title": t.get("title") or "Tab Chrome",
                    "url": t.get("url", ""),
                    "favicon": t.get("faviconUrl") or ""
                })
        
        return {
            "running": True,
            "port": port,
            "browser": ver_data.get("Browser", "Google Chrome"),
            "tabs_count": len(tabs),
            "tabs": tabs
        }
    except Exception:
        return {
            "running": False,
            "port": port,
            "browser": None,
            "tabs_count": 0,
            "tabs": []
        }

def launch_chrome_debugging(port: int = 9222) -> Dict[str, Any]:
    """Launch Google Chrome with --remote-debugging-port flag."""
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe")
    ]
    target_exe = None
    for p in chrome_paths:
        if p and os.path.exists(p):
            target_exe = p
            break
            
    if not target_exe:
        raise RuntimeError("Không tìm thấy Google Chrome được cài đặt trên máy tính.")

    cmd = [target_exe, f"--remote-debugging-port={port}"]
    creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, creationflags=creation_flags, close_fds=True)
    time.sleep(1.5)
    return check_chrome_debug_status(port)

def capture_from_active_chrome(
    port: int = 9222,
    tab_id: Optional[str] = None,
    auto_scroll: bool = True,
    hide_popups: bool = True,
    delay_seconds: float = 1.0,
    split_16x9: bool = False
) -> Dict[str, Any]:
    """Capture full-page screenshot from user's live Chrome tab (preserving all logged-in cookies/sessions)."""
    status = check_chrome_debug_status(port)
    if not status.get("running"):
        raise RuntimeError(f"Chrome chưa chạy ở chế độ gỡ lỗi (Port {port}). Hãy bấm nút 'Khởi động Chrome Gỡ lỗi' hoặc chạy file 'Mo_Chrome_Dang_Nhap.bat'.")

    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"cap_chrome_{timestamp_str}_{rand_suffix}"
    session_dir = CAPTURES_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    png_path = session_dir / "full_page.png"
    meta_path = session_dir / "meta.json"

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://localhost:{port}")
        try:
            contexts = browser.contexts
            if not contexts:
                raise RuntimeError("Không tìm thấy ngữ cảnh trình duyệt nào trong Chrome đang mở.")
            context = contexts[0]
            pages = context.pages
            if not pages:
                raise RuntimeError("Không tìm thấy tab nào đang mở trong Chrome.")

            target_page = None
            if tab_id:
                for pg in pages:
                    if tab_id in pg.url or getattr(pg, "_guid", "") == tab_id:
                        target_page = pg
                        break

            if not target_page:
                target_page = pages[-1]

            target_url = target_page.url
            raw_title = target_page.title() or "Tab Chrome"
            page_title = re.sub(r'[\\/*?:"<>|]', '', raw_title).strip() or "Tab Chrome"

            if hide_popups:
                try:
                    target_page.evaluate("""() => {
                        document.querySelectorAll('[aria-label="Đóng"], [aria-label="Close"], [aria-label="Dismiss"]').forEach(b => {
                            try { b.click(); } catch(e) {}
                        });
                        document.querySelectorAll('div[role="dialog"], div[aria-modal="true"]').forEach(el => {
                            const t = (el.innerText || '');
                            if (t.includes('Xem thêm trên Facebook') || t.includes('Đăng nhập') || t.includes('Log In')) {
                                el.remove();
                            }
                        });
                        document.documentElement.style.setProperty('overflow', 'auto', 'important');
                        document.body.style.setProperty('overflow', 'auto', 'important');
                    }""")
                except Exception:
                    pass

            if auto_scroll:
                try:
                    target_page.evaluate("""async () => {
                        await new Promise((resolve) => {
                            let totalHeight = 0;
                            const distance = 400;
                            const maxScroll = 30000;
                            const timer = setInterval(() => {
                                const scrollHeight = document.body.scrollHeight;
                                window.scrollBy(0, distance);
                                totalHeight += distance;
                                if (totalHeight >= scrollHeight || totalHeight >= maxScroll) {
                                    clearInterval(timer);
                                    resolve();
                                }
                            }, 70);
                        });
                    }""")
                    time.sleep(max(0.5, delay_seconds))
                    target_page.evaluate("window.scrollTo(0, 0)")
                    time.sleep(0.3)
                except Exception:
                    pass

            target_page.screenshot(path=str(png_path), full_page=True, type="png")
        finally:
            browser.close()

    with Image.open(png_path) as img:
        img_width, img_height = img.size

    png_size_bytes = png_path.stat().st_size
    png_size_kb = round(png_size_bytes / 1024, 1)
    png_size_mb = round(png_size_bytes / (1024 * 1024), 2)

    result = {
        "success": True,
        "session_id": session_id,
        "url": target_url,
        "title": f"[Tab Chrome] {page_title}",
        "device": "desktop_chrome",
        "device_name": "Chrome cá nhân (Đã đăng nhập)",
        "width": img_width,
        "height": img_height,
        "dimensions": f"{img_width} × {img_height} px",
        "png_size_kb": png_size_kb,
        "png_size_mb": png_size_mb,
        "pdf_size_kb": None,
        "has_pdf": False,
        "image_url": f"/captures/{session_id}/full_page.png",
        "pdf_url": None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    if split_16x9:
        try:
            slices_data = slice_image_aspect_ratio(
                image_path=png_path,
                aspect_ratio="16:9",
                overlap_last=True
            )
            result["slices_data"] = slices_data
        except Exception:
            pass

    try:
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return result

def import_uploaded_image_capture(
    file_path: str,
    original_filename: str,
    split_16x9: bool = False
) -> Dict[str, Any]:
    """Import an uploaded or pasted full-page screenshot into CAPTURES_DIR."""
    timestamp_str = time.strftime("%Y%m%d_%H%M%S")
    rand_suffix = uuid.uuid4().hex[:6]
    session_id = f"cap_upload_{timestamp_str}_{rand_suffix}"
    session_dir = CAPTURES_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    png_path = session_dir / "full_page.png"
    meta_path = session_dir / "meta.json"

    with Image.open(file_path) as img:
        img_width, img_height = img.size
        img.convert("RGB").save(png_path, "PNG")

    png_size_bytes = png_path.stat().st_size
    png_size_kb = round(png_size_bytes / 1024, 1)
    png_size_mb = round(png_size_bytes / (1024 * 1024), 2)

    result = {
        "success": True,
        "session_id": session_id,
        "url": "local://uploaded_image",
        "title": f"[Tệp tải lên] {Path(original_filename).stem}",
        "device": "upload",
        "device_name": "Ảnh chụp từ máy / Clipboard",
        "width": img_width,
        "height": img_height,
        "dimensions": f"{img_width} × {img_height} px",
        "png_size_kb": png_size_kb,
        "png_size_mb": png_size_mb,
        "pdf_size_kb": None,
        "has_pdf": False,
        "image_url": f"/captures/{session_id}/full_page.png",
        "pdf_url": None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }

    if split_16x9:
        try:
            slices_data = slice_image_aspect_ratio(
                image_path=png_path,
                aspect_ratio="16:9",
                overlap_last=True
            )
            result["slices_data"] = slices_data
        except Exception:
            pass

    try:
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return result
