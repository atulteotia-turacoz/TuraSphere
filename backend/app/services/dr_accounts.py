"""Doctor logins: creating them, their passwords, and the emails about them."""
import hashlib
import html
import re
import secrets
from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models.dr_account import DrAccount
from app.models.dr_communication import DrContact
from app.models.user import User
from app.services import email_service

EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
MIN_PASSWORD, MAX_PASSWORD_BYTES = 8, 72          # bcrypt reads 72 bytes at most
RESET_MINUTES, RESET_GAP_MINUTES = 60, 2
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"   # no 0/O, 1/l/I


def generate_password() -> str:
    while True:
        p = "".join(secrets.choice(_ALPHABET) for _ in range(12))
        if any(c.isdigit() for c in p) and any(c.isupper() for c in p) and any(c.islower() for c in p):
            return p


def password_problem(p: str) -> Optional[str]:
    if len(p) < MIN_PASSWORD:
        return f"The password must have at least {MIN_PASSWORD} characters"
    if len(p.encode()) > MAX_PASSWORD_BYTES:
        return "The password is too long"
    return None


def set_password(a: DrAccount, plain: str, *, temporary: bool) -> None:
    """Also signs out every open session and cancels any reset link."""
    a.hashed_password = get_password_hash(plain)
    a.must_change_password = temporary
    a.session_version = (a.session_version or 0) + 1
    a.reset_token_hash = None


def organisation_of(db: Session, a: DrAccount) -> Optional[User]:
    """The organisation's account, or None when it is switched off."""
    owner = db.query(User).filter(User.id == a.contact.owner_user_id).first()
    return owner if owner is not None and owner.is_active else None


def organisation_name(owner: User) -> str:
    return owner.organization or owner.full_name


def matching(db: Session, email: str, password: str) -> List[DrAccount]:
    """Accounts this email and password open. More than one only when two
    organisations know the doctor and the passwords are the same."""
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        return []
    rows = db.query(DrAccount).filter(func.lower(DrAccount.email) == email.strip().lower()).all()
    return [a for a in rows if verify_password(password, a.hashed_password)]


def session_token(a: DrAccount) -> str:
    # `typ` makes every team endpoint refuse it (security.get_login_user).
    return create_access_token({"sub": str(a.id), "typ": "doctor", "ver": a.session_version})


def _site() -> str:
    return (settings.APP_PUBLIC_URL or "http://localhost:3000").rstrip("/")


def login_url() -> str:
    return f"{_site()}/login"


def _send(db: Session, a: DrAccount, subject: str, inner: str, secret: Optional[str]) -> Optional[str]:
    """Send, keeping `secret` out of the email log. Returns what went wrong, or None."""
    body = ("<div style='font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.6;color:#1f2937;"
            f"max-width:600px;margin:0 auto;padding:8px'><p>Dear {html.escape(a.contact.name)},</p>{inner}</div>")
    text = re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</p>|<br>", "\n", body)))).strip()
    log = email_service.send_email(
        db, to=a.email, subject=subject, body_html=body, body_text=text, owner_user_id=a.contact.owner_user_id,
        log_body=body.replace(html.escape(secret), "••••••••") if secret else body)
    if not log.success:
        return log.error or "The email could not be sent"
    # Without an SMTP server email_service only prints the message.
    return "No email server is set up, so nothing was sent" if (log.error or "").startswith("(no SMTP") else None


def send_login_details(db: Session, a: DrAccount, password: Optional[str], *, new: bool) -> Optional[str]:
    org = html.escape(organisation_name(db.get(User, a.contact.owner_user_id)))
    first = (f"{org} has created an account for you. You can see your advisory boards and meetings there."
             if new else f"Your login details for {org} have changed.")
    pw = (f"Temporary password: <strong>{html.escape(password)}</strong></p>"
          "<p>You will choose your own password when you first sign in." if password else "Your password is unchanged.")
    url = html.escape(login_url())
    return _send(db, a, "Your login details", f"<p>{first}</p><p>Sign in at: <a href='{url}'>{url}</a><br>"
                 f"Email: <strong>{html.escape(a.email)}</strong><br>{pw}</p>", password)


def hash_reset(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def send_reset_links(db: Session, email: str) -> None:
    """One link per account with this email. Says nothing about whether there is one."""
    now = datetime.utcnow()
    for a in db.query(DrAccount).filter(func.lower(DrAccount.email) == email.strip().lower(),
                                        DrAccount.is_active.is_(True)).all():
        owner = organisation_of(db, a)
        if owner is None or (a.reset_sent_at and now - a.reset_sent_at < timedelta(minutes=RESET_GAP_MINUTES)):
            continue
        token = secrets.token_urlsafe(32)
        a.reset_token_hash, a.reset_sent_at = hash_reset(token), now
        db.commit()
        url = f"{_site()}/reset-password#{token}"      # after '#': never sent to a server or its logs
        _send(db, a, "Reset your password",
              f"<p>Use this link to choose a new password for your account with {html.escape(organisation_name(owner))}. "
              f"It works for {RESET_MINUTES} minutes.</p><p><a href='{url}'>{url}</a></p>"
              "<p>If you did not ask for this, you can ignore this email.</p>", token)


def by_reset_token(db: Session, token: str) -> Optional[DrAccount]:
    a = db.query(DrAccount).filter(DrAccount.reset_token_hash == hash_reset(token or "")).first()
    if a is None or not a.is_active or not a.reset_sent_at or organisation_of(db, a) is None \
            or datetime.utcnow() - a.reset_sent_at > timedelta(minutes=RESET_MINUTES):
        return None
    return a


def email_taken(db: Session, email: str, owner_id: int, contact_id: int) -> Optional[str]:
    """Why this sign-in email cannot be used for this doctor, or None."""
    if db.query(User.id).filter(func.lower(User.email) == email).first():
        return "This email already belongs to a team user's login. Use another email for the doctor."
    other = (db.query(DrContact.name).join(DrAccount, DrAccount.contact_id == DrContact.id)
             .filter(DrContact.owner_user_id == owner_id, DrContact.id != contact_id,
                     func.lower(DrAccount.email) == email).first())
    return f"{other[0]} already signs in with this email. Use another email." if other else None
