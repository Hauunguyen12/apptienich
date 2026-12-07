"""
Persistent SQLite Background Job Queue with bounded ThreadPoolExecutor
and thread-safe asyncio.Queue pub/sub for Server-Sent Events (SSE).
"""
import asyncio
import json
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from app.core.config import JOBS_DB_PATH, MAX_CONCURRENT_JOBS

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


class JobCancelledError(Exception):
    """Raised cooperatively by a job when cancellation is requested."""


_db_lock = threading.Lock()
_executor_lock = threading.Lock()
_executor: Optional[ThreadPoolExecutor] = None

_cancelled_lock = threading.Lock()
_cancelled_ids: Set[str] = set()

# SSE subscribers: (asyncio.AbstractEventLoop, asyncio.Queue)
_subs_lock = threading.Lock()
_global_subs: Set[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
_job_subs: Dict[str, Set[Tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    JOBS_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(JOBS_DB_PATH), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _executor_lock:
        if _executor is None:
            workers = max(1, int(MAX_CONCURRENT_JOBS))
            _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="studio-job")
        return _executor


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    payload_raw = d.get("payload_json")
    result_raw = d.get("result_json")
    try:
        d["payload"] = json.loads(payload_raw) if payload_raw else {}
    except Exception:
        d["payload"] = {}
    try:
        d["result"] = json.loads(result_raw) if result_raw else None
    except Exception:
        d["result"] = None
    return d


def _broadcast(job_dict: Dict[str, Any]) -> None:
    """Push a job_update snapshot to all global and per-job SSE subscribers."""
    job_id = job_dict.get("id")
    with _subs_lock:
        targets = list(_global_subs)
        if job_id and job_id in _job_subs:
            targets.extend(list(_job_subs[job_id]))

    for loop, q in targets:
        try:
            if not loop.is_closed():
                loop.call_soon_threadsafe(_safe_put_nowait, q, job_dict)
        except Exception:
            pass


def _safe_put_nowait(q: asyncio.Queue, item: Dict[str, Any]) -> None:
    try:
        q.put_nowait(item)
    except asyncio.QueueFull:
        # Drop oldest if subscriber is slow so we never block
        try:
            q.get_nowait()
            q.put_nowait(item)
        except Exception:
            pass
    except Exception:
        pass


def subscribe_all(loop: asyncio.AbstractEventLoop, maxsize: int = 200) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
    with _subs_lock:
        _global_subs.add((loop, q))
    return q


def unsubscribe_all(loop: asyncio.AbstractEventLoop, q: asyncio.Queue) -> None:
    with _subs_lock:
        _global_subs.discard((loop, q))


def subscribe_job(job_id: str, loop: asyncio.AbstractEventLoop, maxsize: int = 100) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
    with _subs_lock:
        _job_subs.setdefault(job_id, set()).add((loop, q))
    return q


def unsubscribe_job(job_id: str, loop: asyncio.AbstractEventLoop, q: asyncio.Queue) -> None:
    with _subs_lock:
        subs = _job_subs.get(job_id)
        if subs:
            subs.discard((loop, q))
            if not subs:
                _job_subs.pop(job_id, None)


def resolve_async_mode(request: Any, form_async_mode: bool = False) -> bool:
    """Resolve async_mode from either query param (?async_mode=true) or form field."""
    if request is not None:
        q = request.query_params.get("async_mode")
        if q is not None:
            return q.strip().lower() in ("1", "true", "yes", "on")
    return bool(form_async_mode)


def init_job_queue() -> None:
    """Initialize SQLite schema and mark any leftover running/queued jobs as failed."""
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    stage TEXT DEFAULT '',
                    message TEXT DEFAULT '',
                    payload_json TEXT,
                    result_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at DESC)")
            now = _now_iso()
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    error = 'Interrupted by server restart',
                    stage = 'interrupted',
                    message = 'Interrupted by server restart',
                    updated_at = ?
                WHERE status IN ('running', 'queued')
                """,
                (now,),
            )
            conn.commit()
        finally:
            conn.close()
    _get_executor()


def shutdown_job_queue() -> None:
    global _executor
    with _executor_lock:
        if _executor is not None:
            _executor.shutdown(wait=False, cancel_futures=False)
            _executor = None


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return _row_to_dict(row) if row else None
        finally:
            conn.close()


def list_jobs(limit: int = 50) -> List[Dict[str, Any]]:
    safe_limit = max(1, min(200, int(limit)))
    with _db_lock:
        conn = _get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
            return [_row_to_dict(r) for r in rows]
        finally:
            conn.close()


def is_job_cancelled(job_id: str) -> bool:
    with _cancelled_lock:
        if job_id in _cancelled_ids:
            return True
    job = get_job(job_id)
    if job and job.get("status") == "cancelled":
        with _cancelled_lock:
            _cancelled_ids.add(job_id)
        return True
    return False


def update_job_progress(job_id: str, progress: int, stage: str = "", message: str = "") -> Optional[Dict[str, Any]]:
    clamped = max(0, min(100, int(progress)))
    now = _now_iso()
    updated: Optional[Dict[str, Any]] = None
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row or row["status"] in TERMINAL_STATUSES:
                return None
            conn.execute(
                """
                UPDATE jobs
                SET progress = ?, stage = ?, message = ?, updated_at = ?
                WHERE id = ? AND status NOT IN ('completed', 'failed', 'cancelled')
                """,
                (clamped, stage, message, now, job_id),
            )
            conn.commit()
            new_row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if new_row:
                updated = _row_to_dict(new_row)
        finally:
            conn.close()
    if updated:
        _broadcast(updated)
    return updated


def cancel_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _cancelled_lock:
        _cancelled_ids.add(job_id)
    now = _now_iso()
    updated: Optional[Dict[str, Any]] = None
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            if row["status"] not in TERMINAL_STATUSES:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'cancelled',
                        stage = 'cancelled',
                        message = 'Đã hủy tác vụ',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, job_id),
                )
                conn.commit()
                row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            updated = _row_to_dict(row) if row else None
        finally:
            conn.close()
    if updated:
        _broadcast(updated)
    return updated


def save_partial_job_result(job_id: str, result_obj: Any) -> None:
    """Persist intermediate result_json (e.g. completed pipeline steps) without changing status."""
    now = _now_iso()
    result_json = json.dumps(result_obj, ensure_ascii=False, default=str)
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                "UPDATE jobs SET result_json = ?, updated_at = ? WHERE id = ?",
                (result_json, now, job_id),
            )
            conn.commit()
        finally:
            conn.close()


def _mark_job_state(
    job_id: str,
    status: str,
    progress: Optional[int] = None,
    stage: Optional[str] = None,
    message: Optional[str] = None,
    result_obj: Any = None,
    error: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    now = _now_iso()
    updated: Optional[Dict[str, Any]] = None
    with _db_lock:
        conn = _get_conn()
        try:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            if row["status"] == "cancelled" and status != "cancelled":
                return _row_to_dict(row)

            new_progress = row["progress"] if progress is None else max(0, min(100, int(progress)))
            new_stage = row["stage"] if stage is None else stage
            new_msg = row["message"] if message is None else message
            result_json = (
                json.dumps(result_obj, ensure_ascii=False, default=str)
                if result_obj is not None
                else row["result_json"]
            )
            conn.execute(
                """
                UPDATE jobs
                SET status = ?, progress = ?, stage = ?, message = ?,
                    result_json = ?, error = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, new_progress, new_stage, new_msg, result_json, error, now, job_id),
            )
            conn.commit()
            new_row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if new_row:
                updated = _row_to_dict(new_row)
        finally:
            conn.close()
    if updated:
        _broadcast(updated)
    return updated


def submit_job(
    job_type: str,
    payload: Dict[str, Any],
    fn: Callable[[str], Any],
) -> str:
    """
    Persist a new queued job in SQLite and schedule `fn(job_id)` on the bounded worker pool.
    Returns the generated `job_id`.
    """
    init_job_queue()
    job_id = uuid.uuid4().hex[:12]
    now = _now_iso()
    payload_json = json.dumps(payload or {}, ensure_ascii=False, default=str)

    created_dict: Optional[Dict[str, Any]] = None
    with _db_lock:
        conn = _get_conn()
        try:
            conn.execute(
                """
                INSERT INTO jobs (id, type, status, progress, stage, message, payload_json, result_json, error, created_at, updated_at)
                VALUES (?, ?, 'queued', 0, 'queued', 'Đang chờ xử lý...', ?, NULL, NULL, ?, ?)
                """,
                (job_id, job_type, payload_json, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row:
                created_dict = _row_to_dict(row)
        finally:
            conn.close()

    if created_dict:
        _broadcast(created_dict)

    def _worker():
        if is_job_cancelled(job_id):
            return
        _mark_job_state(job_id, status="running", progress=5, stage="running", message="Đang xử lý...")
        try:
            result = fn(job_id)
            if is_job_cancelled(job_id):
                return
            _mark_job_state(
                job_id,
                status="completed",
                progress=100,
                stage="completed",
                message="Hoàn tất",
                result_obj=result,
                error=None,
            )
        except JobCancelledError:
            cancel_job(job_id)
        except Exception as exc:
            if is_job_cancelled(job_id):
                return
            _mark_job_state(
                job_id,
                status="failed",
                stage="failed",
                message=str(exc),
                error=str(exc),
            )

    _get_executor().submit(_worker)
    return job_id
