"""Dr Communications: an outreach list of doctors, email / newsletter templates,
bulk and individual sending, and a full per-doctor communication log.

Sending reuses email_service (the account's SMTP → global → env, with the dev
stdout fallback). Every send is also written to dr_communications so each
doctor's timeline shows exactly what went out and whether it was delivered.
"""
import html
import io
import json
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks, Query, Request
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, SessionLocal
from app.core.security import get_current_user
from app.models.user import User
from app.models.dr_communication import (DrContact, DrEmailTemplate, DrCommunication, DrAttachment, DrEmailEvent,
                                         split_name, join_name)
from app.models.poll import Poll, PollVote, PollStatus
from app.api.endpoints.polls import _get_questions, _compute_tallies, _respondent_counts
from app.models.conference import Conference
from app.models.dr_account import DrAccount
from app.models.dr_project import DrProject
from app.models.kol_directory import KOLDirectoryEntry
from app.models.advisory_board import AdvisoryBoard
from app.models.meeting import BoardMeeting
from app.models.meeting_participant import MeetingParticipant
from app.core.workspace import all_members
from app.services import dr_email, email_service
from app.services.kol_match import ContactIndex, clean as _clean

router = APIRouter(tags=["Dr Communications"])

# Ready-made email types; users can add their own (any name), which then show up in
# the list too. Only a Newsletter, or any send to more than one doctor, gets the
# unsubscribe link: the type is just a label otherwise.
DEFAULT_EMAIL_TYPES = ["Email", "Newsletter", "Invitation", "Follow-up", "Reminder", "Thank you",
                       "Publication", "Conference"]


def norm_kind(kind: Optional[str]) -> str:
    k = re.sub(r"\s+", " ", (kind or "")).strip()[:50]
    if not k:
        return "Email"
    for d in DEFAULT_EMAIL_TYPES:
        if d.lower() == k.lower():
            return d
    return k[0].upper() + k[1:]


def _is_newsletter(kind: str) -> bool:
    return norm_kind(kind).lower() == "newsletter"


STATUSES = ("new", "interested", "awaiting", "not_interested", "invalid", "no_contact")
CHANNELS = ("call", "whatsapp", "email", "newsletter", "note")
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")


# ── Schemas ──────────────────────────────────────────────

class ContactIn(BaseModel):
    # Either the parts (title, first, middle, last) or a single full name, which is split.
    name: Optional[str] = None
    title: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    speciality: Optional[str] = None
    region: Optional[str] = None
    institution: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    status: Optional[str] = None
    status_note: Optional[str] = None
    unsubscribed: Optional[bool] = None


class TemplateIn(BaseModel):
    name: str
    kind: str = "Email"
    subject: str
    body: str
    body_format: str = "text"          # text | html (a designed emailer, sent as written)
    attachment_ids: List[int] = []


class LogIn(BaseModel):
    channel: str
    direction: str = "out"
    subject: Optional[str] = None
    body: str
    occurred_at: Optional[datetime] = None


class SendIn(BaseModel):
    contact_ids: List[int]
    kind: str = "Email"                # an email type: Email, Newsletter, … or a custom one
    subject: str
    body: str
    body_format: str = "text"          # text | html
    template_id: Optional[int] = None
    conference_id: Optional[int] = None    # the conference this email announces
    origin: Optional[str] = None       # site address, for the unsubscribe link
    attachment_ids: List[int] = []     # files attached to the email
    api_base: Optional[str] = None     # the API's public address; links in emails point here


# ── Helpers ──────────────────────────────────────────────

def normalize_status(text: Optional[str]) -> str:
    t = (text or "").lower()
    if not t:
        return "new"
    if "not interested" in t or "not intrested" in t:
        return "not_interested"
    if "interested" in t or "iterested" in t or "intrested" in t:   # the sheet has typos
        return "interested"
    if "awaiting" in t or "did not receive" in t or "no response" in t:
        return "awaiting"
    if "invalid" in t or "wrong" in t or "cannot receive" in t or "can not receive" in t:
        return "invalid"
    if "not available" in t:
        return "no_contact"
    return "new"


def _contact_dict(c: DrContact, stats: Optional[dict] = None) -> dict:
    st = stats or {}
    return {
        "id": c.id, "name": c.name, "title": c.title, "first_name": c.first_name,
        "middle_name": c.middle_name, "last_name": c.last_name,
        "speciality": c.speciality, "region": c.region, "institution": c.institution,
        "email": c.email, "phone": c.phone, "status": c.status, "status_note": c.status_note,
        "source": c.source, "unsubscribed": bool(c.unsubscribed),
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "comm_count": st.get("count", 0),
        "emails_sent": st.get("emails", 0),
        "failed_emails": st.get("failed", 0),
        "login": st.get("login"),            # None | "active" | "inactive"
        "kol_id": st.get("kol_id"),          # research profile, if they came from Find New KOLs
        "last_activity": st.get("last").isoformat() if st.get("last") else None,
    }


def _comm_dict(m: DrCommunication) -> dict:
    return {
        "id": m.id, "contact_id": m.contact_id, "channel": m.channel, "direction": m.direction,
        "subject": m.subject, "body": dr_email.inert(m.body), "success": bool(m.success), "error": m.error,
        "template_id": m.template_id, "email_type": m.email_type,
        "attachments": _json_list(m.attachments),
        "occurred_at": m.occurred_at.isoformat() if m.occurred_at else None,
    }


def _json_list(v) -> list:
    try:
        out = json.loads(v) if v else []
        return out if isinstance(out, list) else []
    except (ValueError, TypeError):
        return []


def _tpl_dict(t: DrEmailTemplate, db: Optional[Session] = None) -> dict:
    ids = [i for i in _json_list(t.attachments) if isinstance(i, int)]
    atts = []
    if ids and db is not None:
        found = {a.id: a for a in db.query(DrAttachment).filter(DrAttachment.id.in_(ids)).all()}
        atts = [_att_dict(found[i]) for i in ids if i in found]
    return {"id": t.id, "name": t.name, "kind": norm_kind(t.kind), "subject": t.subject, "body": t.body,
            "body_format": t.body_format or "text", "attachments": atts, "updated_at": t.updated_at.isoformat() if t.updated_at else None}


def _own_contact(db: Session, user: User, contact_id: int) -> DrContact:
    c = db.query(DrContact).filter(DrContact.id == contact_id, DrContact.owner_user_id == user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return c


def _add_comm(db: Session, c: DrContact, channel: str, body: Optional[str], *, direction="out",
              subject=None, user_id=None, when=None, success=True, error=None,
              email_log_id=None, template_id=None, email_type=None, attachments=None,
              track_token=None, conference_id=None) -> DrCommunication:
    m = DrCommunication(contact_id=c.id, owner_user_id=c.owner_user_id, channel=channel, email_type=email_type,
                        attachments=json.dumps(attachments) if attachments else None,
                        direction=direction, subject=subject, body=body, success=success,
                        error=error, email_log_id=email_log_id, template_id=template_id,
                        track_token=track_token, conference_id=conference_id, created_by=user_id, occurred_at=when or datetime.utcnow())
    db.add(m)
    return m


# ── Rendering ────────────────────────────────────────────

# A designed (pasted) HTML email has block tags; plain text with a <b> here and there
# is still written as paragraphs.
_HTML_RE = re.compile(r"<(p|div|table|ul|ol|h[1-6]|html|body)\b", re.I)


def _placeholders(c: DrContact) -> dict:
    t, f, m, l = (c.title, c.first_name, c.middle_name, c.last_name)
    if not f:                                     # not split yet (e.g. a sample contact)
        t, f, m, l = split_name(c.name)
    return {
        "name": (c.name or "").strip(), "title": t or "", "first_name": f or "",
        "middle_name": m or "", "last_name": l or "",
        "region": c.region or "", "speciality": c.speciality or "", "email": c.email or "",
    }


def render_text(text: str, c: DrContact, as_html: bool) -> str:
    vals = _placeholders(c)

    def sub(m):
        v = vals.get(m.group(1).lower(), m.group(0))
        return html.escape(v) if as_html and v != m.group(0) else v
    out = re.sub(r"\{\{\s*([A-Za-z_]+)\s*\}\}", sub, text or "")
    # an empty {{middle_name}} etc. must not leave a double space between words
    return re.sub(r"(?<=\S) {2,}(?=\S)", " ", out)


_UNSUB_RE = re.compile(r"\{\{\s*unsubscribe_url\s*\}\}", re.I)


def render_body_html(body: str, c: DrContact, with_unsub: bool, unsub_url: Optional[str],
                     body_format: str = "text") -> str:
    # A design can place its own {{unsubscribe_url}} link; then no second one is added.
    if unsub_url and _UNSUB_RE.search(body or ""):
        body, with_unsub = _UNSUB_RE.sub(lambda _: unsub_url, body), False
    if body_format == "html":
        footer = ""
        if with_unsub and unsub_url:
            footer = ("<p style='margin:24px 0;text-align:center;font-family:Arial,Helvetica,sans-serif;font-size:12px;"
                      "color:#64748b'>Don't want these emails? "
                      f"<a href='{unsub_url}' style='color:#64748b'>Unsubscribe</a></p>")
        return dr_email.html_document(render_text(body, c, as_html=True), footer)
    if _HTML_RE.search(body or ""):
        inner = render_text(body, c, as_html=True)
    else:
        text = render_text(body, c, as_html=True)   # placeholder values escaped; inline tags kept
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        inner = "".join(p if dr_email.POLL_TOKEN_RE.fullmatch(p)      # a poll is a table: not inside <p>
                        else f"<p style='margin:0 0 14px'>{p.replace(chr(10), '<br>')}</p>" for p in paras)
    footer = ""
    if with_unsub and unsub_url:
        footer = (f"<p style='margin:24px 0 0;font-size:12px;color:#94a3b8'>Don't want these emails? "
                  f"<a href='{unsub_url}' style='color:#94a3b8'>Unsubscribe</a></p>")
    return ("<div style='font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1f2937;"
            f"max-width:640px;margin:0 auto;padding:8px'>{inner}{footer}</div>")


def _public_base(origin: Optional[str]) -> str:
    if origin and _ORIGIN_RE.match(origin.strip().rstrip("/")):
        return origin.strip().rstrip("/")
    return (settings.APP_PUBLIC_URL or "http://localhost:3000").rstrip("/")


_API_BASE_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._\-/]*)?$")


def _api_base(data) -> str:
    """Where the API is reachable from a recipient's mail app: the page tells us
    (locally the API is on another port than the page); else <site>/api/v1."""
    v = (getattr(data, "api_base", None) or "").strip().rstrip("/")
    if v and _API_BASE_RE.match(v):
        return v
    return f"{_public_base(getattr(data, 'origin', None))}/api/v1"


def _ensure_unsub_token(c: DrContact) -> str:
    if not c.unsub_token:
        c.unsub_token = secrets.token_urlsafe(24)
    return c.unsub_token


# ── Attachments ──────────────────────────────────────────

ALLOWED_FILES = {
    ".pdf": "application/pdf",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
MAX_FILE_BYTES = 10 * 1024 * 1024       # per file
MAX_EMAIL_ATTACH_BYTES = 20 * 1024 * 1024   # all attachments of one email (mail servers cap ~25 MB)
_IMAGE_TOKEN_RE = re.compile(r"\[\[image:(\d+)\]\]")


def _file_url(base: str, a: DrAttachment) -> str:
    return f"{base}/public/dr-comms/files/{a.token}"


def _att_dict(a: DrAttachment, base: Optional[str] = None) -> dict:
    return {"id": a.id, "name": a.filename, "size": a.size, "mime": a.mime,
            "is_image": a.mime.startswith("image/"),
            "path": f"/public/dr-comms/files/{a.token}"}   # the page adds its API address


def _own_attachments(db: Session, owner_id: int, ids: List[int]) -> List[DrAttachment]:
    ids = [i for i in dict.fromkeys(ids or []) if i]
    if not ids:
        return []
    found = {a.id: a for a in db.query(DrAttachment).filter(DrAttachment.owner_user_id == owner_id,
                                                           DrAttachment.id.in_(ids)).all()}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(status_code=400, detail="An attached file was not found. Remove it and attach it again.")
    return [found[i] for i in ids]


def _load_files(atts: List[DrAttachment]) -> list:
    """[(filename, bytes, mime)] for email_service; checks the total size."""
    total = sum(a.size for a in atts)
    if total > MAX_EMAIL_ATTACH_BYTES:
        raise HTTPException(status_code=400, detail="Attachments are larger than 20 MB in total. Remove some files.")
    out = []
    for a in atts:
        try:
            with open(a.stored_path, "rb") as f:
                out.append((a.filename, f.read(), a.mime))
        except OSError:
            raise HTTPException(status_code=400, detail=f"The file {a.filename} is missing on the server. Attach it again.")
    return out


def _inline_images(body_html: str, db: Session, owner_id: int, base: str) -> str:
    """[[image:ID]] in the message becomes the picture, shown inside the email."""
    ids = {int(x) for x in _IMAGE_TOKEN_RE.findall(body_html or "")}
    if not ids:
        return body_html
    imgs = {a.id: a for a in db.query(DrAttachment).filter(DrAttachment.owner_user_id == owner_id,
                                                          DrAttachment.id.in_(ids)).all()}

    def sub(m):
        a = imgs.get(int(m.group(1)))
        if not a or not a.mime.startswith("image/"):
            return ""
        return (f"<img src='{_file_url(base, a)}' alt='{html.escape(a.filename)}' "
                "style='max-width:100%;height:auto;display:block;margin:8px 0;border:0'>")
    return _IMAGE_TOKEN_RE.sub(sub, body_html)


def _own_polls(db: Session, owner_id: int, body: str) -> dict:
    ids = dr_email.poll_ids(body)
    if not ids:
        return {}
    return {p.id: p for p in db.query(Poll).filter(Poll.user_id == owner_id, Poll.id.in_(ids)).all()}


def _poll_problems(db: Session, owner_id: int, body: str) -> List[str]:
    polls, out = _own_polls(db, owner_id, body), []
    for pid in dr_email.poll_ids(body):
        p = polls.get(pid)
        if not p:
            out.append(f"Poll {pid} was not found. Remove it from the message and insert it again.")
        elif p.status != PollStatus.active:
            out.append(f"The poll \"{p.title}\" is not open for voting. Set it to Active in Polling before sending.")
    return out


def _inline_polls(body_html: str, db: Session, owner_id: int) -> str:
    """[[poll:ID]] in the message becomes the poll's question with answer buttons."""
    polls = _own_polls(db, owner_id, body_html)

    def sub(m):
        p = polls.get(int(m.group(1)))
        return dr_email.render_poll(p.id, p.title, _get_questions(p)) if p else ""
    return dr_email.POLL_TOKEN_RE.sub(sub, body_html)


@router.post("/dr-comms/attachments")
async def upload_attachment(file: UploadFile = File(...), db: Session = Depends(get_db),
                            user: User = Depends(get_current_user)):
    name = os.path.basename(file.filename or "file").strip() or "file"
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_FILES:
        raise HTTPException(status_code=400, detail="Allowed files: PDF, images (PNG, JPG, GIF, WEBP), Word, Excel/CSV, PowerPoint")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="Each file can be up to 10 MB")
    folder = os.path.join(settings.UPLOAD_DIR, "dr_comms", str(user.id))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as f:
        f.write(data)
    a = DrAttachment(owner_user_id=user.id, filename=name[:255], stored_path=path, mime=ALLOWED_FILES[ext],
                     size=len(data), token=secrets.token_urlsafe(24))
    db.add(a)
    db.commit()
    db.refresh(a)
    return _att_dict(a)


@router.get("/public/dr-comms/files/{token}")
def public_file(token: str, db: Session = Depends(get_db)):
    """Images placed inside an email load from here; other files open as downloads.
    The link is an unguessable token, shared only through the email itself."""
    a = db.query(DrAttachment).filter(DrAttachment.token == token).first()
    if not a or not os.path.exists(a.stored_path):
        raise HTTPException(status_code=404, detail="File not found")
    disposition = "inline" if a.mime.startswith("image/") or a.mime == "application/pdf" else "attachment"
    return FileResponse(a.stored_path, media_type=a.mime, filename=a.filename,
                        content_disposition_type=disposition,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ── Contacts ─────────────────────────────────────────────

@router.get("/dr-comms/contacts")
def list_contacts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    contacts = (db.query(DrContact).filter(DrContact.owner_user_id == user.id)
                .order_by(DrContact.name.asc()).all())
    rows = (db.query(DrCommunication.contact_id, func.count(DrCommunication.id),
                     func.max(DrCommunication.occurred_at))
            .filter(DrCommunication.owner_user_id == user.id)
            .group_by(DrCommunication.contact_id).all())
    emails = dict(db.query(DrCommunication.contact_id, func.count(DrCommunication.id))
                  .filter(DrCommunication.owner_user_id == user.id,
                          DrCommunication.channel.in_(("email", "newsletter")),
                          DrCommunication.direction == "out", DrCommunication.success.is_(True))
                  .group_by(DrCommunication.contact_id).all())
    failed = {}
    for m in _still_failed(db, user.id):
        failed[m.contact_id] = failed.get(m.contact_id, 0) + 1
    stats = {cid: {"count": n, "last": last, "emails": emails.get(cid, 0), "failed": failed.get(cid, 0)}
             for cid, n, last in rows}
    for cid, active in (db.query(DrAccount.contact_id, DrAccount.is_active)
                        .join(DrContact, DrContact.id == DrAccount.contact_id)
                        .filter(DrContact.owner_user_id == user.id)):
        stats.setdefault(cid, {})["login"] = "active" if active else "inactive"
    with all_members(db):
        for cid, kid in (db.query(KOLDirectoryEntry.moved_contact_id, KOLDirectoryEntry.id)
                         .filter(KOLDirectoryEntry.user_id == user.id,
                                 KOLDirectoryEntry.moved_contact_id.isnot(None))):
            stats.setdefault(cid, {})["kol_id"] = kid
    return [_contact_dict(c, stats.get(c.id)) for c in contacts]


_PART_FIELDS = ("title", "first_name", "middle_name", "last_name")


def _apply_name(c: DrContact, data: ContactIn, creating: bool):
    """Set the name parts and keep the full name in step. Parts win; a lone full name
    is split; on edit, fields left out stay as they are."""
    if any(getattr(data, f) is not None for f in _PART_FIELDS):
        for f in _PART_FIELDS:
            v = getattr(data, f)
            if v is not None or creating:
                setattr(c, f, _clean(v))
    elif data.name is not None:
        c.title, c.first_name, c.middle_name, c.last_name = split_name(_clean(data.name))
    if not c.first_name:
        raise HTTPException(status_code=400, detail="First name is required")
    c.name = join_name(c.title, c.first_name, c.middle_name, c.last_name)[:255]


@router.post("/dr-comms/contacts")
def create_contact(data: ContactIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    status = data.status if data.status in STATUSES else normalize_status(data.status_note)
    c = DrContact(owner_user_id=user.id, name="", speciality=_clean(data.speciality),
                  region=_clean(data.region), institution=_clean(data.institution), email=(_clean(data.email) or None),
                  phone=_clean(data.phone), status=status, status_note=_clean(data.status_note),
                  source="Added by hand")
    _apply_name(c, data, creating=True)
    db.add(c)
    db.commit()
    db.refresh(c)
    return _contact_dict(c)


@router.put("/dr-comms/contacts/{contact_id}")
def update_contact(contact_id: int, data: ContactIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    old_status = c.status
    for f in ("speciality", "region", "institution", "email", "phone", "status_note"):
        v = getattr(data, f)
        if v is not None:
            setattr(c, f, _clean(v))
    if data.name is not None or any(getattr(data, f) is not None for f in _PART_FIELDS):
        _apply_name(c, data, creating=False)
    if data.status is not None:
        if data.status not in STATUSES:
            raise HTTPException(status_code=400, detail="Unknown status")
        c.status = data.status
    if data.unsubscribed is not None and bool(data.unsubscribed) != bool(c.unsubscribed):
        c.unsubscribed = data.unsubscribed
        _add_comm(db, c, "note", "Marked as unsubscribed: left out of bulk emails and newsletters"
                  if c.unsubscribed else "Subscribed again: included in bulk emails and newsletters", user_id=user.id)
    if c.status != old_status:
        _add_comm(db, c, "note", f"Status changed: {old_status.replace('_', ' ')} → {c.status.replace('_', ' ')}",
                  user_id=user.id)
    db.commit()
    db.refresh(c)
    return _contact_dict(c)


@router.delete("/dr-comms/contacts/{contact_id}")
def delete_contact(contact_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    with all_members(db):
        boards = {t for (t,) in db.query(AdvisoryBoard.title).join(BoardMeeting, BoardMeeting.board_id == AdvisoryBoard.id)
                  .join(MeetingParticipant, MeetingParticipant.meeting_id == BoardMeeting.id)
                  .filter(MeetingParticipant.dr_contact_id == c.id)}
        boards |= {t for t, ids in db.query(AdvisoryBoard.title, AdvisoryBoard.kol_ids)
                   .filter(AdvisoryBoard.created_by == user.id) if f"dr:{c.id}" in _json_list(ids)}
        if boards:
            raise HTTPException(status_code=409, detail=f"{c.name} is on the advisory board "
                                f"{', '.join(sorted(boards))}. Remove them from the board first.")
        # Back in Find New KOLs, if that is where they came from.
        db.query(KOLDirectoryEntry).filter(KOLDirectoryEntry.moved_contact_id == c.id).update(
            {KOLDirectoryEntry.moved_contact_id: None}, synchronize_session=False)
    db.query(DrAccount).filter(DrAccount.contact_id == c.id).delete()
    db.query(DrProject).filter(DrProject.contact_id == c.id).delete()
    db.query(DrCommunication).filter(DrCommunication.contact_id == c.id).delete()
    db.delete(c)
    db.commit()
    return {"ok": True}


# ── Export (Excel / CSV), chosen doctors and columns ─────

STATUS_LABELS = {"new": "New", "interested": "Interested", "awaiting": "Awaiting response",
                 "not_interested": "Not interested", "invalid": "Invalid / wrong no.", "no_contact": "No contact details"}
CHANNEL_LABELS = {"call": "Call", "whatsapp": "WhatsApp", "email": "Email", "newsletter": "Newsletter", "note": "Note"}


def _fmt_dt(iso, tz_minutes: int = 0) -> str:
    """Times are stored in UTC; the file shows them in the user's own time zone."""
    if not iso:
        return ""
    try:
        dt = iso if isinstance(iso, datetime) else datetime.fromisoformat(iso)
        return (dt + timedelta(minutes=tz_minutes)).strftime("%d %b %Y %H:%M")
    except (ValueError, TypeError):
        return str(iso)


# key → (header, value from the contact row dict)
EXPORT_COLUMNS = {
    "name": ("Full name", lambda r: r["name"]),
    "title": ("Title", lambda r: r["title"]),
    "first_name": ("First name", lambda r: r["first_name"]),
    "middle_name": ("Middle name", lambda r: r["middle_name"]),
    "last_name": ("Last name", lambda r: r["last_name"]),
    "speciality": ("Speciality", lambda r: r["speciality"]),
    "region": ("Region", lambda r: r["region"]),
    "institution": ("Hospital / institution", lambda r: r["institution"]),
    "email": ("Email", lambda r: r["email"]),
    "phone": ("Contact No.", lambda r: r["phone"]),
    "status": ("Status", lambda r: STATUS_LABELS.get(r["status"], r["status"])),
    "status_note": ("Status remark", lambda r: r["status_note"]),
    "unsubscribed": ("Unsubscribed", lambda r: "Yes" if r["unsubscribed"] else "No"),
    "emails_sent": ("Emails sent", lambda r: r["emails_sent"]),
    "failed_emails": ("Failed emails", lambda r: r["failed_emails"]),
    "comm_count": ("Log entries", lambda r: r["comm_count"]),
    "last_activity": ("Last activity", lambda r, tz=0: _fmt_dt(r["last_activity"], tz)),
    "source": ("Source", lambda r: r["source"]),
    "created_at": ("Added on", lambda r, tz=0: _fmt_dt(r["created_at"], tz)),
    "communication_log": ("Communication log", None),   # filled from the timeline
}


class ExportIn(BaseModel):
    contact_ids: List[int]
    columns: List[str]
    format: str = "xlsx"     # xlsx | csv
    tz_offset: int = 0       # the user's minutes ahead of UTC (IST = 330)


def _log_text(items: List[DrCommunication], tz: int = 0) -> str:
    lines = []
    for m in items:
        kind = (m.email_type or "Email") if m.channel == "email" else CHANNEL_LABELS.get(m.channel, m.channel)
        way = "" if m.channel == "note" else (" received" if m.direction == "in" else " sent")
        when = _fmt_dt(m.occurred_at, tz)
        if m.channel in _MAIL_CHANNELS and m.email_log_id:
            what = f"{m.subject or ''}" + ("" if m.success else f" [FAILED: {m.error or ''}]")
            files = ", ".join(x.get("name", "") for x in _json_list(m.attachments) if isinstance(x, dict))
            if files:
                what += f" (attached: {files})"
        else:
            what = re.sub(r"\s+", " ", m.body or "").strip()
        lines.append(f"{when} · {kind}{way}: {what}")
    return "\n".join(lines)


@router.post("/dr-comms/export")
def export_contacts(data: ExportIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cols = [k for k in dict.fromkeys(data.columns or []) if k in EXPORT_COLUMNS]
    if not cols:
        raise HTTPException(status_code=400, detail="Choose at least one column")
    if data.format not in ("xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Format must be xlsx or csv")
    wanted = list(dict.fromkeys(data.contact_ids or []))
    if not wanted:
        raise HTTPException(status_code=400, detail="No doctors to export")
    by_id = {r["id"]: r for r in list_contacts(db, user)}          # same numbers as the screen
    rows = [by_id[i] for i in wanted if i in by_id]                 # keeps the on-screen order
    logs = {}
    if "communication_log" in cols:
        for m in (db.query(DrCommunication).filter(DrCommunication.owner_user_id == user.id,
                                                   DrCommunication.contact_id.in_([r["id"] for r in rows] or [0]))
                  .order_by(DrCommunication.occurred_at.asc(), DrCommunication.id.asc()).all()):
            logs.setdefault(m.contact_id, []).append(m)

    headers = [EXPORT_COLUMNS[k][0] for k in cols]
    tz = max(-840, min(840, data.tz_offset or 0))

    def values(r):
        out = []
        for k in cols:
            if k == "communication_log":
                out.append(_log_text(logs.get(r["id"], []), tz))
            elif k in ("last_activity", "created_at"):
                v = EXPORT_COLUMNS[k][1](r, tz)
                out.append(v)
                continue
            else:
                v = EXPORT_COLUMNS[k][1](r)
                out.append("" if v is None else v)
        return out

    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    if data.format == "csv":
        import csv
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        for r in rows:
            w.writerow(values(r))
        return Response(content=buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="dr-communications-{stamp}.csv"'})

    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Doctors"
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="3EA151")
        cell.alignment = Alignment(vertical="center")
    for r in rows:
        ws.append(values(r))
    widths = {"Name": 28, "Email": 32, "Status remark": 36, "Communication log": 90, "Source": 30}
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 16)
    if "communication_log" in cols:
        ci = cols.index("communication_log") + 1
        for row in ws.iter_rows(min_row=2, min_col=ci, max_col=ci):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    out = io.BytesIO()
    wb.save(out)
    return Response(content=out.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="dr-communications-{stamp}.xlsx"'})


# ── Import (Excel / CSV) ─────────────────────────────────

def _read_rows(filename: str, content: bytes) -> list:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        import csv
        text = content.decode("utf-8-sig", errors="replace")
        return [list(r) for r in csv.reader(io.StringIO(text))]
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read the file. Upload an .xlsx or .csv file.")
    best = []
    for ws in wb.worksheets:   # the sheet with the most filled rows is the list
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        filled = [r for r in rows if sum(1 for v in r if v not in (None, "")) >= 2]
        if len(filled) > len(best):
            best = filled
    return best


def _norm_header(h) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(h or "").lower()).strip()


def _map_columns(header: list, rows: list) -> dict:
    """Which column holds what. Matches by header words; the email column is the
    one whose values look like addresses (the sheet also has an 'Email: Sent' column)."""
    cols = {}
    hs = [_norm_header(h) for h in header]
    at_share = []
    for i in range(len(header)):
        vals = [str(r[i]) for r in rows if i < len(r) and r[i] not in (None, "")]
        at_share.append(sum("@" in v for v in vals) / len(vals) if vals else 0)
    if at_share and max(at_share) >= 0.5:
        cols["email"] = at_share.index(max(at_share))
    else:
        # Few addresses filled in: fall back to the header (as in the import template).
        for want in ("email id", "email address", "e mail id", "mail id", "e mail", "email"):
            if want in hs:
                cols["email"] = hs.index(want)
                break
    for i, h in enumerate(hs):
        if i == cols.get("email"):
            continue
        if h in ("title", "salutation", "prefix") and "title" not in cols:
            cols["title"] = i
        elif h in ("first name", "firstname", "given name", "fname") and "first_name" not in cols:
            cols["first_name"] = i
        elif h in ("middle name", "middlename", "mname") and "middle_name" not in cols:
            cols["middle_name"] = i
        elif h in ("last name", "lastname", "surname", "family name", "lname") and "last_name" not in cols:
            cols["last_name"] = i
        elif "name" in h and "name" not in cols and "user" not in h:
            cols["name"] = i
        elif "special" in h and "speciality" not in cols:
            cols["speciality"] = i
        elif ("region" in h or h in ("city", "zone", "location")) and "region" not in cols:
            cols["region"] = i
        elif any(k in h for k in ("contact no", "phone", "mobile")) and "phone" not in cols:
            cols["phone"] = i
        elif h.startswith("status call") and "call1" not in cols:
            cols["call1"] = i
        elif "calling status" in h and "call2" not in cols:
            cols["call2"] = i
        elif "whats" in h and "whatsapp" not in cols:
            cols["whatsapp"] = i
        elif h.startswith("status till") or h == "status" or h.startswith("final status"):
            cols.setdefault("status", i)
        elif "reply" in h and "email" in h:
            cols.setdefault("email_reply", i)
        elif h in ("email", "email status", "mail") and "email" in cols:
            cols.setdefault("email_sent", i)
        elif h in ("s no", "sr no", "s no ", "sno", "serial no"):
            cols.setdefault("serial", i)
    return cols


@router.post("/dr-comms/import")
async def import_contacts(file: UploadFile = File(...), db: Session = Depends(get_db),
                          user: User = Depends(get_current_user)):
    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File is larger than 10 MB")
    rows = _read_rows(file.filename, content)
    if len(rows) < 2:
        raise HTTPException(status_code=400, detail="No rows found in the file")
    header, data = rows[0], rows[1:]
    cols = _map_columns(header, data)
    if "name" not in cols and "first_name" not in cols:
        raise HTTPException(status_code=400, detail="Could not find a 'Name' or 'First Name' column in the file")
    source = (file.filename or "Imported file")[:255]

    existing = db.query(DrContact).filter(DrContact.owner_user_id == user.id).all()
    index = ContactIndex(existing)
    seen_bodies = {}
    for cid, ch, b in (db.query(DrCommunication.contact_id, DrCommunication.channel, DrCommunication.body)
                       .filter(DrCommunication.owner_user_id == user.id).all()):
        seen_bodies.setdefault(cid, set()).add((ch, b))

    def cell(r, key):
        i = cols.get(key)
        return _clean(r[i]) if i is not None and i < len(r) else None

    created = updated = skipped = logged = 0
    for r in data:
        # Separate Title / First / Middle / Last columns win; else split the Name column.
        if cell(r, "first_name"):
            parts = (cell(r, "title"), cell(r, "first_name"), cell(r, "middle_name"), cell(r, "last_name"))
            t0, f0, m0, l0 = split_name(parts[1])     # "Dr Sukanya" typed into First name
            if t0 and not parts[0]:                   # keep every word after the title
                parts = (t0, join_name(None, f0, m0, l0), parts[2], parts[3])
        else:
            parts = split_name(cell(r, "name"))
            if cell(r, "title") and not parts[0]:
                parts = (cell(r, "title"),) + tuple(parts[1:])
        if not parts[1]:
            skipped += 1
            continue
        name = join_name(*parts)[:255]
        email = cell(r, "email")
        if email and "@" not in email:
            email = None
        phone = cell(r, "phone")
        if phone and phone.endswith(".0"):
            phone = phone[:-2]
        status_text = cell(r, "status")
        c = index.find(name, email, phone)
        is_new = c is None
        if is_new:
            c = DrContact(owner_user_id=user.id, name=name, title=parts[0], first_name=parts[1],
                          middle_name=parts[2], last_name=parts[3], speciality=cell(r, "speciality"),
                          region=cell(r, "region"), email=email, phone=phone,
                          status=normalize_status(status_text), status_note=status_text, source=source)
            db.add(c)
            db.flush()
            created += 1
        else:
            for f, v in (("speciality", cell(r, "speciality")), ("region", cell(r, "region")),
                         ("email", email), ("phone", phone)):
                if v and not getattr(c, f):
                    setattr(c, f, v)
            if status_text:
                c.status, c.status_note = normalize_status(status_text), status_text
            updated += 1
        index.add(c)

        # The sheet's history becomes the start of the doctor's timeline, in column order.
        entries = []
        if cell(r, "call1"):
            entries.append(("call", "out", f"Call 1: {cell(r, 'call1')}"))
        if cell(r, "call2"):
            entries.append(("call", "out", f"Follow-up call: {cell(r, 'call2')}"))
        if cell(r, "whatsapp"):
            entries.append(("whatsapp", "in", f"WhatsApp reply after follow-ups: {cell(r, 'whatsapp')}"))
        sent = cell(r, "email_sent")
        if sent:
            entries.append(("email", "out", f"Email (from sheet): {sent}"))
        if cell(r, "email_reply"):
            entries.append(("email", "in", f"Reply by email: {cell(r, 'email_reply')}"))
        if status_text:
            entries.append(("note", "out", f"Status ({_clean(header[cols['status']])}): {status_text}"))
        have = seen_bodies.setdefault(c.id, set())
        for ch, direction, body in entries:
            if (ch, body) in have:
                continue
            have.add((ch, body))
            _add_comm(db, c, ch, body, direction=direction, user_id=user.id)
            logged += 1
    db.commit()
    return {"created": created, "updated": updated, "skipped": skipped, "logged": logged,
            "columns": {k: _clean(header[i]) for k, i in cols.items()}}


# ── Tracking summary ─────────────────────────────────────

def _tracking(db: Session, owner_id: int, comm_ids: Optional[List[int]] = None) -> dict:
    """{comm_id: {opens, clicks, votes, first_open, answer}} for emails with any activity."""
    q = (db.query(DrEmailEvent).join(DrCommunication, DrCommunication.id == DrEmailEvent.comm_id)
         .filter(DrCommunication.owner_user_id == owner_id))
    if comm_ids is not None:
        q = q.filter(DrEmailEvent.comm_id.in_(comm_ids or [0]))
    out, answers = {}, {}
    for e in q.order_by(DrEmailEvent.id.asc()).all():
        t = out.setdefault(e.comm_id, {"opens": 0, "clicks": 0, "votes": 0, "first_open": None, "answer": None})
        t[{"open": "opens", "click": "clicks", "vote": "votes"}[e.kind]] += 1
        # Many mail apps block the open pixel: a click or a vote means it was opened.
        t["first_open"] = t["first_open"] or e.created_at
        if e.kind == "vote":
            answers.setdefault(e.comm_id, {})[e.poll_id] = e.detail or ""     # latest answer per poll
    for cid, t in out.items():
        t["opens"] = t["opens"] or 1
        t["answer"] = " | ".join(answers[cid].values()) if cid in answers else None
    return out


def _track_dict(m: DrCommunication, track: dict) -> Optional[dict]:
    if not m.track_token or not m.success:
        return None                       # sent before tracking existed, or never delivered
    t = track.get(m.id) or {"opens": 0, "clicks": 0, "votes": 0, "first_open": None, "answer": None}
    return {**t, "first_open": t["first_open"].isoformat() if t["first_open"] else None}


def _track_cells(t: Optional[dict], tz: int) -> list:
    if not t:
        return ["Not tracked", "", "", ""]
    return ["Yes" if t["opens"] else "No", _fmt_dt(t["first_open"], tz), t["clicks"], t["answer"] or ""]


# ── Communication log ────────────────────────────────────

@router.get("/dr-comms/contacts/{contact_id}/communications")
def list_communications(contact_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    items = (db.query(DrCommunication).filter(DrCommunication.contact_id == c.id)
             .order_by(DrCommunication.occurred_at.desc(), DrCommunication.id.desc()).all())
    open_ids = {m.id for m in _still_failed(db, user.id, [c.id])}
    track = _tracking(db, user.id, [m.id for m in items])
    return [{**_comm_dict(m), "can_resend": m.id in open_ids and bool(m.body),
             "tracking": _track_dict(m, track)} for m in items]


@router.post("/dr-comms/contacts/{contact_id}/communications")
def log_communication(contact_id: int, data: LogIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    if data.channel not in CHANNELS:
        raise HTTPException(status_code=400, detail="Unknown channel")
    if not (data.body or "").strip():
        raise HTTPException(status_code=400, detail="Write what happened")
    m = _add_comm(db, c, data.channel, data.body.strip(), direction="in" if data.direction == "in" else "out",
                  subject=_clean(data.subject), user_id=user.id, when=data.occurred_at)
    db.commit()
    db.refresh(m)
    return _comm_dict(m)


@router.delete("/dr-comms/communications/{comm_id}")
def delete_communication(comm_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    m = db.query(DrCommunication).filter(DrCommunication.id == comm_id,
                                         DrCommunication.owner_user_id == user.id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Entry not found")
    if m.email_log_id:
        raise HTTPException(status_code=400, detail="Emails sent from here stay in the log")
    db.delete(m)
    db.commit()
    return {"ok": True}


# ── Templates ────────────────────────────────────────────

@router.get("/dr-comms/templates")
def list_templates(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ts = (db.query(DrEmailTemplate).filter(DrEmailTemplate.owner_user_id == user.id)
          .order_by(DrEmailTemplate.updated_at.desc()).all())
    by_tpl = {}
    rows = (db.query(DrCommunication.id, DrCommunication.template_id)
            .filter(DrCommunication.owner_user_id == user.id, DrCommunication.template_id.isnot(None),
                    DrCommunication.success.is_(True)).all())
    track = _tracking(db, user.id)
    for cid, tid in rows:
        s = by_tpl.setdefault(tid, {"sent": 0, "opened": 0, "clicked": 0, "voted": 0})
        tr = track.get(cid)
        s["sent"] += 1
        if tr:
            for k, n in (("opened", "opens"), ("clicked", "clicks"), ("voted", "votes")):
                s[k] += bool(tr[n])
    return [{**_tpl_dict(t, db), "stats": by_tpl.get(t.id)} for t in ts]


def _check_body(data):
    if data.body_format not in ("text", "html"):
        raise HTTPException(status_code=400, detail="Message format must be text or html")
    if len((data.body or "").encode("utf-8")) > dr_email.MAX_BODY_BYTES:
        raise HTTPException(status_code=400, detail="The message is larger than 2 MB. Use Insert image for pictures instead of embedding them.")


def _check_tpl(data: TemplateIn):
    if not _clean(data.name) or not _clean(data.subject) or not (data.body or "").strip():
        raise HTTPException(status_code=400, detail="Name, subject and message are required")
    _check_body(data)


@router.get("/dr-comms/email-types")
def email_types(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The ready-made types plus every type this user has used in a template or a send."""
    used = [k for (k,) in db.query(DrEmailTemplate.kind).filter(DrEmailTemplate.owner_user_id == user.id).distinct()]
    used += [k for (k,) in db.query(DrCommunication.email_type)
             .filter(DrCommunication.owner_user_id == user.id, DrCommunication.email_type.isnot(None)).distinct()]
    out = list(DEFAULT_EMAIL_TYPES)
    for k in used:
        k = norm_kind(k)
        if k.lower() not in {x.lower() for x in out}:
            out.append(k)
    return out


@router.post("/dr-comms/templates")
def create_template(data: TemplateIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _check_tpl(data)
    atts = _own_attachments(db, user.id, data.attachment_ids)
    t = DrEmailTemplate(owner_user_id=user.id, name=_clean(data.name), kind=norm_kind(data.kind),
                        subject=data.subject.strip(), body=data.body, body_format=data.body_format, attachments=json.dumps([a.id for a in atts]))
    db.add(t)
    db.commit()
    db.refresh(t)
    return _tpl_dict(t, db)


@router.put("/dr-comms/templates/{tpl_id}")
def update_template(tpl_id: int, data: TemplateIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    _check_tpl(data)
    t = db.query(DrEmailTemplate).filter(DrEmailTemplate.id == tpl_id,
                                         DrEmailTemplate.owner_user_id == user.id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    atts = _own_attachments(db, user.id, data.attachment_ids)
    t.name, t.kind, t.subject, t.body = _clean(data.name), norm_kind(data.kind), data.subject.strip(), data.body
    t.body_format = data.body_format
    t.attachments = json.dumps([a.id for a in atts])
    db.commit()
    db.refresh(t)
    return _tpl_dict(t, db)


@router.delete("/dr-comms/templates/{tpl_id}")
def delete_template(tpl_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    t = db.query(DrEmailTemplate).filter(DrEmailTemplate.id == tpl_id,
                                         DrEmailTemplate.owner_user_id == user.id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Template not found")
    db.delete(t)
    db.commit()
    return {"ok": True}


# ── Sending: one doctor or many ──────────────────────────

def _compose(db: Session, c: DrContact, data: SendIn, base: str, user_id: int, with_unsub: bool):
    """(subject, body) for this doctor. The body is what the log keeps: no tracking in it."""
    unsub = f"{base}/public/dr-comms/unsubscribe/{_ensure_unsub_token(c)}"
    body = render_body_html(data.body, c, with_unsub, unsub, data.body_format)
    body = _inline_polls(_inline_images(body, db, user_id, base), db, user_id)
    return render_text(data.subject, c, as_html=False)[:500], body


def _deliver(db: Session, c: DrContact, subject: str, body: str, base: str, user_id: int, files):
    token = secrets.token_urlsafe(24)
    sent_html, sent_text = dr_email.instrument(body, base, token)
    log = email_service.send_email(db, to=c.email, subject=subject, body_html=sent_html, body_text=sent_text,
                                   log_body=dr_email.inert(body), owner_user_id=user_id, attachments=files)
    return log, token


def _send_one(db: Session, c: DrContact, data: SendIn, base: str, user_id: int, bulk: bool,
              files: Optional[list] = None, att_meta: Optional[list] = None) -> DrCommunication:
    kind = norm_kind(data.kind)
    subject, body = _compose(db, c, data, base, user_id, bulk or _is_newsletter(kind))
    log, token = _deliver(db, c, subject, body, base, user_id, files)
    m = _add_comm(db, c, "email", body, subject=subject, user_id=user_id,
                  success=bool(log.success), error=log.error if not log.success else None,
                  email_log_id=log.id, template_id=data.template_id, email_type=kind, attachments=att_meta,
                  track_token=token, conference_id=data.conference_id)
    db.commit()
    return m


def _send_batch(contact_ids: List[int], data: SendIn, base: str, user_id: int):
    db = SessionLocal()
    try:
        atts = _own_attachments(db, user_id, data.attachment_ids)
        files, meta = _load_files(atts), [{"id": a.id, "name": a.filename} for a in atts]   # read once
        for cid in contact_ids:
            c = db.query(DrContact).filter(DrContact.id == cid).first()
            if c and c.email:
                try:
                    _send_one(db, c, data, base, user_id, bulk=True, files=files, att_meta=meta)
                except Exception as e:   # noqa: BLE001 — one bad address must not stop the rest
                    db.rollback()
                    try:   # keep the email itself so it can be resent later
                        subject, body = _compose(db, c, data, base, user_id, True)
                    except Exception:   # noqa: BLE001
                        body, subject = None, data.subject
                    _add_comm(db, c, "email", body, subject=subject, user_id=user_id,
                              success=False, error=str(e)[:1000], template_id=data.template_id,
                              email_type=norm_kind(data.kind), attachments=meta,
                              conference_id=data.conference_id)
                    db.commit()
    finally:
        db.close()


@router.post("/dr-comms/preview")
def preview(data: SendIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = None
    if data.contact_ids:
        c = db.query(DrContact).filter(DrContact.id == data.contact_ids[0],
                                       DrContact.owner_user_id == user.id).first()
    c = c or DrContact(name="Dr Sample Kumar Name", title="Dr", first_name="Sample", middle_name="Kumar",
                       last_name="Name", region="Delhi", speciality="Dermatologist", email="doctor@example.com")
    atts = _own_attachments(db, user.id, data.attachment_ids)
    html_body = render_body_html(data.body, c, len(data.contact_ids or []) > 1 or _is_newsletter(data.kind), "#",
                                 data.body_format)
    html_body = dr_email.inert(_inline_polls(_inline_images(html_body, db, user.id, _api_base(data)), db, user.id))
    return {"to": c.email, "subject": render_text(data.subject, c, as_html=False), "html": html_body,
            "warnings": _poll_problems(db, user.id, data.body) + dr_email.body_warnings(data.body, html_body),
            "attachments": [_att_dict(a) for a in atts]}


@router.post("/dr-comms/send")
def send(data: SendIn, background: BackgroundTasks, db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    if not (data.subject or "").strip() or not (data.body or "").strip():
        raise HTTPException(status_code=400, detail="Subject and message are required")
    _check_body(data)
    problems = _poll_problems(db, user.id, data.body)
    if problems:
        raise HTTPException(status_code=400, detail=" ".join(problems))
    if data.conference_id and not db.query(Conference.id).filter(
            Conference.id == data.conference_id, Conference.owner_user_id == user.id).first():
        raise HTTPException(status_code=404, detail="Conference not found")
    ids = list(dict.fromkeys(data.contact_ids or []))
    if not ids:
        raise HTTPException(status_code=400, detail="Choose at least one doctor")
    contacts = db.query(DrContact).filter(DrContact.owner_user_id == user.id, DrContact.id.in_(ids)).all()
    no_email = [c for c in contacts if not c.email]
    # Bulk sends skip doctors who unsubscribed; a single, direct email still goes.
    unsub = [c for c in contacts if c.email and c.unsubscribed and len(ids) > 1]
    targets = [c for c in contacts if c.email and c not in unsub]
    base = _api_base(data)
    atts = _own_attachments(db, user.id, data.attachment_ids)
    files = _load_files(atts)          # also checks the 20 MB total before anything is sent

    if len(ids) == 1:
        if not targets:
            raise HTTPException(status_code=400, detail="This doctor has no email address")
        m = _send_one(db, targets[0], data, base, user.id, bulk=False, files=files,
                      att_meta=[{"id": a.id, "name": a.filename} for a in atts])
        if not m.success:
            raise HTTPException(status_code=502, detail=f"Email failed: {m.error or 'unknown error'}")
        return {"sent": 1, "queued": 0, "skipped_no_email": 0, "skipped_unsubscribed": 0,
                "note": m.error}

    for c in targets:
        _ensure_unsub_token(c)
    db.commit()
    background.add_task(_send_batch, [c.id for c in targets], data, base, user.id)
    return {"sent": 0, "queued": len(targets), "skipped_no_email": len(no_email),
            "skipped_unsubscribed": len(unsub)}


# ── Failed emails: list and resend (one or in bulk) ──────

_MAIL_CHANNELS = ("email", "newsletter")


def _still_failed(db: Session, owner_id: int, contact_ids: Optional[List[int]] = None) -> List[DrCommunication]:
    """Failed emails with no later successful send of the same email (same doctor,
    same subject). A successful resend clears the failure."""
    q = db.query(DrCommunication).filter(DrCommunication.owner_user_id == owner_id,
                                         DrCommunication.channel.in_(_MAIL_CHANNELS),
                                         DrCommunication.direction == "out",
                                         DrCommunication.email_log_id.isnot(None) | DrCommunication.success.is_(False))
    if contact_ids:
        q = q.filter(DrCommunication.contact_id.in_(contact_ids))
    rows = q.order_by(DrCommunication.occurred_at.asc(), DrCommunication.id.asc()).all()
    open_fail = {}
    for m in rows:
        key = (m.contact_id, m.subject or "")
        if not m.success:
            open_fail[key] = m          # the latest failure of this email
        elif key in open_fail and m.id > open_fail[key].id:
            del open_fail[key]          # sent fine afterwards
    return sorted(open_fail.values(), key=lambda m: m.occurred_at, reverse=True)


def _resend_one(db: Session, m: DrCommunication, user_id: int, base: str) -> DrCommunication:
    c = db.query(DrContact).filter(DrContact.id == m.contact_id).first()
    if not c or not c.email:
        raise HTTPException(status_code=400, detail="This doctor has no email address. Add one, then resend.")
    if not m.body:
        raise HTTPException(status_code=400, detail="This email's content was not saved, so it cannot be resent. Send it again from a template.")
    meta = [x for x in _json_list(m.attachments) if isinstance(x, dict) and x.get("id")]
    atts = db.query(DrAttachment).filter(DrAttachment.owner_user_id == user_id,
                                         DrAttachment.id.in_([x["id"] for x in meta] or [0])).all()
    log, token = _deliver(db, c, m.subject or "(no subject)", m.body, base, user_id, _load_files(atts))
    new = _add_comm(db, c, "email", m.body, subject=m.subject, user_id=user_id,
                    success=bool(log.success), error=log.error if not log.success else None,
                    email_log_id=log.id, template_id=m.template_id,
                    email_type=m.email_type or ("Newsletter" if m.channel == "newsletter" else "Email"),
                    attachments=meta or None, track_token=token, conference_id=m.conference_id)
    db.commit()
    return new


def _resend_batch(comm_ids: List[int], user_id: int, base: str):
    db = SessionLocal()
    try:
        for cid in comm_ids:
            m = db.query(DrCommunication).filter(DrCommunication.id == cid).first()
            if not m:
                continue
            try:
                _resend_one(db, m, user_id, base)
            except Exception:   # noqa: BLE001 — skip this one, keep going
                db.rollback()
    finally:
        db.close()


class ResendIn(BaseModel):
    comm_ids: List[int] = []
    all_failed: bool = False
    origin: Optional[str] = None       # as in SendIn: where this email's links point
    api_base: Optional[str] = None


@router.get("/dr-comms/email-log")
def email_log(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every email sent from Dr Communications (not the sheet's imported history),
    newest first: Sent = accepted by the mail server; Failed = not sent; a failure
    that a later resend fixed is marked so."""
    rows = (db.query(DrCommunication)
            .filter(DrCommunication.owner_user_id == user.id,
                    DrCommunication.channel.in_(_MAIL_CHANNELS),
                    DrCommunication.direction == "out",
                    DrCommunication.email_log_id.isnot(None) | DrCommunication.success.is_(False))
            .order_by(DrCommunication.occurred_at.desc(), DrCommunication.id.desc()).all())
    open_ids = {m.id for m in _still_failed(db, user.id)}
    contacts = {c.id: c for c in db.query(DrContact).filter(
        DrContact.id.in_({m.contact_id for m in rows} or {0})).all()}
    track = _tracking(db, user.id)
    out = []
    for m in rows:
        c = contacts.get(m.contact_id)
        status = "sent" if m.success else ("failed" if m.id in open_ids else "failed_resent")
        out.append({
            "id": m.id, "contact_id": m.contact_id, "name": c.name if c else "",
            "email": c.email if c else None, "subject": m.subject,
            "email_type": m.email_type or ("Newsletter" if m.channel == "newsletter" else "Email"),
            "attachments": _json_list(m.attachments), "status": status, "error": m.error,
            "can_resend": m.id in open_ids and bool(m.body), "tracking": _track_dict(m, track),
            "occurred_at": m.occurred_at.isoformat() if m.occurred_at else None,
        })
    return out


class LogExportIn(BaseModel):
    ids: List[int]           # the log rows on screen (after filter / search)
    format: str = "xlsx"     # xlsx | csv
    tz_offset: int = 0       # the user's minutes ahead of UTC


LOG_STATUS_LABELS = {"sent": "Sent", "failed": "Failed", "failed_resent": "Failed, resent OK"}


@router.post("/dr-comms/email-log/export")
def export_email_log(data: LogExportIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if data.format not in ("xlsx", "csv"):
        raise HTTPException(status_code=400, detail="Format must be xlsx or csv")
    want = set(data.ids or [])
    rows = [r for r in email_log(db, user) if r["id"] in want]
    if not rows:
        raise HTTPException(status_code=400, detail="No emails to export")
    headers = ["Sent at", "Doctor", "Email", "Subject", "Type", "Status", "Error", "Attachments",
               "Opened", "First opened", "Link clicks", "Poll answer"]
    tz = max(-840, min(840, data.tz_offset or 0))
    values = [[_fmt_dt(r["occurred_at"], tz), r["name"], r["email"] or "", r["subject"] or "", r["email_type"],
               LOG_STATUS_LABELS.get(r["status"], r["status"]),
               (r["error"] or "") if r["status"] != "sent" else "",
               ", ".join(a.get("name", "") for a in r["attachments"] if isinstance(a, dict)),
               *_track_cells(r["tracking"], tz)] for r in rows]
    stamp = datetime.utcnow().strftime("%Y-%m-%d")
    if data.format == "csv":
        import csv
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows(values)
        return Response(content=buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="dr-email-log-{stamp}.csv"'})
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Email log"
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="3EA151")
    for v in values:
        ws.append(v)
    for i, wdt in enumerate([18, 26, 32, 44, 14, 18, 40, 30, 12, 18, 12, 50], start=1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    out = io.BytesIO()
    wb.save(out)
    return Response(content=out.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="dr-email-log-{stamp}.xlsx"'})


@router.get("/dr-comms/communications/{comm_id}")
def get_communication(comm_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    m = db.query(DrCommunication).filter(DrCommunication.id == comm_id,
                                         DrCommunication.owner_user_id == user.id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Entry not found")
    events = (db.query(DrEmailEvent).filter(DrEmailEvent.comm_id == m.id)
              .order_by(DrEmailEvent.created_at.desc(), DrEmailEvent.id.desc()).limit(200).all())
    return {**_comm_dict(m), "events": [{"id": e.id, "kind": e.kind, "detail": e.detail,
                                         "at": e.created_at.isoformat()} for e in events]}


@router.get("/dr-comms/failed")
def list_failed(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    fails = _still_failed(db, user.id)
    contacts = {c.id: c for c in db.query(DrContact).filter(
        DrContact.id.in_({m.contact_id for m in fails} or {0})).all()}
    return [{
        "id": m.id, "contact_id": m.contact_id,
        "name": contacts[m.contact_id].name if m.contact_id in contacts else "",
        "email": contacts[m.contact_id].email if m.contact_id in contacts else None,
        "subject": m.subject, "error": m.error, "email_type": m.email_type,
        "can_resend": bool(m.body) and bool(contacts.get(m.contact_id) and contacts[m.contact_id].email),
        "occurred_at": m.occurred_at.isoformat() if m.occurred_at else None,
    } for m in fails]


@router.post("/dr-comms/resend")
def resend(data: ResendIn, background: BackgroundTasks, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    open_fails = _still_failed(db, user.id)
    still = {m.id: m for m in open_fails}
    if data.all_failed:
        ids = list(still)
    else:
        # An older failure of the same email (same doctor + subject) resends that email.
        by_key = {(m.contact_id, m.subject or ""): m.id for m in open_fails}
        asked = db.query(DrCommunication).filter(DrCommunication.owner_user_id == user.id,
                                                 DrCommunication.id.in_(data.comm_ids or [0])).all()
        ids = list(dict.fromkeys(by_key[(m.contact_id, m.subject or "")] for m in asked
                                 if (m.contact_id, m.subject or "") in by_key))
    if not ids:
        raise HTTPException(status_code=400, detail="No failed emails to resend")
    if len(ids) == 1 and not data.all_failed:
        new = _resend_one(db, still[ids[0]], user.id, _api_base(data))
        if not new.success:
            raise HTTPException(status_code=502, detail=f"Resend failed again: {new.error or 'unknown error'}")
        return {"sent": 1, "queued": 0}
    background.add_task(_resend_batch, ids, user.id, _api_base(data))
    return {"sent": 0, "queued": len(ids)}


# ── Public unsubscribe link (in newsletters) ─────────────

@router.get("/public/dr-comms/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe(token: str, db: Session = Depends(get_db)):
    c = db.query(DrContact).filter(DrContact.unsub_token == token).first()
    if c and not c.unsubscribed:
        c.unsubscribed = True
        _add_comm(db, c, "note", "Unsubscribed from newsletters (clicked the link in an email)", direction="in")
        db.commit()
    msg = ("You have been unsubscribed. You will not receive our newsletters any more."
           if c else "This unsubscribe link is not valid.")
    return HTMLResponse(f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Unsubscribe</title></head><body style="font-family:Arial,sans-serif;display:flex;align-items:center;
justify-content:center;min-height:90vh;background:#f8fafc;color:#1f2937"><div style="background:#fff;border:1px solid #e2e8f0;
border-radius:12px;padding:32px;max-width:420px;text-align:center"><h2 style="margin:0 0 8px">Unsubscribe</h2>
<p style="margin:0;color:#475569">{html.escape(msg)}</p></div></body></html>""")


# ── Public: opens, clicks and poll answers from an email ──

_GIF = bytes.fromhex("47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")
_OPEN_REPEAT = timedelta(seconds=60)     # one opening can load the picture several times
_NO_STORE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache",
             "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"}


def _by_track(db: Session, token: str) -> Optional[DrCommunication]:
    return db.query(DrCommunication).filter(DrCommunication.track_token == token).first() if token else None


def _add_event(db: Session, m: DrCommunication, kind: str, detail: Optional[str] = None, *, poll_id=None, vote_id=None):
    if kind != "vote":                   # refreshes and double loads are one open / one click
        since = datetime.utcnow() - _OPEN_REPEAT
        last = (db.query(DrEmailEvent).filter(DrEmailEvent.comm_id == m.id, DrEmailEvent.kind == kind,
                                              DrEmailEvent.detail == detail if detail else DrEmailEvent.detail.is_(None),
                                              DrEmailEvent.created_at >= since).first())
        if last:
            return
    db.add(DrEmailEvent(comm_id=m.id, kind=kind, detail=detail, poll_id=poll_id, vote_id=vote_id))


@router.get("/public/dr-comms/open/{token}.gif")
def track_open(token: str, db: Session = Depends(get_db)):
    m = _by_track(db, token)
    if m:
        _add_event(db, m, "open")
        db.commit()
    return Response(content=_GIF, media_type="image/gif", headers=_NO_STORE)


@router.get("/public/dr-comms/click/{token}")
def track_click(token: str, u: str = Query(...), s: str = Query(...), db: Session = Depends(get_db)):
    if not dr_email.valid_signature(token, u, s) or not re.match(r"https?://", u, re.I):
        raise HTTPException(status_code=400, detail="This link is not valid")
    m = _by_track(db, token)
    if m:
        _add_event(db, m, "click", u[:2000])
        db.commit()
    return RedirectResponse(u, status_code=302, headers=_NO_STORE)


def _page(title: str, inner: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>
*{{box-sizing:border-box}}body{{margin:0;font-family:Arial,Helvetica,sans-serif;background:#f8fafc;color:#1f2937;padding:32px 16px}}
main{{max-width:600px;margin:0 auto;background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:28px}}
h1{{font-size:22px;margin:0 0 6px}}.sub{{color:#475569;font-size:14px;margin:0 0 20px}}
fieldset{{border:0;padding:0;margin:0 0 22px}}legend{{font-weight:bold;font-size:16px;margin-bottom:10px;padding:0}}
.opt{{display:flex;gap:10px;align-items:center;border:1px solid #cbd5e1;border-radius:8px;padding:12px 14px;margin-bottom:8px;cursor:pointer}}
.opt:has(input:checked){{border-color:#2f8541;background:#f0f8f2}}input{{accent-color:#2f8541;width:18px;height:18px;flex:none}}
textarea{{width:100%;min-height:90px;border:1px solid #cbd5e1;border-radius:8px;padding:10px;font:inherit}}
button{{width:100%;background:#2a7a3b;color:#fff;border:0;border-radius:8px;padding:14px;font-size:16px;font-weight:bold;cursor:pointer}}
.err{{background:#fef2f2;color:#991b1b;border-radius:8px;padding:10px 14px;margin-bottom:16px;font-size:14px}}
.res{{margin-bottom:10px;font-size:14px}}.bar{{height:8px;background:#e2e8f0;border-radius:4px;margin-top:4px;overflow:hidden}}
.bar i{{display:block;height:100%;background:#3ea151}}</style></head><body><main>{inner}</main></body></html>""",
                        status_code=status, headers=_NO_STORE)


def _message_page(title: str, text: str, status: int = 200) -> HTMLResponse:
    return _page(title, f"<h1>{html.escape(title)}</h1><p class='sub' style='margin:0'>{html.escape(text)}</p>", status)


def _email_poll(db: Session, token: str, poll_id: int):
    """(email, doctor, poll) when this email really carried this poll, else Nones."""
    m = _by_track(db, token)
    if not m or not dr_email.has_poll(m.body, poll_id):
        return None, None, None
    p = db.query(Poll).filter(Poll.id == poll_id, Poll.user_id == m.owner_user_id).first()
    return m, db.query(DrContact).filter(DrContact.id == m.contact_id).first(), p


def _poll_form(p: Poll, c: DrContact, answers: dict, error: str = "") -> HTMLResponse:
    parts = []
    for qi, q in enumerate(_get_questions(p)):
        chosen = answers.get(str(qi))
        if q.get("type", "choice") == "text":
            val = html.escape(chosen) if isinstance(chosen, str) else ""
            field = f"<textarea name='q{qi}' maxlength='5000' aria-label='Your answer'>{val}</textarea>"
        else:
            kind = "checkbox" if q.get("allow_multiple") else "radio"
            field = "".join(
                f"<label class='opt'><input type='{kind}' name='q{qi}' value='{oi}'"
                f"{' checked' if isinstance(chosen, list) and oi in chosen else ''}>"
                f"<span>{html.escape(dr_email.option_label(o, oi))}</span></label>"
                for oi, o in enumerate(q.get("options") or []))
        parts.append(f"<fieldset><legend>{html.escape(q.get('title') or '')}</legend>{field}</fieldset>")
    err = f"<div class='err' role='alert'>{html.escape(error)}</div>" if error else ""
    return _page(p.title, f"<h1>{html.escape(p.title)}</h1><p class='sub'>Your answer is saved with your name, "
                          f"{html.escape(c.name)}.</p>{err}<form method='post'>{''.join(parts)}"
                          "<button type='submit'>Submit answer</button></form>", 400 if error else 200)


def _poll_unavailable(p: Optional[Poll]) -> Optional[HTMLResponse]:
    if not p:
        return _message_page("Poll not found", "This poll link is not valid any more.", 404)
    if p.status != PollStatus.active:
        return _message_page("Poll closed", "This poll is not taking answers right now.", 410)
    return None


@router.get("/public/dr-comms/poll/{token}/{poll_id}", response_class=HTMLResponse)
def email_poll(token: str, poll_id: int, q: Optional[int] = None, o: Optional[int] = None,
               db: Session = Depends(get_db)):
    """Opened from a poll button. It only pre-selects the answer: mail security scanners
    open every link in an email, so a vote on GET would be cast by them."""
    m, c, p = _email_poll(db, token, poll_id)
    gone = _poll_unavailable(p if c else None)
    if gone:
        return gone
    _add_event(db, m, "click", f"Poll: {p.title}")
    db.commit()
    return _poll_form(p, c, {str(q): [o]} if q is not None and o is not None else {})


async def _form_data(request: Request):
    return await request.form()


@router.post("/public/dr-comms/poll/{token}/{poll_id}", response_class=HTMLResponse)
def email_poll_vote(token: str, poll_id: int, form=Depends(_form_data), db: Session = Depends(get_db)):
    m, c, p = _email_poll(db, token, poll_id)
    gone = _poll_unavailable(p if c else None)
    if gone:
        return gone
    # One answer per doctor: hold the doctor's row so a double tap cannot vote twice.
    # New transaction first, else MySQL would keep showing us the state before the lock.
    contact_id = c.id
    db.commit()
    db.query(DrContact.id).filter(DrContact.id == contact_id).with_for_update().first()

    questions, answers, summary = _get_questions(p), {}, []
    for qi, q in enumerate(questions):
        raw = [v for v in form.getlist(f"q{qi}") if isinstance(v, str) and v.strip()]
        if not raw:
            continue
        if q.get("type", "choice") == "text":
            answers[str(qi)] = raw[0].strip()[:5000]
            summary.append(f"{q.get('title')}: {answers[str(qi)]}")
            continue
        opts = q.get("options") or []
        picked = sorted({int(v) for v in raw if v.isascii() and v.isdigit() and int(v) < len(opts)})
        if not picked or (len(picked) > 1 and not q.get("allow_multiple")):
            return _poll_form(p, c, answers, "Please choose from the answers shown.")
        answers[str(qi)] = picked
        summary.append(f"{q.get('title')}: {', '.join(dr_email.option_label(opts[i], i) for i in picked)}")
    if not answers:
        return _poll_form(p, c, {}, "Please answer at least one question.")

    prev = (db.query(DrEmailEvent).join(DrCommunication, DrCommunication.id == DrEmailEvent.comm_id)
            .filter(DrCommunication.contact_id == c.id, DrEmailEvent.kind == "vote", DrEmailEvent.poll_id == p.id)
            .order_by(DrEmailEvent.id.desc()).first())
    vote = (db.query(PollVote).filter(PollVote.id == prev.vote_id, PollVote.poll_id == p.id).first()
            if prev else None)
    changed, text = bool(vote), "; ".join(summary)
    if not vote:
        vote = PollVote(poll_id=p.id)
        db.add(vote)
    vote.selected_options, vote.voter_name, vote.voter_email = json.dumps(answers), c.name[:255], (c.email or "")[:255] or None
    db.flush()
    _add_event(db, m, "vote", text, poll_id=p.id, vote_id=vote.id)
    if not changed or prev.detail != text:
        _add_comm(db, c, "note", f"{'Changed the answer to' if changed else 'Answered'} the poll \"{p.title}\" from an email. {text}",
                  direction="in")
    db.commit()

    results = ""
    if p.show_results:
        db.refresh(p)
        tallies, people = _compute_tallies(p.votes, len(questions)), _respondent_counts(p.votes)
        for qi, q in enumerate(questions):
            if q.get("type", "choice") == "text" or not people.get(str(qi)):
                continue
            results += f"<h2 style='font-size:16px;margin:22px 0 10px'>{html.escape(q.get('title') or '')}</h2>"
            for oi, opt in enumerate(q.get("options") or []):
                pct = round(100 * tallies.get(str(qi), {}).get(str(oi), 0) / people[str(qi)])
                results += (f"<div class='res'>{html.escape(dr_email.option_label(opt, oi))} · {pct}%"
                            f"<div class='bar'><i style='width:{pct}%'></i></div></div>")
    return _page("Thank you", "<h1>Thank you</h1><p class='sub' style='margin:0'>Your answer is saved. To change it, "
                              f"open the poll from the email again.</p>{results}")
