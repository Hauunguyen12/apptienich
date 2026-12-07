import os
import sys
import mimetypes
from pathlib import Path
from contextlib import asynccontextmanager

# Ensure Windows serves ES modules (.js) with application/javascript
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.core.config import (
    APP_TITLE, APP_VERSION, SCENES_DIR, SAMPLE_VIDEOS_DIR, TEMPLATES_DIR, STATIC_DIR, CAPTURES_DIR, DOWNLOADS_DIR, WATERMARK_DIR
)
from app.core.storage import start_auto_cleanup
from app.core.hardware import log_hardware_capabilities
from app.core.jobs import init_job_queue, shutdown_job_queue
from app.routers import scenes, transcripts, whisper, storage, prompts, web_capture, downloader, autocrop, ai_clips, watermark, jobs, pipelines

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Probe hardware capabilities, initialize SQLite job queue, start auto-cleanup
    log_hardware_capabilities()
    init_job_queue()
    start_auto_cleanup()
    yield
    # Shutdown
    shutdown_job_queue()

app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Mount static asset folders
app.mount("/scenes", StaticFiles(directory=str(SCENES_DIR)), name="scenes")
app.mount("/captures", StaticFiles(directory=str(CAPTURES_DIR)), name="captures")
app.mount("/downloads", StaticFiles(directory=str(DOWNLOADS_DIR)), name="downloads")
app.mount("/watermark-clean", StaticFiles(directory=str(WATERMARK_DIR)), name="watermark-clean")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
if SAMPLE_VIDEOS_DIR.exists():
    app.mount("/sample-media", StaticFiles(directory=str(SAMPLE_VIDEOS_DIR)), name="sample-media")

# Include Modular Feature Routers
app.include_router(scenes.router)
app.include_router(transcripts.router)
app.include_router(whisper.router)
app.include_router(storage.router)
app.include_router(prompts.router)
app.include_router(web_capture.router)
app.include_router(downloader.router)
app.include_router(autocrop.router)
app.include_router(ai_clips.router)
app.include_router(watermark.router)
app.include_router(jobs.router)
app.include_router(pipelines.router)

# Compatibility Aliases for earlier frontend calls
app.include_router(scenes.router, prefix="/api") # /api/sample-videos alias
@app.get("/api/sample-videos", include_in_schema=False)
async def sample_videos_compat():
    return await scenes.list_sample_videos()

@app.get("/api/links-txt", include_in_schema=False)
async def links_txt_compat():
    return await transcripts.get_saved_links()

@app.post("/api/transcript/fetch", include_in_schema=False)
async def transcript_fetch_compat(url: str = None, batch_urls: str = None, lang: str = "en", from_file: bool = False):
    return await transcripts.api_fetch_transcript(url=url, batch_urls=batch_urls, lang=lang, from_file=from_file)

@app.get("/api/transcript/zip/{session_id}", include_in_schema=False)
async def transcript_zip_compat(session_id: str):
    return await transcripts.download_transcript_zip(session_id)

@app.delete("/api/cleanup", include_in_schema=False)
async def cleanup_compat():
    from app.core.storage import clean_storage
    res = clean_storage(target="all", older_than_hours=0)
    return {"success": True, "message": f"Đã giải phóng {res['freed_formatted']}."}

@app.get("/", response_class=HTMLResponse)
async def serve_index():
    index_file = TEMPLATES_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>Trang web đang được tải...</h1>", status_code=200)
    with open(index_file, "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8765, reload=True)
