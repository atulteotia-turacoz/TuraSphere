"""KOL → Conference Calendar. Doctors are notified with POST /dr-comms/send
(conference_id), so notifications are logged and tracked like any other email."""
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.conference import Conference
from app.models.dr_communication import DrCommunication
from app.models.user import User
from app.services.kol_match import clean

router = APIRouter(tags=["Conferences"])


class ConferenceIn(BaseModel):
    name: str = Field(max_length=255)
    start_date: date
    end_date: Optional[date] = None
    venue: Optional[str] = Field(None, max_length=255)
    region: Optional[str] = Field(None, max_length=255)
    speciality: Optional[str] = Field(None, max_length=255)
    website: Optional[str] = Field(None, max_length=990)
    description: Optional[str] = Field(None, max_length=10000)
    abstract_deadline: Optional[date] = None
    registration_deadline: Optional[date] = None


def conference_dict(c: Conference) -> dict:
    """What anyone, a doctor included, may see of it."""
    iso = lambda d: d.isoformat() if d else None
    return {"id": c.id, "name": c.name, "start_date": iso(c.start_date), "end_date": iso(c.end_date),
            "venue": c.venue, "region": c.region, "speciality": c.speciality, "website": c.website,
            "description": c.description, "abstract_deadline": iso(c.abstract_deadline),
            "registration_deadline": iso(c.registration_deadline)}


def _own(db: Session, user: User, conference_id: int) -> Conference:
    c = db.query(Conference).filter(Conference.id == conference_id, Conference.owner_user_id == user.id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Conference not found")
    return c


def _apply(c: Conference, data: ConferenceIn) -> None:
    name = clean(data.name)
    if not name:
        raise HTTPException(status_code=400, detail="Conference name is required")
    end = data.end_date or data.start_date
    if end < data.start_date:
        raise HTTPException(status_code=400, detail="The end date is before the start date")
    site = clean(data.website)
    if site and not re.match(r"https?://", site, re.I):
        # Becomes a link in the doctor portal: never javascript: or similar.
        if re.match(r"[a-z][a-z0-9+.\-]*:(?!\d)", site, re.I):
            raise HTTPException(status_code=400, detail="The website must start with https://")
        site = f"https://{site}"
    c.name, c.start_date, c.end_date, c.website = name, data.start_date, end, site
    c.venue, c.region, c.speciality = clean(data.venue), clean(data.region), clean(data.speciality)
    c.description = (data.description or "").strip() or None
    c.abstract_deadline, c.registration_deadline = data.abstract_deadline, data.registration_deadline


@router.get("/conferences")
def list_conferences(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Conference).filter(Conference.owner_user_id == user.id).order_by(
        Conference.start_date, Conference.id).all()
    told = {}
    for conf, contact in (db.query(DrCommunication.conference_id, DrCommunication.contact_id)
                          .filter(DrCommunication.owner_user_id == user.id, DrCommunication.success.is_(True),
                                  DrCommunication.conference_id.isnot(None)).distinct()):
        told.setdefault(conf, []).append(contact)
    return [{**conference_dict(c), "notified_ids": told.get(c.id, [])} for c in rows]


@router.post("/conferences", status_code=201)
def create_conference(data: ConferenceIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = Conference(owner_user_id=user.id)
    _apply(c, data)
    db.add(c)
    db.commit()
    db.refresh(c)
    return {**conference_dict(c), "notified_ids": []}


@router.put("/conferences/{conference_id}")
def update_conference(conference_id: int, data: ConferenceIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    c = _own(db, user, conference_id)
    _apply(c, data)
    db.commit()
    return conference_dict(c)


@router.delete("/conferences/{conference_id}")
def delete_conference(conference_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _own(db, user, conference_id)
    # The emails about it stay in each doctor's log.
    db.query(DrCommunication).filter(DrCommunication.conference_id == c.id).update(
        {DrCommunication.conference_id: None}, synchronize_session=False)
    db.delete(c)
    db.commit()
    return {"ok": True}
