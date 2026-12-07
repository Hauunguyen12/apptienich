# Video Scene & Transcript Studio 🎬✨

Ứng dụng desktop-web nội bộ dành cho Content Creator, Editor và Researcher:
1. **Cắt Scene / Keyframe (`Scenes`)**: Tách cảnh thông minh, frame đầu/cuối, theo FPS hoặc mốc thời gian; copy ảnh 1-click vào Clipboard hoặc tải ZIP.
2. **Tải & Cắt Video (`Downloader`)**: Tải video từ YouTube, TikTok, Facebook, Instagram qua `yt-dlp`, cắt nhanh hoặc cắt chính xác từng frame.
3. **Bóc Băng Phụ Đề (`Transcripts`)**: Lấy phụ đề đa nền tảng, lọc câu lặp, xuất text sạch hoặc `.srt`.
4. **Whisper AI Offline (`Whisper`)**: Bóc băng giọng nói không cần internet với Faster-Whisper (tự động dùng CUDA `float16` nếu có GPU NVIDIA, fallback CPU `int8`).
5. **Chụp Toàn Trang Web (`Web Capture`)**: Chụp cuộn từ đầu đến chân trang bằng Playwright / Chrome CDP, xuất PNG/PDF và cắt lát 16:9.
6. **Xóa Watermark Gemini / Veo (`Watermark`)**: Khôi phục điểm ảnh bằng Reverse Alpha Blending, hỗ trợ GPU NVENC.
7. **AI Viral Shorts & AutoCrop 9:16**: Phân tích highlight viral bằng Gemini AI và crop dọc 9:16 trên Modal GPU.
8. **Global Job Queue (SSE) & 1-Click Pipelines**: Chạy tác vụ nặng ở nền (`output/jobs.db`), theo dõi tiến trình realtime, chuyển tiếp asset giữa các tab (**Gửi sang...**) không cần tải/upload lại.

---

## 🚀 Cài Đặt & Chạy Trên Máy Mới

### 1. Yêu cầu hệ thống
- **Python 3.10+** (khuyên dùng Python 3.11 – 3.13)
- **FFmpeg** đã cài và thêm vào `PATH` (nếu có GPU NVIDIA, FFmpeg `h264_nvenc` và Faster-Whisper CUDA sẽ tự động kích hoạt).

### 2. Cài đặt thư viện
```powershell
pip install -r requirements.txt
```
Nếu dùng tính năng **Chụp Web**, cài thêm trình duyệt Playwright:
```powershell
playwright install chromium
```
*(Tùy chọn cho Windows)*: Tải `yt-dlp.exe` đặt vào thư mục gốc dự án nếu muốn dùng bản binary độc lập.

### 3. Khởi chạy ứng dụng
- **Windows:** Double-click `start_app.bat` (hoặc chạy `python run.py`).
- Trình duyệt sẽ tự động mở tại `http://127.0.0.1:8765`.

---

## 🤖 Cấu Hình AI & GPU Cloud (Cho Người Dùng Mới)

Vì lý do bảo mật, repo không kèm API Key hay Endpoint cá nhân. Sau khi mở app trên trình duyệt, bạn cấu hình nhanh như sau:

1. **Gemini API Key (cho AI Viral Shorts & Prompt Generator):**
   - Lấy key miễn phí tại [Google AI Studio](https://aistudio.google.com/).
   - Mở modal **AI Viral Shorts** (hoặc **AI Prompts**) trên giao diện web → dán Key vào ô cấu hình và bấm **Lưu** (app tự lưu cục bộ vào `app/core/ai_config.json`, không bị đẩy lên Git).
   - *Lưu ý:* Nếu chưa nhập Gemini Key, app vẫn chạy bình thường bằng bộ phân tích Heuristic / Local CV tích hợp sẵn.
2. **Modal GPU AutoCrop 9:16 (tùy chọn):**
   - Nếu muốn dùng AutoCrop trên GPU serverless của Modal.com, cài `modal` (`pip install modal`), đăng nhập (`modal setup`) rồi chạy `deploy_modal.bat`.
   - Dán Endpoint URL nhận được vào modal **AutoCrop 9:16** trên giao diện web để lưu cục bộ vào `app/core/modal_config.json`.

---

## 📁 Tài Liệu Chi Tiết
Xem cấu trúc thư mục, danh sách API endpoints (`/api/*`) và kiến trúc hệ thống tại [APP_INFO1.md](APP_INFO1.md).
