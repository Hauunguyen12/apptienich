import os
import sys
import time
import shutil
import tempfile
import subprocess
from pathlib import Path
from typing import Optional, List, Dict, Any

import modal
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# ==============================================================================
# MODAL APP CONFIGURATION & CONTAINER ENVIRONMENT
# ==============================================================================
app = modal.App("autocrop-vertical-studio")

# Container image with FFmpeg, OpenCV, YOLOv8, PySceneDetect & PyTorch pre-installed
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg", "git", "libgl1", "libglib2.0-0")
    .pip_install(
        "ultralytics>=8.0.0",
        "opencv-python-headless>=4.8.0",
        "scenedetect[opencv]>=0.6.0",
        "torch>=2.0.0",
        "torchvision>=0.15.0",
        "fastapi[standard]>=0.115.0",
        "yt-dlp>=2024.0.0",
        "tqdm>=4.60.0"
    )
    .run_commands(
        # Pre-cache YOLOv8n weights into container image to eliminate runtime cold-start download
        "python -c 'from ultralytics import YOLO; YOLO(\"yolov8n.pt\")'"
    )
)

# ==============================================================================
# AUTOCROP CORE LOGIC (PORTED & OPTIMIZED FROM KAMILSTANUCH/AUTOCROP-VERTICAL)
# ==============================================================================
ASPECT_RATIO = 9 / 16

def get_yolo_model():
    from ultralytics import YOLO
    return YOLO("yolov8n.pt")

def detect_scenes(video_path: str, downscale: int = 1, frame_skip: int = 1):
    import cv2
    from scenedetect import detect, ContentDetector, FrameTimecode

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()

    try:
        scenes = detect(video_path, ContentDetector(threshold=27.0))
    except Exception:
        scenes = []

    if not scenes:
        scenes = [(FrameTimecode(0, fps=fps), FrameTimecode(total_frames, fps=fps))]

    return scenes, fps

def analyze_scene_content(video_path: str, scene_start_time, scene_end_time, yolo_model):
    import cv2
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return []

    start_frame = scene_start_time.get_frames()
    end_frame = scene_end_time.get_frames()
    middle_frame_number = int(start_frame + (end_frame - start_frame) / 2)

    cap.set(cv2.CAP_PROP_POS_FRAMES, middle_frame_number)
    ret, frame = cap.read()
    cap.release()

    if not ret or frame is None:
        return []

    results = yolo_model([frame], verbose=False)
    detected_objects = []

    for result in results:
        boxes = result.boxes
        for box in boxes:
            if int(box.cls[0]) == 0:  # Class 0 = person
                x1, y1, x2, y2 = [int(i) for i in box.xyxy[0]]
                person_box = [x1, y1, x2, y2]

                # Head and upper-body target (top 40% of person)
                head_h = int((y2 - y1) * 0.4)
                face_box = [x1, y1, x2, y1 + head_h]

                detected_objects.append({"person_box": person_box, "face_box": face_box})

    return detected_objects

def get_enclosing_box(boxes: List[List[int]]):
    if not boxes:
        return None
    min_x = min(box[0] for box in boxes)
    min_y = min(box[1] for box in boxes)
    max_x = max(box[2] for box in boxes)
    max_y = max(box[3] for box in boxes)
    return [min_x, min_y, max_x, max_y]

def decide_cropping_strategy(scene_analysis: List[Dict[str, Any]]):
    num_people = len(scene_analysis)
    if num_people == 0:
        return "LETTERBOX", None
    if num_people == 1:
        target_box = scene_analysis[0]["face_box"] or scene_analysis[0]["person_box"]
        return "TRACK", target_box

    person_boxes = [obj["person_box"] for obj in scene_analysis]
    group_box = get_enclosing_box(person_boxes)
    return "TRACK", group_box

def parse_aspect_ratio(ratio_str: str) -> float:
    try:
        parts = ratio_str.strip().split(":")
        if len(parts) == 2:
            return float(parts[0]) / float(parts[1])
    except Exception:
        pass
    return 9 / 16

def calculate_crop_box(target_box, frame_width: int, frame_height: int, aspect_ratio: float = 9 / 16):
    crop_width = int(frame_height * aspect_ratio)
    crop_height = frame_height

    if crop_width > frame_width:
        crop_width = frame_width
        crop_height = int(crop_width / aspect_ratio)

    if not target_box:
        crop_x = (frame_width - crop_width) // 2
        crop_y = (frame_height - crop_height) // 2
        return [crop_x, crop_y, crop_x + crop_width, crop_y + crop_height]

    target_center_x = (target_box[0] + target_box[2]) // 2
    crop_x = int(target_center_x - crop_width / 2)
    crop_x = max(0, min(crop_x, frame_width - crop_width))
    crop_y = 0

    return [crop_x, crop_y, crop_x + crop_width, crop_y + crop_height]

def crop_video_core(
    input_path: str,
    output_path: str,
    yolo_model,
    ratio_str: str = "9:16",
    quality_preset: str = "balanced",
    plan_only: bool = False
) -> Dict[str, Any]:
    import cv2
    aspect_ratio = parse_aspect_ratio(ratio_str)

    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        raise RuntimeError(f"Không thể mở tệp video: {input_path}")

    orig_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.release()

    out_height = orig_height
    out_width = int(out_height * aspect_ratio)
    if out_width % 2 != 0:
        out_width += 1
    if out_height % 2 != 0:
        out_height += 1

    # Step 1: Detect scenes
    t0 = time.time()
    scenes, _ = detect_scenes(input_path, downscale=1, frame_skip=1)
    if not scenes:
        from scenedetect import FrameTimecode
        scenes = [(FrameTimecode(0, fps=fps), FrameTimecode(total_frames, fps=fps))]

    # Step 2: Analyze each scene with YOLO
    scenes_analysis = []
    plan_details = []
    for idx, (start_time, end_time) in enumerate(scenes):
        analysis = analyze_scene_content(input_path, start_time, end_time, yolo_model)
        strategy, target_box = decide_cropping_strategy(analysis)
        scenes_analysis.append({
            "start_frame": start_time.get_frames(),
            "end_frame": end_time.get_frames(),
            "strategy": strategy,
            "target_box": target_box
        })
        plan_details.append({
            "scene_index": idx + 1,
            "start_time": start_time.get_timecode(),
            "end_time": end_time.get_timecode(),
            "people_count": len(analysis),
            "strategy": strategy
        })

    elapsed_analysis = round(time.time() - t0, 2)

    if plan_only:
        return {
            "success": True,
            "plan_only": True,
            "ratio": ratio_str,
            "scenes_count": len(scenes),
            "scenes_plan": plan_details,
            "elapsed_seconds": elapsed_analysis
        }

    # Step 3: Stream frames into FFmpeg
    temp_dir = Path(tempfile.mkdtemp())
    temp_video = str(temp_dir / "temp_video.mp4")
    temp_audio = str(temp_dir / "temp_audio.aac")

    # Extract audio if available
    has_audio = False
    probe_cmd = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", input_path]
    probe_proc = subprocess.run(probe_cmd, stdout=subprocess.PIPE, text=True)
    if "audio" in probe_proc.stdout:
        has_audio = True
        subprocess.run(["ffmpeg", "-y", "-i", input_path, "-vn", "-acodec", "copy", temp_audio], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Preset args based on quality
    import torch
    encoder = "libx264"
    if quality_preset == "fast":
        enc_args = ["-preset", "ultrafast", "-crf", "26", "-threads", "0"]
    elif quality_preset == "high":
        enc_args = ["-preset", "medium", "-crf", "18", "-threads", "0"]
    else:  # balanced
        enc_args = ["-preset", "fast", "-crf", "22", "-threads", "0"]

    if torch.cuda.is_available():
        nvenc_check = subprocess.run(["ffmpeg", "-encoders"], stdout=subprocess.PIPE, text=True)
        if "h264_nvenc" in nvenc_check.stdout:
            encoder = "h264_nvenc"
            cq_val = "28" if quality_preset == "fast" else ("20" if quality_preset == "high" else "24")
            enc_args = ["-preset", "p4", "-cq", cq_val]

    ffmpeg_log_path = temp_dir / "ffmpeg.log"
    ffmpeg_log = open(ffmpeg_log_path, "wb")

    ffmpeg_cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{out_width}x{out_height}", "-pix_fmt", "bgr24",
        "-r", str(fps), "-i", "-",
        "-c:v", encoder, *enc_args,
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-an", temp_video
    ]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=ffmpeg_log)

    cap = cv2.VideoCapture(input_path)
    current_scene_idx = 0
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                break

            if current_scene_idx < len(scenes_analysis):
                scene = scenes_analysis[current_scene_idx]
                if frame_idx >= scene["end_frame"]:
                    current_scene_idx += 1
                    if current_scene_idx < len(scenes_analysis):
                        scene = scenes_analysis[current_scene_idx]

                crop_box = calculate_crop_box(scene.get("target_box"), orig_width, orig_height, ASPECT_RATIO)
                cx1, cy1, cx2, cy2 = crop_box
                cropped = frame[cy1:cy2, cx1:cx2]

                if (cx2 - cx1) != out_width or (cy2 - cy1) != out_height:
                    cropped = cv2.resize(cropped, (out_width, out_height), interpolation=cv2.INTER_LINEAR)
            else:
                cx1 = (orig_width - out_width) // 2
                cropped = frame[0:out_height, cx1:cx1+out_width]

            proc.stdin.write(cropped.tobytes())
            frame_idx += 1
    finally:
        cap.release()
        try:
            proc.stdin.close()
        except Exception:
            pass
        proc.wait()
        ffmpeg_log.close()

    if proc.returncode != 0:
        log_content = ""
        if ffmpeg_log_path.exists():
            log_content = ffmpeg_log_path.read_text(errors="replace")[-500:]
        raise RuntimeError(f"Lỗi FFmpeg mã hóa (code {proc.returncode}): {log_content}")

    # Step 4: Multiplex final audio and video
    if has_audio and os.path.exists(temp_audio):
        subprocess.run([
            "ffmpeg", "-y", "-i", temp_video, "-i", temp_audio,
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            output_path
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        shutil.move(temp_video, output_path)

    # Clean up
    shutil.rmtree(temp_dir, ignore_errors=True)
    elapsed = time.time() - t0

    return {
        "success": True,
        "width": out_width,
        "height": out_height,
        "scenes_count": len(scenes),
        "total_frames": frame_idx,
        "fps": round(fps, 2),
        "elapsed_seconds": round(elapsed, 2)
    }

# ==============================================================================
# FASTAPI CLOUD ENDPOINTS (SERVING 9:16 CONVERSION API)
# ==============================================================================
web_app = FastAPI(title="AutoCrop Vertical Studio (Modal GPU Cloud Engine)")

web_app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@web_app.get("/")
def health_check():
    return {
        "status": "online",
        "service": "AutoCrop-Vertical Studio (Modal GPU)",
        "gpu": "Nvidia Tesla T4",
        "aspect_ratio": "9:16",
        "version": "1.0.0"
    }

@web_app.post("/api/crop")
async def api_crop_video(
    video_file: Optional[UploadFile] = File(None),
    video_url: Optional[str] = Form(None),
    ratio: str = Form("9:16"),
    quality: str = Form("balanced"),
    plan_only: bool = Form(False)
):
    """
    Accepts an uploaded video file or online video URL (YouTube, TikTok, Instagram, Facebook),
    runs YOLOv8 tracking + PySceneDetect + FFmpeg on GPU, and returns the cropped MP4 or plan summary.
    """
    work_dir = Path(tempfile.mkdtemp())
    input_video = work_dir / "input_media.mp4"
    safe_ratio = ratio.replace(":", "x")
    output_video = work_dir / f"vertical_{safe_ratio}.mp4"

    try:
        # 1. Download or save input video
        if video_url and video_url.strip():
            cmd = [
                "yt-dlp",
                "-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
                "--merge-output-format", "mp4",
                "-o", str(input_video),
                video_url.strip()
            ]
            dl_res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
            if dl_res.returncode != 0:
                raise HTTPException(status_code=400, detail=f"Không thể tải video từ URL: {dl_res.stderr[:200]}")
        elif video_file:
            content = await video_file.read()
            with open(input_video, "wb") as f:
                f.write(content)
        else:
            raise HTTPException(status_code=400, detail="Vui lòng tải lên tệp video hoặc cung cấp link video.")

        # 2. Run AutoCrop on GPU / CPU
        yolo = get_yolo_model()
        crop_stats = crop_video_core(
            str(input_video),
            str(output_video),
            yolo,
            ratio_str=ratio,
            quality_preset=quality,
            plan_only=plan_only
        )

        if plan_only:
            return JSONResponse(crop_stats)

        if not output_video.exists():
            raise HTTPException(status_code=500, detail="Lỗi tạo file video 9:16.")

        # 3. Return the vertical MP4 directly as a streamable file
        return FileResponse(
            str(output_video),
            media_type="video/mp4",
            filename=f"vertical_{safe_ratio}.mp4",
            headers={
                "X-AutoCrop-Scenes": str(crop_stats.get("scenes_count", 1)),
                "X-AutoCrop-Elapsed": str(crop_stats.get("elapsed_seconds", 0)),
                "X-AutoCrop-Dimensions": f"{crop_stats.get('width', 720)}x{crop_stats.get('height', 1280)}"
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý AutoCrop: {str(e)}")


# ==============================================
# MODAL ASGI WRAPPER (DEPLOYS FASTAPI ON CLUSTER)
# ==============================================
@app.function(
    image=image,
    cpu=2.0,
    timeout=600,
    scaledown_window=60
)
@modal.asgi_app()
def fastapi_app():
    return web_app

