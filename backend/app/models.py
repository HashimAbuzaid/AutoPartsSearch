from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class VehicleApplication(BaseModel):
    make: str
    model: str
    year_start: int
    year_end: int
    raw_line: Optional[str] = None


class PartOut(BaseModel):
    id: str
    part_number: str
    cardone: Optional[str] = None
    oe_manufacturer: Optional[str] = None
    bleeder_side: Optional[str] = None
    casting_number: Optional[str] = None
    casting_material: Optional[str] = None
    bracket_casting_number: Optional[str] = None
    bbb_nugeon: Optional[str] = None
    piston_dia: Optional[str] = None
    piston_material: Optional[str] = None
    inlet: Optional[str] = None
    bleeder: Optional[str] = None
    notes: Optional[str] = None
    pdf_storage_path: str
    needs_review: bool = False
    applications: list[VehicleApplication] = []


class PartUpdate(BaseModel):
    """Fields an admin can correct during review."""
    part_number: Optional[str] = None
    cardone: Optional[str] = None
    oe_manufacturer: Optional[str] = None
    bleeder_side: Optional[str] = None
    casting_number: Optional[str] = None
    casting_material: Optional[str] = None
    bracket_casting_number: Optional[str] = None
    bbb_nugeon: Optional[str] = None
    piston_dia: Optional[str] = None
    piston_material: Optional[str] = None
    inlet: Optional[str] = None
    bleeder: Optional[str] = None
    notes: Optional[str] = None
    needs_review: Optional[bool] = None


class UploadResult(BaseModel):
    upload_id: str
    filename: str
    status: str
    part_id: Optional[str] = None
    error_message: Optional[str] = None
    confidence: Optional[float] = None
