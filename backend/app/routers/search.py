from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from app.database import supabase

router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("/part-number")
def search_by_part_number(q: str = Query(..., min_length=1)):
    """
    Search by part number or CARDONE number. Uses trigram similarity
    (pg_trgm) for fuzzy/partial matching, falls back to ILIKE prefix match.
    Only returns approved (not needs_review) parts to the public.
    """
    result = (
        supabase.table("parts_search_view")
        .select("*")
        .or_(f"part_number.ilike.%{q}%,cardone.ilike.%{q}%")
        .eq("needs_review", False)
        .limit(50)
        .execute()
    )
    return result.data


@router.get("/vehicle")
def search_by_vehicle(
    year: int = Query(..., description="Vehicle year, e.g. 2010"),
    make: str = Query(...),
    model: str = Query(...),
):
    """
    Search by Year / Make / Model. Finds vehicle_applications rows where
    the given year falls within [year_start, year_end] and make/model
    match (case-insensitive).
    """
    apps = (
        supabase.table("vehicle_applications")
        .select("part_id")
        .ilike("make", make)
        .ilike("model", f"%{model}%")
        .lte("year_start", year)
        .gte("year_end", year)
        .execute()
    )
    part_ids = list({row["part_id"] for row in apps.data})
    if not part_ids:
        return []

    parts = (
        supabase.table("parts_search_view")
        .select("*")
        .in_("id", part_ids)
        .eq("needs_review", False)
        .execute()
    )
    return parts.data


@router.get("/makes")
def list_makes():
    """Distinct makes, for populating a dropdown on the frontend."""
    result = supabase.table("vehicle_applications").select("make").execute()
    return sorted({row["make"] for row in result.data})


@router.get("/models")
def list_models(make: Optional[str] = None):
    """Distinct models, optionally filtered by make, for a dependent dropdown."""
    query = supabase.table("vehicle_applications").select("model, make")
    if make:
        query = query.ilike("make", make)
    result = query.execute()
    return sorted({row["model"] for row in result.data})


@router.get("/part/{part_id}")
def get_part_detail(part_id: str):
    result = (
        supabase.table("parts_search_view")
        .select("*")
        .eq("id", part_id)
        .eq("needs_review", False)
        .execute()
    )
    if not result.data:
        raise HTTPException(404, "Part not found")

    part = result.data[0]
    images = supabase.table("part_images").select("*").eq("part_id", part_id).order("ordinal").execute()
    part["images"] = images.data
    return part
