import asyncio
import json
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.core.jobs import (
    TERMINAL_STATUSES,
    cancel_job,
    get_job,
    list_jobs,
    subscribe_all,
    subscribe_job,
    unsubscribe_all,
    unsubscribe_job,
)

router = APIRouter(prefix="/api/jobs", tags=["Background Jobs"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _format_sse(event_name: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event_name}\ndata: {payload}\n\n"


@router.get("")
async def api_list_jobs(limit: int = Query(50, ge=1, le=200)):
    """List latest background jobs (newest first)."""
    jobs = list_jobs(limit=limit)
    return JSONResponse({"jobs": jobs, "count": len(jobs)})


@router.get("/stream")
async def api_stream_all_jobs(request: Request):
    """Global Server-Sent Events stream emitting job_update events + 15s heartbeats."""
    loop = asyncio.get_running_loop()
    queue = subscribe_all(loop)

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    job_update = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse("job_update", job_update)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            unsubscribe_all(loop, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get("/{job_id}")
async def api_get_job(job_id: str):
    """Get a single job state and result."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return JSONResponse(job)


@router.post("/{job_id}/cancel")
async def api_cancel_job(job_id: str):
    """Request cooperative cancellation of a queued or running job."""
    job = cancel_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return JSONResponse({"success": True, "job": job})


@router.get("/{job_id}/stream")
async def api_stream_single_job(job_id: str, request: Request):
    """SSE stream for a single job that closes automatically on terminal state."""
    loop = asyncio.get_running_loop()
    queue = subscribe_job(job_id, loop)

    initial = get_job(job_id)
    if not initial:
        unsubscribe_job(job_id, loop, queue)
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            yield _format_sse("job_update", initial)
            if initial.get("status") in TERMINAL_STATUSES:
                return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    job_update = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _format_sse("job_update", job_update)
                    if job_update.get("status") in TERMINAL_STATUSES:
                        break
                except asyncio.TimeoutError:
                    current = get_job(job_id)
                    if current and current.get("status") in TERMINAL_STATUSES:
                        yield _format_sse("job_update", current)
                        break
                    yield ": heartbeat\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            unsubscribe_job(job_id, loop, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
