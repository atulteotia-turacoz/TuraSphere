"""Dr Communications (Assessments → Dr Communications tab).

An outreach list of doctors (imported from a calling sheet or added by hand),
reusable email / newsletter templates, and a per-doctor log of every
communication: calls, WhatsApp, emails sent from here, replies and notes.

This is the KOL Database: the one place doctors are added. Advisory boards pick
from it, and a doctor's login (DrAccount) belongs to a record here. Assessed HCP
profiles stay separate.
"""
import re
from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, ForeignKey
from sqlalchemy.dialects.mysql import MEDIUMTEXT

from app.core.database import Base
from app.models.org import MemberOwned

# A designed HTML emailer is easily larger than MySQL's 64 KB TEXT.
LongBody = Text().with_variant(MEDIUMTEXT(), "mysql")


class DrContact(MemberOwned, Base):
    __tablename__ = "dr_contacts"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)       # full name, kept in step with the parts below
    title = Column(String(30), nullable=True)        # Dr, Prof, Mr, …
    first_name = Column(String(100), nullable=True)
    middle_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    speciality = Column(String(255), nullable=True)
    region = Column(String(255), nullable=True, index=True)
    institution = Column(String(255), nullable=True)   # hospital / affiliation
    email = Column(String(320), nullable=True, index=True)
    phone = Column(String(64), nullable=True)
    # interested | not_interested | awaiting | invalid | no_contact | new
    status = Column(String(32), nullable=False, default="new", index=True)
    status_note = Column(Text, nullable=True)       # the sheet's own wording / latest remark
    source = Column(String(255), nullable=True)     # e.g. the imported file name
    unsubscribed = Column(Boolean, nullable=False, default=False)
    unsub_token = Column(String(64), nullable=True, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class DrEmailTemplate(MemberOwned, Base):
    __tablename__ = "dr_email_templates"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    # Email type: Email, Newsletter, Invitation, … or any type the user adds.
    kind = Column(String(50), nullable=False, default="Email")
    subject = Column(String(500), nullable=False)
    body = Column(LongBody, nullable=False)      # {{placeholders}}, [[image:ID]], [[poll:ID]]
    body_format = Column(String(10), nullable=False, default="text", server_default="text")   # text | html
    attachments = Column(Text, nullable=True)    # JSON list of DrAttachment ids sent with this template
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class DrCommunication(Base):
    __tablename__ = "dr_communications"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    contact_id = Column(Integer, ForeignKey("dr_contacts.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = Column(String(20), nullable=False)       # call | whatsapp | email | newsletter (older rows) | note
    email_type = Column(String(50), nullable=True)     # for emails sent from here: the type used
    direction = Column(String(10), nullable=False, default="out")   # out | in
    subject = Column(String(500), nullable=True)
    body = Column(LongBody, nullable=True)             # as sent, without tracking (see services/dr_email)
    success = Column(Boolean, nullable=False, default=True)
    error = Column(Text, nullable=True)
    email_log_id = Column(Integer, ForeignKey("email_logs.id", ondelete="SET NULL"), nullable=True)
    template_id = Column(Integer, ForeignKey("dr_email_templates.id", ondelete="SET NULL"), nullable=True)
    conference_id = Column(Integer, ForeignKey("conferences.id", ondelete="SET NULL"), nullable=True, index=True)
    attachments = Column(Text, nullable=True)          # JSON [{id, name}] of files attached to this email
    track_token = Column(String(64), nullable=True, unique=True, index=True)   # in this email's links
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    occurred_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class DrEmailEvent(Base):
    """What a doctor did with an email sent from here: opened it, clicked a link, or
    answered a poll in it. No IP address or device details are kept."""
    __tablename__ = "dr_email_events"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    comm_id = Column(Integer, ForeignKey("dr_communications.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(10), nullable=False)          # open | click | vote
    detail = Column(Text, nullable=True)               # the link clicked, or the answers given
    poll_id = Column(Integer, nullable=True, index=True)
    vote_id = Column(Integer, nullable=True)           # poll_votes.id, so a changed answer replaces it
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class DrAttachment(MemberOwned, Base):
    """A file uploaded for Dr Communications emails: attached to an email, or (images)
    shown inside the message through its public link."""
    __tablename__ = "dr_attachments"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    stored_path = Column(String(500), nullable=False)
    mime = Column(String(120), nullable=False)
    size = Column(Integer, nullable=False)
    token = Column(String(64), nullable=False, unique=True, index=True)   # public link for inline images
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


# ── Name parts ──────────────────────────────────────────
_TITLES = {"dr": "Dr", "prof": "Prof", "mrs": "Mrs", "mr": "Mr", "ms": "Ms", "miss": "Miss"}
_TITLE_RE = re.compile(r"^\s*(dr|prof|mrs|mr|ms|miss)\b\.?\s*", re.I)


def split_name(full):
    """'Dr. Sukanya Banerjee' → ('Dr', 'Sukanya', None, 'Banerjee'); 'Dr.S. Nithya Priya' →
    ('Dr', 'S.', 'Nithya', 'Priya'). First word is the first name, the last word the last
    name, anything between is the middle name."""
    s = re.sub(r"\s+", " ", str(full or "")).strip()
    title = None
    m = _TITLE_RE.match(s)
    if m and s[m.end():].strip():
        title = _TITLES[m.group(1).lower()]
        s = s[m.end():].strip()
    parts = s.split(" ") if s else []
    if not parts:
        return title, None, None, None
    if len(parts) == 1:
        return title, parts[0], None, None
    return title, parts[0], (" ".join(parts[1:-1]) or None), parts[-1]


def join_name(title, first, middle, last) -> str:
    return " ".join(p.strip() for p in (title, first, middle, last) if p and p.strip())
