"""
Full ingestion pipeline for a single uploaded PDF:

  1. Compute file hash -> check for duplicate upload
  2. Save PDF to Supabase Storage
  3. Extract text (+ OCR fallback) and images
  4. Parse fields (Layer 2)
  5. Parse vehicle application lines (Layer 3)
  6. Compute confidence, decide needs_review
  7. Check for duplicate part_number -> update vs insert
  8. Write parts + vehicle_applications + part_images rows
  9. Update pdf_uploads status
"""

import hashlib
import uuid

from app.database import supabase
from app.config import settings
from app.parser.pdf_extractor import extract_text_and_images
from app.parser.field_parser import parse_fields, compute_overall_confidence
from app.parser.vehicle_parser import parse_application_lines


def process_pdf(file_bytes: bytes, original_filename: str, uploaded_by: str | None) -> dict:
    file_hash = hashlib.sha256(file_bytes).hexdigest()

    # --- 1. Duplicate upload check (identical file re-uploaded) ---
    existing = supabase.table("pdf_uploads").select("id, status").eq("file_hash", file_hash).execute()
    if existing.data:
        return {
            "upload_id": existing.data[0]["id"],
            "filename": original_filename,
            "status": "duplicate",
            "part_id": None,
            "error_message": "This exact PDF file was already uploaded.",
            "confidence": None,
        }

    # --- 2. Save PDF to Storage ---
    storage_path = f"{uuid.uuid4()}_{original_filename}"
    supabase.storage.from_(settings.PDF_BUCKET).upload(
        storage_path, file_bytes, {"content-type": "application/pdf"}
    )

    upload_row = supabase.table("pdf_uploads").insert({
        "original_filename": original_filename,
        "storage_path": storage_path,
        "file_hash": file_hash,
        "file_size_bytes": len(file_bytes),
        "status": "processing",
        "uploaded_by": uploaded_by,
    }).execute().data[0]
    upload_id = upload_row["id"]

    try:
        # --- 3. Extract text + images ---
        extraction = extract_text_and_images(file_bytes)

        # --- 4. Parse fields ---
        field_result = parse_fields(extraction.raw_text)
        confidence = compute_overall_confidence(field_result.field_confidence)

        part_number = field_result.fields.get("part_number")
        if not part_number:
            supabase.table("pdf_uploads").update({
                "status": "failed",
                "error_message": "Could not locate a Part Number on this PDF.",
                "used_ocr": extraction.used_ocr,
            }).eq("id", upload_id).execute()
            return {
                "upload_id": upload_id, "filename": original_filename, "status": "failed",
                "part_id": None, "error_message": "No Part Number found.", "confidence": confidence,
            }

        # --- 5. Parse vehicle applications ---
        applications, failed_lines = parse_application_lines(field_result.application_lines)
        if failed_lines:
            # a handful of unparsed lines shouldn't tank confidence entirely,
            # but should push the record into manual review
            confidence = min(confidence, 0.7)

        needs_review = confidence < settings.MIN_CONFIDENCE_AUTO_APPROVE

        # --- 6/7. Duplicate part_number check -> upsert ---
        existing_part = supabase.table("parts").select("id").eq(
            "part_number", part_number
        ).execute()

        part_payload = {
            "upload_id": upload_id,
            "part_number": part_number,
            "cardone": field_result.fields.get("cardone"),
            "oe_manufacturer": field_result.fields.get("oe_manufacturer"),
            "bleeder_side": field_result.fields.get("bleeder_side"),
            "casting_number": field_result.fields.get("casting_number"),
            "casting_material": field_result.fields.get("casting_material"),
            "bracket_casting_number": field_result.fields.get("bracket_casting_number"),
            "bbb_nugeon": field_result.fields.get("bbb_nugeon"),
            "piston_dia": field_result.fields.get("piston_dia"),
            "piston_material": field_result.fields.get("piston_material"),
            "inlet": field_result.fields.get("inlet"),
            "bleeder": field_result.fields.get("bleeder"),
            "notes": field_result.notes,
            "raw_extracted_text": extraction.raw_text,
            "extraction_confidence": confidence,
            "needs_review": needs_review,
            "pdf_storage_path": storage_path,
        }

        if existing_part.data:
            # Same part number already exists -> update it with the new
            # extraction (assume the newest PDF is the most current version)
            part_id = existing_part.data[0]["id"]
            supabase.table("parts").update(part_payload).eq("id", part_id).execute()
            supabase.table("vehicle_applications").delete().eq("part_id", part_id).execute()
        else:
            part_id = supabase.table("parts").insert(part_payload).execute().data[0]["id"]

        # --- 8. Write vehicle applications ---
        if applications:
            supabase.table("vehicle_applications").insert([
                {
                    "part_id": part_id,
                    "make": a.make,
                    "model": a.model,
                    "year_start": a.year_start,
                    "year_end": a.year_end,
                    "raw_line": a.raw_line,
                }
                for a in applications
            ]).execute()

        # --- Write images ---
        for i, img_bytes in enumerate(extraction.images):
            img_path = f"{part_id}/{i}.png"
            supabase.storage.from_(settings.IMAGE_BUCKET).upload(
                img_path, img_bytes, {"content-type": "image/png"}
            )
            supabase.table("part_images").insert({
                "part_id": part_id,
                "storage_path": img_path,
                "ordinal": i,
            }).execute()

        # --- 9. Finalize upload status ---
        final_status = "needs_review" if needs_review else "approved"
        supabase.table("pdf_uploads").update({
            "status": final_status,
            "used_ocr": extraction.used_ocr,
            "extraction_confidence": confidence,
            "processed_at": "now()",
        }).eq("id", upload_id).execute()

        return {
            "upload_id": upload_id,
            "filename": original_filename,
            "status": final_status,
            "part_id": part_id,
            "error_message": None,
            "confidence": confidence,
        }

    except Exception as e:
        supabase.table("pdf_uploads").update({
            "status": "failed", "error_message": str(e),
        }).eq("id", upload_id).execute()
        return {
            "upload_id": upload_id, "filename": original_filename, "status": "failed",
            "part_id": None, "error_message": str(e), "confidence": None,
        }
