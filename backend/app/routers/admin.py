from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from typing import List

from app.database import supabase
from app.parser.pipeline import process_pdf
from app.models import UploadResult, PartUpdate

router = APIRouter(prefix="/api/admin", tags=["admin"])

# NOTE: add real auth here (Supabase Auth JWT verification / role check).
# Left as a stub dependency so you can wire up your auth provider.
def require_admin():
    return True


@router.post("/upload", response_model=List[UploadResult], dependencies=[Depends(require_admin)])
async def upload_pdfs(files: List[UploadFile] = File(...)):
    """
    Bulk upload endpoint. Accepts many PDFs in one request, processes each
    one synchronously through the pipeline (extract -> parse -> save).
    For very large batches, swap this for a background task queue
    (e.g. FastAPI BackgroundTasks or Celery) and return upload_ids the
    client can poll for status.
    """
    results = []
    for f in files:
        if f.content_type != "application/pdf":
            results.append(UploadResult(
                upload_id="", filename=f.filename, status="failed",
                error_message="Not a PDF file.",
            ))
            continue
        content = await f.read()
        result = process_pdf(content, f.filename, uploaded_by=None)
        results.append(UploadResult(**result))
    return results


@router.get("/uploads", dependencies=[Depends(require_admin)])
def list_uploads(status: str | None = None):
    """List recent uploads, optionally filtered by status (e.g. needs_review)."""
    query = supabase.table("pdf_uploads").select("*").order("uploaded_at", desc=True).limit(100)
    if status:
        query = query.eq("status", status)
    return query.execute().data


@router.get("/parts/needs-review", dependencies=[Depends(require_admin)])
def list_parts_needing_review():
    return supabase.table("parts_search_view").select("*").eq("needs_review", True).execute().data


@router.get("/parts/{part_id}", dependencies=[Depends(require_admin)])
def get_part_for_review(part_id: str):
    result = supabase.table("parts_search_view").select("*").eq("id", part_id).execute()
    if not result.data:
        raise HTTPException(404, "Part not found")
    return result.data[0]


@router.patch("/parts/{part_id}", dependencies=[Depends(require_admin)])
def update_part(part_id: str, update: PartUpdate):
    """Admin corrects/approves a part's extracted fields after review."""
    payload = {k: v for k, v in update.model_dump().items() if v is not None}
    if not payload:
        raise HTTPException(400, "No fields to update")
    result = supabase.table("parts").update(payload).eq("id", part_id).execute()
    if not result.data:
        raise HTTPException(404, "Part not found")
    return result.data[0]


@router.post("/parts/{part_id}/approve", dependencies=[Depends(require_admin)])
def approve_part(part_id: str):
    result = supabase.table("parts").update({"needs_review": False}).eq("id", part_id).execute()
    if not result.data:
        raise HTTPException(404, "Part not found")
    return {"status": "approved", "part_id": part_id}


@router.delete("/parts/{part_id}", dependencies=[Depends(require_admin)])
def delete_part(part_id: str):
    supabase.table("parts").delete().eq("id", part_id).execute()
    return {"status": "deleted", "part_id": part_id}
