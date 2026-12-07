import os
import cv2
import numpy as np
from PIL import Image
from typing import Dict, Any, Optional

def analyze_scene_image(image_path: str) -> Dict[str, Any]:
    """
    Perform local computer vision analysis on scene image:
    Brightness, contrast, edge density, dominant colors, and composition.
    """
    if not os.path.exists(image_path):
        return {}

    img_bgr = cv2.imread(image_path)
    if img_bgr is None:
        return {}

    h, w, _ = img_bgr.shape
    aspect_ratio = round(w / h, 2)
    
    # Grayscale for luminance & contrast
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    mean_brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    
    # Edge density via Canny
    edges = cv2.Canny(gray, 100, 200)
    edge_density = float(np.sum(edges > 0) / (h * w))

    # Lighting mood classification
    if mean_brightness < 70:
        lighting_style = "low-key dramatic lighting, deep shadows, moody chiaroscuro"
    elif mean_brightness > 180:
        lighting_style = "high-key studio lighting, bright clean ambiance, minimal shadows"
    else:
        lighting_style = "balanced commercial studio lighting, soft diffused highlights, professional rim light"

    # Shot scale classification
    if edge_density > 0.15:
        composition = "intricate detailed close-up shot, sharp focus on subject textures and details"
    elif edge_density < 0.05:
        composition = "clean minimalist product composition, shallow depth of field, creamy bokeh background"
    else:
        composition = "medium commercial product shot, cinematic framing, centered rule-of-thirds alignment"

    # Color palette estimation
    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    img_small = cv2.resize(img_rgb, (50, 50))
    avg_color = np.mean(img_small, axis=(0, 1))
    
    r, g, b = avg_color
    if r > g and r > b:
        color_tone = "warm color grading, golden hour undertones, rich amber hues"
    elif b > r and b > g:
        color_tone = "cool cinematic blue grading, modern high-tech tungsten aesthetic"
    elif abs(r - g) < 15 and abs(g - b) < 15:
        color_tone = "neutral clean editorial color palette, authentic natural tones"
    else:
        color_tone = "vibrant commercial color grading, high dynamic range, punchy contrast"

    return {
        "width": w,
        "height": h,
        "aspect_ratio": aspect_ratio,
        "orientation": "vertical 9:16" if h > w else ("square 1:1" if h == w else "horizontal 16:9"),
        "brightness": round(mean_brightness, 1),
        "contrast": round(contrast, 1),
        "lighting_style": lighting_style,
        "composition": composition,
        "color_tone": color_tone
    }

def generate_comfyui_prompt(
    image_path: str,
    style_preset: str = "commercial",
    target_engine: str = "flux",
    custom_subject: Optional[str] = None,
    api_key: Optional[str] = None
) -> Dict[str, Any]:
    """
    Generate tailored prompts for ComfyUI / SDXL / Flux / Midjourney / AI Video.
    If Gemini API key is provided, uses Gemini Vision for deep multimodal prompt crafting;
    otherwise uses the smart local CV analysis engine.
    """
    # 1. Try Gemini Vision if API key provided or available in env
    gemini_key = api_key or os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel("gemini-1.5-flash")
            
            pil_img = Image.open(image_path)
            sys_instruction = (
                "You are an expert AI prompt engineer specializing in ComfyUI, SDXL, Flux.1, and Midjourney v6. "
                "Analyze this image from a commercial product video/advertisement. "
                "Generate a professional, highly detailed positive prompt in English for image/video generation. "
                "Describe the subject, exact lighting, camera lens (e.g. 85mm f/1.4, macro), texture, background, color palette, and mood. "
                "Format output strictly as JSON with keys: 'positive_prompt', 'negative_prompt', 'camera_motion_prompt', 'subject_summary'."
            )
            response = model.generate_content([sys_instruction, pil_img])
            text = response.text.strip()
            
            # Clean JSON formatting if wrapped in code blocks
            import json, re
            json_match = re.search(r"\{.*\}", text, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group(0))
                data["engine_used"] = "Gemini Vision AI"
                return data
        except Exception as e:
            print(f"Gemini vision error, falling back to local engine: {e}")

    # 2. Local Computer Vision & Cinematic Prompt Engine
    cv_info = analyze_scene_image(image_path)
    
    lighting = cv_info.get("lighting_style", "studio lighting, soft diffused highlights")
    comp = cv_info.get("composition", "medium commercial shot, shallow depth of field")
    colors = cv_info.get("color_tone", "cinematic commercial color grading")
    orientation = cv_info.get("orientation", "horizontal 16:9")

    # Subject insertion
    subject = custom_subject.strip() if custom_subject and custom_subject.strip() else "commercial product presentation, premium craftsmanship, high-end commercial visual"

    # Style presets tuning
    if style_preset == "ugc":
        preset_tags = "authentic UGC aesthetic, filmed on iPhone 15 Pro, handheld natural camera movement, authentic lifestyle setting, natural unedited lighting, real user interaction"
        negative_tags = "over-edited, studio glamour, 3d render, cartoon, artificial, plastic skin, uncanny valley, watermark, logo"
        camera_motion = "subtle handheld breathing motion, natural organic pan, slight vertical camera shift"
    elif style_preset == "cinematic":
        preset_tags = "cinematic film still, 35mm anamorphic lens, beautiful bokeh, subtle natural film grain, Arri Alexa Mini LF footage, cinematic color grading, masterwork cinematography"
        negative_tags = "cheap digital video, flat lighting, oversaturated, amateur framing, blurry, distorted, watermark, text"
        camera_motion = "slow cinematic dolly in, smooth slider motion, dynamic rack focus from foreground to subject"
    elif style_preset == "macro":
        preset_tags = "extreme macro photography, 100mm f/2.8 macro lens, razor-sharp micro details, tactile material textures, shallow depth of field, studio strobe illumination"
        negative_tags = "blurry, low resolution, noise, compression artifacts, flat, out of focus, distorted geometry"
        camera_motion = "micro slow zoom, subtle rotational orbit around product details, smooth optical tracking"
    else: # commercial
        preset_tags = "high-end commercial product photography, 85mm f/1.4 lens, clean advertising aesthetic, 8k resolution, photorealistic, pristine studio background, octanerender quality"
        negative_tags = "low quality, jpeg artifacts, blurry, deformed, cartoon, oversaturated, watermark, bad lighting, cropped"
        camera_motion = "elegant smooth turntable rotation, slow steady push-in, soft parallax movement, 4k 60fps"

    positive_prompt = (
        f"{subject}, {comp}, {lighting}, {colors}, {preset_tags}, "
        f"hyperrealistic, photorealistic, masterwork, 8k uhd, dslr quality"
    )

    return {
        "engine_used": "Local Smart Vision Engine",
        "subject_summary": subject,
        "style_preset": style_preset,
        "target_engine": target_engine,
        "positive_prompt": positive_prompt,
        "negative_prompt": negative_tags,
        "camera_motion_prompt": camera_motion,
        "visual_metrics": cv_info
    }

