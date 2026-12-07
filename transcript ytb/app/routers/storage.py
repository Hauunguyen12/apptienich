from fastapi import APIRouter, Form
from fastapi.responses import JSONResponse
from app.core.storage import scan_storage, clean_storage

router = APIRouter(prefix="/api/storage", tags=["Storage"])

@router.get("/stats")
async def get_storage_stats():
    """Scan and return storage usage report across output categories."""
    report = scan_storage()
    return JSONResponse(report)

@router.post("/clean")
async def execute_clean_storage(
    target: str = Form("all"),
    older_than_hours: float = Form(0.0)
):
    """
    Clean storage by target category ('all', 'uploads', 'scenes', 'transcripts')
    and age threshold in hours.
    """
    result = clean_storage(target=target, older_than_hours=older_than_hours)
    # Return updated stats along with cleanup result
    result["updated_stats"] = scan_storage()
    return JSONResponse(result)

@router.post("/quick-clean-uploads")
async def quick_clean_uploads():
    """Quick 1-click clean for heavy temporary uploaded videos."""
    result = clean_storage(target="uploads", older_than_hours=0)
    result["updated_stats"] = scan_storage()
    return JSONResponse(result)

