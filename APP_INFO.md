# Video Scene & Transcript Studio — Full App Info

- **Tên ứng dụng:** Video Scene & Transcript Studio
- **Phiên bản:** `2.1.0`
- **Kiến trúc:** FastAPI (Python) + Single-Page Frontend (`templates/index.html`)
- **Địa chỉ mặc định:** `http://127.0.0.1:8765`
- **Thư mục gốc dự án:** `c:\Antigravity\apptienich\transcript ytb\`

---

## 1. Tổng Quan & Công Nghệ

Ứng dụng desktop-web nội bộ dành cho Content Creator, Editor và Researcher, tích hợp các công cụ xử lý video, âm thanh, transcript, chụp web và AI trên một giao diện thống nhất.

- **Backend:** FastAPI, Uvicorn, GZipMiddleware, CORSMiddleware
- **Frontend:** HTML/CSS/JS thuần (`app/templates/index.html`), Bento Dark Theme
- **Media & AI Engines:**
  - `FFmpeg` / `ffprobe` (cắt scene, keyframe, cắt video local, xử lý video/audio)
  - `yt-dlp.exe` (tải video & phụ đề từ YouTube / mạng xã hội)
  - `Faster-Whisper` (bóc băng giọng nói AI offline 100%)
  - `Playwright` / Chrome CDP (chụp toàn trang web cuộn từ đầu đến cuối, hỗ trợ đăng nhập Chrome)
  - `Modal` (`modal_autocrop.py` — xử lý AutoCrop AI trên GPU serverless)
  - `Gemini` / AI Config (`core/ai_config.json`) cho AI Viral Shorts Studio & Prompt Generator

---

## 2. Cấu Trúc Thư Mục

```text
transcript ytb/
├── app/
│   ├── main.py                      # FastAPI app factory, mount static & 10 routers
│   ├── core/
│   │   ├── config.py                # Paths, port (8765), auto-cleanup rules (24h/60m)
│   │   ├── storage.py               # Quét dung lượng & dọn rác tự động (daemon)
│   │   ├── ai_config.json           # Cấu hình AI cho AI Clips / Prompts
│   │   ├── modal_config.json        # Cấu hình Modal AutoCrop
│   │   └── watermark_profiles.json  # Profile xóa watermark Gemini
│   ├── routers/                     # 10 API Routers (/api/*)
│   │   ├── scenes.py
│   │   ├── transcripts.py
│   │   ├── whisper.py
│   │   ├── downloader.py
│   │   ├── web_capture.py
│   │   ├── ai_clips.py
│   │   ├── autocrop.py
│   │   ├── watermark.py
│   │   ├── prompts.py
│   │   └── storage.py
│   ├── services/                    # Tầng xử lý nghiệp vụ tương ứng
│   │   ├── scene_service.py
│   │   ├── transcript_service.py
│   │   ├── whisper_service.py
│   │   ├── youtube_downloader_service.py
│   │   ├── web_capture_service.py
│   │   ├── ai_clips_service.py
│   │   ├── modal_autocrop_service.py
│   │   ├── watermark_service.py
│   │   └── prompt_service.py
│   ├── assets/watermark_templates/  # Template nền xóa watermark (bg_48.png, bg_96.png, ...)
│   ├── static/                      # Static assets (logo.png)
│   └── templates/index.html         # Giao diện chính
├── output/                          # Thư mục xuất dữ liệu (tự động tạo)
│   ├── scenes/                      # Ảnh scene & file ZIP
│   ├── transcripts/                 # File text / .srt
│   ├── uploads/                     # Video tạm (tự động dọn sau 24h)
│   ├── captures/                    # Ảnh PNG / PDF chụp web
│   ├── downloads/                   # Video tải về
│   └── watermark_clean/             # Ảnh/video đã xóa watermark
├── sample_videos/                   # Video mẫu thử nhanh
├── run.py                           # Khởi động Uvicorn & tự mở trình duyệt
├── start_app.bat                    # Chạy app 1-click trên Windows
├── start_silent.vbs                 # Chạy ngầm không hiện cửa sổ CMD
├── stop_app.bat                     # Dừng server đang chạy
├── deploy_modal.bat                 # Deploy worker AutoCrop lên Modal
├── Mo_Chrome_Dang_Nhap.bat          # Mở Chrome debug port để chụp trang cần đăng nhập
└── yt-dlp.exe                       # Binary yt-dlp
```

---

## 3. Các Module Tính Năng & API Endpoints

### 3.1. Scene & Keyframe Extractor (`/api/scenes`)
Tự động phát hiện và cắt scene / keyframe từ video, hỗ trợ copy ảnh 1-click vào clipboard hoặc tải ZIP.
- `GET /api/scenes/samples` — Liệt kê video mẫu trong `sample_videos/`
- `POST /api/scenes/extract` — Tách scene/keyframe từ video upload hoặc video mẫu
- `POST /api/scenes/save-frame` — Lưu 1 frame cụ thể
- `GET /api/scenes/zip/{session_id}` — Tải toàn bộ ảnh scene dạng `.zip`

### 3.2. YouTube Transcript Extractor (`/api/transcripts`)
Bóc băng phụ đề YouTube đơn lẻ hoặc hàng loạt (từ danh sách URL hoặc `links.txt`), lọc câu lặp, xuất text sạch hoặc `.srt`.
- `GET /api/transcripts/saved-links` — Đọc danh sách link lưu trong `links.txt`
- `POST /api/transcripts/fetch` — Lấy transcript đơn lẻ hoặc batch
- `GET /api/transcripts/zip/{session_id}` — Tải kết quả transcript dạng `.zip`

### 3.3. Whisper AI Offline (`/api/whisper`)
Bóc băng giọng nói từ file video/audio local bằng Faster-Whisper không cần internet.
- `POST /api/whisper/transcribe` — Chuyển đổi giọng nói thành văn bản / phụ đề

### 3.4. Social Video Downloader & Local Cutter (`/api/downloader`)
Tải video từ YouTube và các nền tảng mạng xã hội qua `yt-dlp`, quản lý lịch sử tải, cắt video local và gửi sang Whisper để bóc băng.
- `POST /api/downloader/info` — Lấy thông tin metadata video từ URL
- `POST /api/downloader/download` — Tải video
- `POST /api/downloader/cut-local` — Cắt đoạn video local
- `GET /api/downloader/history` — Xem lịch sử tải
- `GET /api/downloader/errors` — Xem log lỗi tải
- `GET /api/downloader/file/{session_id}` — Tải/xem file video đã tải
- `POST /api/downloader/transcribe/{session_id}` — Bóc băng trực tiếp video đã tải
- `DELETE /api/downloader/{session_id}` — Xóa 1 phiên tải
- `POST /api/downloader/batch-delete` — Xóa nhiều phiên tải
- `POST /api/downloader/batch-zip` — Nén nhiều video thành `.zip`
- `POST /api/downloader/clear-all` — Xóa toàn bộ lịch sử tải

### 3.5. Web Full-Page Capture (`/api/capture`)
Chụp toàn trang web từ URL (hỗ trợ cuộn tải ảnh lazy-load), xuất PNG nét hoặc PDF, cắt lát (slice) ảnh dài, và kết nối Chrome đã đăng nhập.
- `POST /api/capture` — Chụp toàn trang từ URL
- `POST /api/capture/slice` — Cắt ảnh chụp dài thành nhiều phần
- `GET /api/capture/history` — Lịch sử các trang đã chụp
- `DELETE /api/capture/{session_id}` — Xóa 1 phiên chụp
- `GET /api/capture/download/{session_id}/{file_type}` — Tải file PNG/PDF
- `GET /api/capture/chrome-status` — Kiểm tra trạng thái Chrome CDP
- `POST /api/capture/chrome-launch` — Khởi chạy Chrome debug
- `POST /api/capture/chrome-capture` — Chụp tab đang mở trên Chrome
- `POST /api/capture/upload` — Upload ảnh để xử lý/cắt lát

### 3.6. AI Viral Shorts Studio (`/api/ai-clips`)
Phân tích nội dung video để đề xuất các đoạn highlight/viral shorts và tự động cắt clip.
- `GET /api/ai-clips/config` — Lấy cấu hình AI Clips
- `POST /api/ai-clips/config` — Lưu cấu hình AI Clips
- `POST /api/ai-clips/analyze` — Phân tích video tìm đoạn viral
- `POST /api/ai-clips/generate` — Tạo 1 clip short
- `POST /api/ai-clips/batch-generate` — Tạo hàng loạt clip shorts

### 3.7. AutoCrop Modal (`/api/autocrop`)
Tự động crop khung hình (ví dụ: chuyển ngang 16:9 sang dọc 9:16 theo chủ thể) sử dụng GPU serverless trên Modal.
- `GET /api/autocrop/config` — Lấy cấu hình Modal AutoCrop
- `POST /api/autocrop/config` — Cập nhật cấu hình Modal AutoCrop
- `POST /api/autocrop/process` — Gửi video xử lý AutoCrop

### 3.8. Gemini Watermark Remover (`/api/watermark`)
Xóa watermark (logo góc) trên ảnh/video bằng template matching & inpainting.
- `POST /api/watermark/clean` — Xóa watermark cho ảnh/video
- `GET /api/watermark/sample` — Lấy ảnh mẫu
- `GET /api/watermark/sample-video` — Lấy video mẫu
- `GET /api/watermark/file/{session_id}/{filename}` — Truy xuất file kết quả
- `GET /api/watermark/cache-stats` — Thống kê cache watermark
- `DELETE /api/watermark/cache` — Xóa cache watermark

### 3.9. AI Prompt Generator (`/api/prompts`)
Sinh prompt tiếng Anh chuẩn studio cho ComfyUI / AI Video từ cảnh quay hoặc ảnh chụp.
- `POST /api/prompts/generate` — Sinh prompt từ dữ liệu đầu vào

### 3.10. Smart Storage & Auto-Cleanup (`/api/storage`)
Quét dung lượng các thư mục `output/*` và tự động dọn file tạm `uploads/` cũ hơn 24 giờ mỗi 60 phút.
- `GET /api/storage/stats` — Thống kê dung lượng từng thư mục
- `POST /api/storage/clean` — Dọn rác theo mục tiêu & thời gian (`24h`, `7d`, `all`)
- `POST /api/storage/quick-clean-uploads` — Xóa nhanh toàn bộ video tạm trong `uploads/`

---

## 4. Cách Vận Hành Nhanh

- **Khởi động app:** Chạy `start_app.bat` (hoặc `start_silent.vbs` để chạy ngầm, hoặc `python run.py` trong thư mục `transcript ytb/`).
- **Dừng app:** Chạy `stop_app.bat`.
- **Chụp trang cần đăng nhập:** Chạy `Mo_Chrome_Dang_Nhap.bat` rồi dùng tính năng Chrome Capture trong tab Web Capture.
- **Deploy AutoCrop GPU:** Chạy `deploy_modal.bat`.
