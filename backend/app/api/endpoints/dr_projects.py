"""KOL Database → a doctor's projects. The doctor reads them at /doctor/projects."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.endpoints.dr_communications import _own_contact
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.dr_project import DrProject
from app.models.user import User
from app.services.kol_match import clean

router = APIRouter(prefix="/dr-comms/contacts/{contact_id}/projects", tags=["Dr Projects"])


class ProjectIn(BaseModel):
    code: str = Field(max_length=50)
    title: str = Field(max_length=255)
    brief: Optional[str] = Field(None, max_length=10000)


def project_dict(p: DrProject) -> dict:
    return {"id": p.id, "code": p.code, "title": p.title, "brief": p.brief,
            "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat()}


def projects_of(db: Session, contact_id: int) -> list:
    return [project_dict(p) for p in db.query(DrProject).filter(DrProject.contact_id == contact_id)
            .order_by(DrProject.id.desc())]


def _own_project(db: Session, user: User, contact_id: int, project_id: int) -> DrProject:
    c = _own_contact(db, user, contact_id)
    p = db.query(DrProject).filter(DrProject.id == project_id, DrProject.contact_id == c.id).first()
    if p is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return p


def _save(db: Session, p: DrProject, data: ProjectIn) -> dict:
    code, title = clean(data.code), clean(data.title)
    if not code or not title:
        raise HTTPException(status_code=400, detail="Project code and title are required")
    p.code, p.title, p.brief = code, title, (data.brief or "").strip() or None
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"This doctor already has a project with the code {code}")
    db.refresh(p)
    return project_dict(p)


@router.get("")
def list_projects(contact_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return projects_of(db, _own_contact(db, user, contact_id).id)


@router.post("", status_code=201)
def create_project(contact_id: int, data: ProjectIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    return _save(db, DrProject(contact_id=_own_contact(db, user, contact_id).id), data)


@router.put("/{project_id}")
def update_project(contact_id: int, project_id: int, data: ProjectIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    return _save(db, _own_project(db, user, contact_id, project_id), data)


@router.delete("/{project_id}")
def delete_project(contact_id: int, project_id: int, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    db.delete(_own_project(db, user, contact_id, project_id))
    db.commit()
    return {"ok": True}
