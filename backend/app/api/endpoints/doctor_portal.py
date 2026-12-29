"""What a signed-in doctor can do. Everything here is limited to their own KOL
Database record; team and admin endpoints refuse a doctor's token."""
import json
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, defer

from app.api.endpoints import dr_communications as dr_comms
from app.api.endpoints.conferences import conference_dict
from app.api.endpoints.dr_projects import projects_of
from app.core.database import SessionLocal, get_db
from app.core.security import decode_token, oauth2_scheme, verify_password
from app.models.advisory_board import AdvisoryBoard
from app.models.conference import Conference
from app.models.dr_account import DrAccount
from app.models.dr_communication import DrAttachment, DrCommunication, DrEmailEvent
from app.models.meeting import BoardMeeting
from app.models.meeting_participant import MeetingParticipant
from app.services import dr_accounts as svc, dr_email
from app.services.kol_match import clean

router = APIRouter(tags=["Doctor portal"])


def get_doctor_any(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> DrAccount:
    """The signed-in doctor, even while they still have to choose a password."""
    payload = decode_token(token)
    if payload.get("typ") != "doctor":
        raise HTTPException(status_code=401, detail="Invalid token")
    a = db.query(DrAccount).filter(DrAccount.id == int(payload["sub"])).first()
    if a is None or not a.is_active or a.session_version != payload.get("ver") or svc.organisation_of(db, a) is None:
        raise HTTPException(status_code=401, detail="Please sign in again")
    return a


def get_doctor(a: DrAccount = Depends(get_doctor_any)) -> DrAccount:
    if a.must_change_password:
        raise HTTPException(status_code=403, detail="Choose your own password first")
    return a


class ProfileIn(BaseModel):
    phone: Optional[str] = Field(None, max_length=64)
    speciality: Optional[str] = Field(None, max_length=255)
    region: Optional[str] = Field(None, max_length=255)
    institution: Optional[str] = Field(None, max_length=255)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    new_password: str


def _me(db: Session, a: DrAccount) -> dict:
    c = a.contact
    return {"name": c.name, "email": a.email, "phone": c.phone, "speciality": c.speciality, "region": c.region,
            "institution": c.institution, "must_change_password": a.must_change_password,
            "organization": svc.organisation_name(svc.organisation_of(db, a))}


@router.get("/doctor/me")
def doctor_me(a: DrAccount = Depends(get_doctor_any), db: Session = Depends(get_db)):
    return _me(db, a)


@router.put("/doctor/me")
def doctor_update(data: ProfileIn, a: DrAccount = Depends(get_doctor), db: Session = Depends(get_db)):
    labels = {"phone": "phone", "speciality": "speciality", "region": "region", "institution": "hospital"}
    c, changed = a.contact, []
    for f, v in data.model_dump(exclude_unset=True).items():
        if clean(v) != getattr(c, f):
            changed.append(f"{labels[f]}: {getattr(c, f) or '—'} → {clean(v) or '—'}")
            setattr(c, f, clean(v))
    if changed:
        db.add(DrCommunication(contact_id=c.id, owner_user_id=c.owner_user_id, channel="note", direction="in",
                               success=True, body="Doctor updated their profile\n" + "\n".join(changed)))
        db.commit()
    return _me(db, a)


@router.post("/doctor/change-password")
def doctor_change_password(data: PasswordIn, a: DrAccount = Depends(get_doctor_any), db: Session = Depends(get_db)):
    if len(data.current_password.encode()) > svc.MAX_PASSWORD_BYTES \
            or not verify_password(data.current_password, a.hashed_password):
        raise HTTPException(status_code=400, detail="The current password is not correct")
    problem = svc.password_problem(data.new_password)
    if problem is None and data.new_password == data.current_password:
        problem = "Choose a password different from the current one"
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    svc.set_password(a, data.new_password, temporary=False)
    db.commit()
    return {"access_token": svc.session_token(a), "token_type": "bearer"}


def _board_kol_ids(raw) -> list:
    try:
        out = json.loads(raw or "[]")
        return out if isinstance(out, list) else []
    except (ValueError, TypeError):
        return []


@router.get("/doctor/boards")
def doctor_boards(a: DrAccount = Depends(get_doctor), db: Session = Depends(get_db)):
    """The advisory boards they are on, with the meetings they were invited to. A board
    shows as soon as they are selected for it, even before the invitation. `join_path`
    is the same personal page the invitation email opens."""
    val = lambda v: getattr(v, "value", v)
    iso = lambda d: d.isoformat() if d else None
    owner, key = a.contact.owner_user_id, f"dr:{a.contact_id}"
    invites = {}
    for p in (db.query(MeetingParticipant).join(BoardMeeting, BoardMeeting.id == MeetingParticipant.meeting_id)
              .filter(MeetingParticipant.dr_contact_id == a.contact_id, MeetingParticipant.access_token.isnot(None))
              .order_by(BoardMeeting.scheduled_at.desc(), BoardMeeting.id.desc())):
        invites.setdefault(p.meeting.board_id, []).append(p)
    ids = {i for i, kols in db.query(AdvisoryBoard.id, AdvisoryBoard.kol_ids).filter(
        AdvisoryBoard.created_by == owner, AdvisoryBoard.kol_ids.contains(key)) if key in _board_kol_ids(kols)}
    boards = db.query(AdvisoryBoard).filter(AdvisoryBoard.id.in_(ids | set(invites))).order_by(AdvisoryBoard.id.desc())
    return [{
        "id": b.id, "title": b.title, "status": val(b.status), "format": val(b.format),
        "scheduled_date": iso(b.scheduled_date), "start_time": b.start_time, "venue": b.venue,
        "meetings": [{
            "id": p.meeting_id, "title": p.meeting.title, "agenda": p.meeting.agenda_summary,
            "status": val(p.meeting.status), "scheduled_at": iso(p.meeting.scheduled_at),
            "duration_minutes": p.meeting.duration_minutes,
            "join_path": f"/meeting/join/{p.access_token}", "access_code": p.access_code,
        } for p in invites.get(b.id, [])],
    } for b in boards]


# ── Emails the organisation sent them ────────────────────

def _category(email_type: Optional[str], channel: str) -> str:
    k = (email_type or channel or "").lower()
    return "newsletter" if "newsletter" in k else "publication" if "publication" in k else "email"


def _emails(db: Session, a: DrAccount):
    """Only emails that were sent to them from the KOL Database. Calls, notes and
    remarks in the same log are the team's own and never leave it."""
    return db.query(DrCommunication).filter(
        DrCommunication.contact_id == a.contact_id, DrCommunication.channel.in_(("email", "newsletter")),
        DrCommunication.direction == "out", DrCommunication.success.is_(True),
        DrCommunication.email_log_id.isnot(None), DrCommunication.body.isnot(None))


def _email_dict(m: DrCommunication, read: bool) -> dict:
    return {"id": m.id, "subject": m.subject, "type": m.email_type or "Email",
            "category": _category(m.email_type, m.channel), "read": read, "sent_at": m.occurred_at.isoformat()}


@router.get("/doctor/communications")
def doctor_communications(a: DrAccount = Depends(get_doctor), db: Session = Depends(get_db)):
    rows = (_emails(db, a).options(defer(DrCommunication.body))
            .order_by(DrCommunication.occurred_at.desc(), DrCommunication.id.desc()).all())
    read = {i for (i,) in db.query(DrEmailEvent.comm_id).filter(
        DrEmailEvent.comm_id.in_([m.id for m in rows])).distinct()}
    return [_email_dict(m, m.id in read) for m in rows]


@router.get("/doctor/communications/{comm_id}")
def doctor_communication(comm_id: int, api_base: Optional[str] = None, a: DrAccount = Depends(get_doctor),
                         db: Session = Depends(get_db)):
    m = _emails(db, a).filter(DrCommunication.id == comm_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Message not found")
    dr_comms._add_event(db, m, "open", "in the doctor portal")
    meta = [x["id"] for x in dr_comms._json_list(m.attachments) if isinstance(x, dict) and x.get("id")]
    files = db.query(DrAttachment).filter(DrAttachment.owner_user_id == m.owner_user_id,
                                          DrAttachment.id.in_(meta)).all()
    base = dr_comms._api_base(SimpleNamespace(api_base=api_base, origin=None))
    out = {**_email_dict(m, True), "html": dr_email.for_portal(m.body, base, m.track_token),
           "attachments": [dr_comms._att_dict(f) for f in files]}
    db.commit()
    return out


@router.get("/doctor/conferences")
def doctor_conferences(a: DrAccount = Depends(get_doctor), db: Session = Depends(get_db)):
    rows = db.query(Conference).filter(Conference.owner_user_id == a.contact.owner_user_id).order_by(
        Conference.start_date, Conference.id).all()
    return [conference_dict(c) for c in rows]


@router.get("/doctor/projects")
def doctor_projects(a: DrAccount = Depends(get_doctor), db: Session = Depends(get_db)):
    return projects_of(db, a.contact_id)


# ── Forgotten password (doctors only) ────────────────────

def _reset_job(email: str):
    db = SessionLocal()
    try:
        svc.send_reset_links(db, email)
    finally:
        db.close()


@router.post("/public/doctor/forgot-password")
def doctor_forgot_password(data: ForgotIn, background: BackgroundTasks):
    # Sent after replying, so neither the answer nor its timing shows who has a login.
    background.add_task(_reset_job, data.email)
    return {"ok": True}


@router.post("/public/doctor/reset-password")
def doctor_reset_password(data: ResetIn, db: Session = Depends(get_db)):
    a = svc.by_reset_token(db, data.token)
    if a is None:
        raise HTTPException(status_code=400, detail="This link has expired or was already used. Ask for a new one.")
    problem = svc.password_problem(data.new_password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    svc.set_password(a, data.new_password, temporary=False)
    db.commit()
    return {"ok": True}
