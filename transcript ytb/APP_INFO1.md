# Video Scene & Transcript Studio — Full App Info

- **Tên ứng dụng:** Video Scene & Transcript Studio
- **Phiên bản:** `2.1.0`
- **Kiến trúc:** FastAPI (Python) + Modular Vanilla ES Modules (`app/static/js/`) & CSS (`app/static/css/`)
- **Địa chỉ mặc định:** `http://127.0.0.1:8765`
- **Thư mục gốc dự án:** `c:\Antigravity\apptienich\transcript ytb\`

---

## 1. Tổng Quan & Công Nghệ

Ứng dụng desktop-web nội bộ dành cho Content Creator, Editor và Researcher, tích hợp các công cụ xử lý video, âm thanh, transcript, chụp web và AI trên một giao diện thống nhất.

- **Backend:** FastAPI, Uvicorn, GZipMiddleware, CORSMiddleware
- **Frontend:** Semantic HTML (`app/templates/index.html`) + Vanilla CSS (`app/static/css/base.css`, `components.css`) + Native ES Modules (`app/static/js/`), Bento Dark Theme (không cần Node.js / Vite / Webpack)
- **Hardware Acceleration (`app/core/hardware.py`):**
  - Tự động dò GPU lúc khởi động (cached singleton): `FFmpeg h264_nvenc` (kiểm tra encoder + test encode `256x256`) và `Faster-Whisper CUDA` (`cuda/float16` qua `ctranslate2` / `torch`).
  - Tự động fallback an toàn về CPU (`libx264` / `cpu/int8`) khi không có GPU hoặc NVENC/CUDA lỗi ở runtime.
- **Persistent Background Job Queue & SSE (`app/core/jobs.py`):**
  - Hàng đợi tác vụ nền lưu bền vững bằng SQLite (`output/jobs.db`, `PRAGMA journal_mode=WAL`) với `ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS)` (mặc định `2`).
  - Tự động đánh dấu các job `running`/`queued` bị gián đoạn khi khởi động lại server (`"Interrupted by server restart"`).
  - Đẩy tiến trình realtime qua Server-Sent Events (`/api/jobs/stream`) bằng `asyncio.Queue` pub/sub.
- **Cross-Module Asset Handoff (`app/core/assets.py`):**
  - Bộ phân giải `asset_ref` thống nhất (`source`, `session_id`, `filename`) kèm kiểm tra chống path-traversal (`is_relative_to`), cho phép chuyển tiếp video/ảnh giữa các tab mà không cần tải xuống hay upload lại.
- **Media & AI Engines:**
  - `FFmpeg` / `ffprobe` (cắt scene, keyframe, cắt video local, xử lý video/audio với NVENC/libx264)
  - `yt-dlp.exe` (tải video & phụ đề từ YouTube / mạng xã hội)
  - `Faster-Whisper` (bóc băng giọng nói AI offline 100%, cache model theo `(model_size, device, compute_type)`)
  - `Playwright` / Chrome CDP (chụp toàn trang web cuộn từ đầu đến cuối, hỗ trợ đăng nhập Chrome)
  - `Modal` (`modal_autocrop.py` — xử lý AutoCrop AI trên GPU serverless)
  - `Gemini` / AI Config (`core/ai_config.json`) cho AI Viral Shorts Studio & Prompt Generator

---

## 2. Cấu Trúc Thư Mục

```text
transcript ytb/
├── app/
│   ├── main.py                      # FastAPI app factory, MIME types (.js/.css), mount static & 12 routers
│   ├── core/
│   │   ├── config.py                # Paths, port (8765), JOBS_DB_PATH, MAX_CONCURRENT_JOBS, auto-cleanup (24h/60m)
│   │   ├── hardware.py              # Dò GPU NVENC/CUDA lúc khởi động & helper FFmpeg fallback
│   │   ├── jobs.py                  # SQLite Job Queue (WAL), ThreadPoolExecutor & SSE pub/sub
│   │   ├── assets.py                # Unified Media Asset Resolver (AssetRef) & chống path-traversal
│   │   ├── storage.py               # Quét dung lượng & dọn rác tự động (daemon)
│   │   ├── ai_config.json           # Cấu hình AI cho AI Clips / Prompts
│   │   ├── modal_config.json        # Cấu hình Modal AutoCrop
│   │   └── watermark_profiles.json  # Profile xóa watermark Gemini
│   ├── routers/                     # 12 API Routers (/api/*)
│   │   ├── scenes.py
│   │   ├── transcripts.py
│   │   ├── whisper.py
│   │   ├── downloader.py
│   │   ├── web_capture.py
│   │   ├── ai_clips.py
│   │   ├── autocrop.py
│   │   ├── watermark.py
│   │   ├── prompts.py
│   │   ├── storage.py
│   │   ├── jobs.py                  # Router /api/jobs (list, detail, cancel, SSE stream)
│   │   └── pipelines.py             # Router /api/pipelines (presets, run)
│   ├── services/                    # Tầng xử lý nghiệp vụ tương ứng
│   │   ├── scene_service.py
│   │   ├── transcript_service.py
│   │   ├── whisper_service.py
│   │   ├── youtube_downloader_service.py
│   │   ├── web_capture_service.py
│   │   ├── ai_clips_service.py
│   │   ├── modal_autocrop_service.py
│   │   ├── watermark_service.py
│   │   ├── prompt_service.py
│   │   └── pipeline_service.py      # Engine chạy chuỗi xử lý đa bước trên Job Queue
│   ├── assets/watermark_templates/  # Template nền xóa watermark (bg_48.png, bg_96.png, ...)
│   ├── static/
│   │   ├── logo.png
│   │   ├── css/
│   │   │   ├── base.css             # CSS variables, reset, Bento Dark Theme
│   │   │   └── components.css       # Cards, buttons, dock tabs, Job Drawer & progress bars
│   │   └── js/
│   │       ├── main.js              # Khởi tạo tabs, phím tắt (1-6, Esc), SSE & modules
│   │       ├── core/
│   │       │   ├── api.js           # apiFetch() chuẩn hóa lỗi & hỗ trợ async_mode=true
│   │       │   ├── bus.js           # EventBus (asset:handoff), ObjectURL lifecycle, batch renderer
│   │       │   └── jobs.js          # SSE client (/api/jobs/stream) + auto-reconnect
│   │       ├── ui/
│   │       │   ├── job_drawer.js    # Floating Job Queue Pill & Drawer (Cancel / Open Result)
│   │       │   └── handoff.js       # Menu "Gửi sang..." (Send to) & Linked Asset chip
│   │       └── modules/             # ES Modules cho từng tính năng
│   │           ├── scenes.js
│   │           ├── transcripts.js
│   │           ├── whisper.js
│   │           ├── downloader.js
│   │           ├── capture.js
│   │           ├── ai_clips.js
│   │           ├── autocrop.js
│   │           ├── watermark.js
│   │           ├── prompts.js
│   │           ├── storage.js
│   │           └── pipelines.js     # Modal & logic 1-Click Preset Pipelines
│   └── templates/index.html         # Semantic HTML shell
├── output/                          # Thư mục xuất dữ liệu (tự động tạo)
│   ├── jobs.db                      # SQLite database lưu lịch sử & trạng thái background jobs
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

## 3. Giao Diện Nền & Luồng Tương Tác Mới

- **Global Job Drawer (`ui/job_drawer.js`):** Nút trạng thái nổi ở góc dưới phải (`#jobFloatingPill`) hiển thị số tác vụ đang chạy. Bấm để mở drawer theo dõi tiến trình realtime (`0-100%`), stage, thời gian chạy, nút **Hủy** (cho job đang chạy/chờ) và **Mở kết quả** (tự chuyển tab và nạp dữ liệu ngay cả sau khi refresh trình duyệt).
- **"Send to..." Cross-Module Handoff (`ui/handoff.js`):** Các thẻ kết quả/lịch sử ở Downloader, Scene Extractor, Web Capture, AutoCrop và Watermark Cleaner có menu **Gửi sang...** để chuyển thẳng `asset_ref` sang tab đích (hiển thị dưới dạng **Linked Asset chip**) mà không cần tải về hay upload lại.
- **1-Click Preset Pipelines (`modules/pipelines.js`):** Nút **Pipelines** trên thanh header mở modal chọn preset, nhập URL/chọn video mẫu/upload/Linked Asset và chạy chuỗi xử lý đa bước ở nền.

---

## 4. Các Module Tính Năng & API Endpoints

> **Lưu ý chung:**
> - Các endpoint nặng hỗ trợ tham số `async_mode=true` (qua query param `?async_mode=true` hoặc form field) để trả về ngay HTTP `202 {"job_id": "...", "status": "queued"}` và chạy trong worker pool; mặc định `async_mode=false` giữ nguyên hành vi đồng bộ.
> - Các endpoint xử lý media hỗ trợ truyền `asset_ref` (JSON string `{"source": "...", "session_id": "...", "filename": "..."}`) thay cho upload file.

### 4.1. Scene & Keyframe Extractor (`/api/scenes`)
Tự động phát hiện và cắt scene / keyframe từ video, hỗ trợ copy ảnh 1-click vào clipboard hoặc tải ZIP.
- `GET /api/scenes/samples` — Liệt kê video mẫu trong `sample_videos/`
- `POST /api/scenes/extract` — Tách scene/keyframe từ video upload, `asset_ref`, video mẫu hoặc URL *(hỗ trợ `async_mode=true`, `asset_ref`)*
- `POST /api/scenes/save-frame` — Lưu 1 frame cụ thể
- `GET /api/scenes/zip/{session_id}` — Tải toàn bộ ảnh scene dạng `.zip`

### 4.2. YouTube Transcript Extractor (`/api/transcripts`)
Bóc băng phụ đề YouTube đơn lẻ hoặc hàng loạt (từ danh sách URL hoặc `links.txt`), lọc câu lặp, xuất text sạch hoặc `.srt`.
- `GET /api/transcripts/saved-links` — Đọc danh sách link lưu trong `links.txt`
- `POST /api/transcripts/fetch` — Lấy transcript đơn lẻ hoặc batch
- `GET /api/transcripts/zip/{session_id}` — Tải kết quả transcript dạng `.zip`

### 4.3. Whisper AI Offline (`/api/whisper`)
Bóc băng giọng nói từ file video/audio local hoặc `asset_ref` bằng Faster-Whisper (tự động chọn CUDA `float16` nếu có, fallback CPU `int8`).
- `POST /api/whisper/transcribe` — Chuyển đổi giọng nói thành văn bản / phụ đề *(hỗ trợ `async_mode=true`, `asset_ref`)*

### 4.4. Social Video Downloader & Local Cutter (`/api/downloader`)
Tải video từ YouTube và các nền tảng mạng xã hội qua `yt-dlp`, quản lý lịch sử tải, cắt video local và gửi sang Whisper để bóc băng.
- `POST /api/downloader/info` — Lấy thông tin metadata video từ URL
- `POST /api/downloader/download` — Tải video *(hỗ trợ `async_mode=true`)*
- `POST /api/downloader/cut-local` — Cắt đoạn video local (dùng NVENC/libx264 khi cần re-encode)
- `GET /api/downloader/history` — Xem lịch sử tải
- `GET /api/downloader/errors` — Xem log lỗi tải
- `GET /api/downloader/file/{session_id}` — Tải/xem file video đã tải
- `POST /api/downloader/transcribe/{session_id}` — Bóc băng trực tiếp video đã tải *(hỗ trợ `async_mode=true`)*
- `DELETE /api/downloader/{session_id}` — Xóa 1 phiên tải
- `POST /api/downloader/batch-delete` — Xóa nhiều phiên tải
- `POST /api/downloader/batch-zip` — Nén nhiều video thành `.zip`
- `POST /api/downloader/clear-all` — Xóa toàn bộ lịch sử tải

### 4.5. Web Full-Page Capture (`/api/capture`)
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

### 4.6. AI Viral Shorts Studio (`/api/ai-clips`)
Phân tích nội dung video để đề xuất các đoạn highlight/viral shorts và tự động cắt clip.
- `GET /api/ai-clips/config` — Lấy cấu hình AI Clips
- `POST /api/ai-clips/config` — Lưu cấu hình AI Clips
- `POST /api/ai-clips/analyze` — Phân tích video tìm đoạn viral *(hỗ trợ `async_mode=true`, `asset_ref`)*
- `POST /api/ai-clips/generate` — Tạo 1 clip short *(hỗ trợ `async_mode=true`, `asset_ref`)*
- `POST /api/ai-clips/batch-generate` — Tạo hàng loạt clip shorts *(hỗ trợ `async_mode=true`, `asset_ref`)*

### 4.7. AutoCrop Modal (`/api/autocrop`)
Tự động crop khung hình (ví dụ: chuyển ngang 16:9 sang dọc 9:16 theo chủ thể) sử dụng GPU serverless trên Modal.
- `GET /api/autocrop/config` — Lấy cấu hình Modal AutoCrop
- `POST /api/autocrop/config` — Cập nhật cấu hình Modal AutoCrop
- `POST /api/autocrop/process` — Gửi video xử lý AutoCrop *(hỗ trợ `async_mode=true`, `asset_ref`)*

### 4.8. Gemini Watermark Remover (`/api/watermark`)
Xóa watermark (logo góc) trên ảnh/video bằng Reverse Alpha Blending, hỗ trợ GPU NVENC.
- `POST /api/watermark/clean` — Xóa watermark cho ảnh/video *(hỗ trợ `async_mode=true`, `asset_ref`)*
- `GET /api/watermark/sample` — Lấy ảnh mẫu
- `GET /api/watermark/sample-video` — Lấy video mẫu
- `GET /api/watermark/file/{session_id}/{filename}` — Truy xuất file kết quả
- `GET /api/watermark/cache-stats` — Thống kê cache watermark
- `DELETE /api/watermark/cache` — Xóa cache watermark

### 4.9. AI Prompt Generator (`/api/prompts`)
Sinh prompt tiếng Anh chuẩn studio cho ComfyUI / AI Video từ cảnh quay hoặc ảnh chụp.
- `POST /api/prompts/generate` — Sinh prompt từ `image_url` hoặc `asset_ref` (`scenes`, `captures`, `watermark_clean`, ...)

### 4.10. Smart Storage & Auto-Cleanup (`/api/storage`)
Quét dung lượng các thư mục `output/*` và tự động dọn file tạm `uploads/` cũ hơn 24 giờ mỗi 60 phút.
- `GET /api/storage/stats` — Thống kê dung lượng từng thư mục
- `POST /api/storage/clean` — Dọn rác theo mục tiêu & thời gian (`24h`, `7d`, `all`)
- `POST /api/storage/quick-clean-uploads` — Xóa nhanh toàn bộ video tạm trong `uploads/`

### 4.11. Background Job Queue & SSE (`/api/jobs`)
Quản lý hàng đợi tác vụ nền SQLite và phát sự kiện tiến trình realtime qua Server-Sent Events (`text/event-stream`).
- `GET /api/jobs` — Liệt kê 50 job gần nhất (mới nhất trước)
- `GET /api/jobs/{job_id}` — Lấy trạng thái, tiến trình (`0-100`) và kết quả của 1 job
- `POST /api/jobs/{job_id}/cancel` — Yêu cầu hủy job đang chờ hoặc đang chạy (cooperative cancellation)
- `GET /api/jobs/stream` — Global SSE stream phát sự kiện `job_update` + heartbeat mỗi 15 giây
- `GET /api/jobs/{job_id}/stream` — SSE stream cho 1 job, tự đóng khi job đạt trạng thái kết thúc (`completed|failed|cancelled`)

### 4.12. 1-Click Preset Pipelines (`/api/pipelines`)
Chạy chuỗi xử lý tự động nhiều bước trong 1 job duy nhất (`type="pipeline:{preset_id}"`), giữ lại kết quả trung gian (`result_json["steps"]`) ngay cả khi bước sau gặp lỗi.
- `GET /api/pipelines/presets` — Lấy danh sách và tùy chọn cấu hình của 3 preset tích hợp:
  1. `social_to_shorts`: Download / Resolve Media → Whisper Transcribe → AI Viral Clips Analyze (tùy chọn tự động cắt Top N clips)
  2. `social_to_vertical`: Download / Resolve Media → Watermark Clean (tùy chọn) → Modal AutoCrop 9:16
  3. `video_to_prompts`: Resolve / Download Video → Scene / Keyframe Extract → AI Prompt Generator cho Top K keyframes
- `POST /api/pipelines/run` — Khởi chạy preset pipeline từ `url`, `asset_ref`, `sample_filename` hoặc `file` upload, trả về HTTP `202 {"job_id": "...", "status": "queued", "preset_id": "..."}`

---

## 5. Cách Vận Hành Nhanh

- **Khởi động app:** Chạy `start_app.bat` (hoặc `start_silent.vbs` để chạy ngầm, hoặc `python run.py` trong thư mục `transcript ytb/`).
- **Dừng app:** Chạy `stop_app.bat`.
- **Chụp trang cần đăng nhập:** Chạy `Mo_Chrome_Dang_Nhap.bat` rồi dùng tính năng Chrome Capture trong tab Web Capture.
- **Deploy AutoCrop GPU:** Chạy `deploy_modal.bat`.
