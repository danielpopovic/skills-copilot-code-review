"""Announcement endpoints for the High School Management System API."""

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..database import announcements_collection, teachers_collection

router = APIRouter(
    prefix="/announcements",
    tags=["announcements"]
)


class AnnouncementCreate(BaseModel):
    """Payload for creating an announcement."""

    message: str = Field(..., min_length=1, max_length=500)
    expiration_date: str
    start_date: Optional[str] = None


class AnnouncementUpdate(BaseModel):
    """Payload for updating an announcement."""

    message: Optional[str] = Field(None, min_length=1, max_length=500)
    expiration_date: Optional[str] = None
    start_date: Optional[str] = None


def _validate_teacher(teacher_username: Optional[str]) -> None:
    if not teacher_username:
        raise HTTPException(status_code=401, detail="Authentication required")

    teacher = teachers_collection.find_one({"_id": teacher_username})
    if not teacher:
        raise HTTPException(status_code=401, detail="Invalid teacher credentials")


def _parse_iso_date(value: Optional[str], field_name: str, required: bool = False) -> Optional[date]:
    if value is None or value == "":
        if required:
            raise HTTPException(status_code=400, detail=f"{field_name} is required")
        return None

    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must use YYYY-MM-DD format"
        ) from exc


def _validate_date_window(start_date: Optional[str], expiration_date: Optional[str]) -> None:
    start = _parse_iso_date(start_date, "start_date", required=False)
    expiration = _parse_iso_date(expiration_date, "expiration_date", required=True)

    if start and expiration and expiration < start:
        raise HTTPException(
            status_code=400,
            detail="expiration_date must be on or after start_date"
        )


def _serialize_announcement(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(doc.get("_id")),
        "message": doc.get("message", ""),
        "start_date": doc.get("start_date"),
        "expiration_date": doc.get("expiration_date"),
        "created_at": doc.get("created_at")
    }


@router.get("", response_model=List[Dict[str, Any]])
@router.get("/", response_model=List[Dict[str, Any]])
def get_active_announcements() -> List[Dict[str, Any]]:
    """Return currently active announcements for public display."""
    today = date.today().isoformat()
    query = {
        "expiration_date": {"$gte": today},
        "$or": [
            {"start_date": {"$exists": False}},
            {"start_date": None},
            {"start_date": ""},
            {"start_date": {"$lte": today}}
        ]
    }

    docs = announcements_collection.find(query).sort("expiration_date", 1)
    return [_serialize_announcement(doc) for doc in docs]


@router.get("/manage", response_model=List[Dict[str, Any]])
def get_all_announcements(teacher_username: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Return all announcements for the management UI (authenticated only)."""
    _validate_teacher(teacher_username)
    docs = announcements_collection.find({}).sort("created_at", -1)
    return [_serialize_announcement(doc) for doc in docs]


@router.post("", response_model=Dict[str, Any])
@router.post("/", response_model=Dict[str, Any])
def create_announcement(payload: AnnouncementCreate, teacher_username: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Create a new announcement (authenticated only)."""
    _validate_teacher(teacher_username)
    start_date = payload.start_date.strip() if payload.start_date else None
    expiration_date = payload.expiration_date.strip()

    _validate_date_window(start_date, expiration_date)

    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message cannot be empty")

    announcement_doc = {
        "message": message,
        "start_date": start_date,
        "expiration_date": expiration_date,
        "created_at": datetime.utcnow().isoformat() + "Z"
    }

    result = announcements_collection.insert_one(announcement_doc)
    created = announcements_collection.find_one({"_id": result.inserted_id})
    return _serialize_announcement(created)


@router.put("/{announcement_id}", response_model=Dict[str, Any])
def update_announcement(
    announcement_id: str,
    payload: AnnouncementUpdate,
    teacher_username: Optional[str] = Query(None)
) -> Dict[str, Any]:
    """Update an announcement (authenticated only)."""
    _validate_teacher(teacher_username)

    if not ObjectId.is_valid(announcement_id):
        raise HTTPException(status_code=400, detail="Invalid announcement ID")

    existing = announcements_collection.find_one({"_id": ObjectId(announcement_id)})
    if not existing:
        raise HTTPException(status_code=404, detail="Announcement not found")

    updated_message = payload.message.strip() if payload.message is not None else existing.get("message", "")
    updated_start_date = payload.start_date if payload.start_date is not None else existing.get("start_date")
    updated_expiration_date = payload.expiration_date if payload.expiration_date is not None else existing.get("expiration_date")
    normalized_start_date = updated_start_date.strip() if isinstance(updated_start_date, str) and updated_start_date else None
    normalized_expiration_date = updated_expiration_date.strip() if isinstance(updated_expiration_date, str) else updated_expiration_date

    if not updated_message:
        raise HTTPException(status_code=400, detail="message cannot be empty")

    _validate_date_window(normalized_start_date, normalized_expiration_date)

    updates = {
        "message": updated_message,
        "start_date": normalized_start_date,
        "expiration_date": normalized_expiration_date
    }

    announcements_collection.update_one(
        {"_id": ObjectId(announcement_id)},
        {"$set": updates}
    )

    updated = announcements_collection.find_one({"_id": ObjectId(announcement_id)})
    return _serialize_announcement(updated)


@router.delete("/{announcement_id}", response_model=Dict[str, str])
def delete_announcement(announcement_id: str, teacher_username: Optional[str] = Query(None)) -> Dict[str, str]:
    """Delete an announcement (authenticated only)."""
    _validate_teacher(teacher_username)

    if not ObjectId.is_valid(announcement_id):
        raise HTTPException(status_code=400, detail="Invalid announcement ID")

    result = announcements_collection.delete_one({"_id": ObjectId(announcement_id)})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")

    return {"message": "Announcement deleted"}
