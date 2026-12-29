"""Doctor logins, managed from the doctor's panel in the KOL Database."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.endpoints.dr_communications import _add_comm, _own_contact
from app.core.database import get_db
from app.core.security import get_current_user
from app.core.workspace import all_members
from app.models.dr_account import DrAccount
from app.models.user import User
from app.services import dr_accounts as svc

router = APIRouter(prefix="/dr-comms/contacts/{contact_id}/account", tags=["Doctor logins"])


class AccountIn(BaseModel):
    email: Optional[str] = None
    password: Optional[str] = None          # typed by the admin …
    generate_password: bool = False         # … or made here
    is_active: Optional[bool] = None
    send_email: bool = False


def _dict(a: DrAccount) -> dict:
    return {"email": a.email, "is_active": a.is_active, "must_change_password": a.must_change_password,
            "last_login_at": a.last_login_at.isoformat() if a.last_login_at else None,
            "created_at": a.created_at.isoformat() if a.created_at else None}


def _account(db: Session, contact_id: int) -> Optional[DrAccount]:
    return db.query(DrAccount).filter(DrAccount.contact_id == contact_id).first()


def _email(db: Session, raw: Optional[str], owner: User, contact_id: int) -> str:
    email = (raw or "").strip().lower()
    if not svc.EMAIL_RE.match(email) or len(email) > 320:
        raise HTTPException(status_code=400, detail="Enter a valid email address for the login")
    with all_members(db):
        problem = svc.email_taken(db, email, owner.id, contact_id)
    if problem:
        raise HTTPException(status_code=409, detail=problem)
    return email


def _password(data: AccountIn) -> Optional[str]:
    if data.generate_password:
        return svc.generate_password()
    if not data.password:
        return None
    problem = svc.password_problem(data.password)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    return data.password


def _finish(db: Session, a: DrAccount, password: Optional[str], send: bool, note: str, user: User, new: bool) -> dict:
    """Save, then email. A failed email never undoes the change: the password is
    returned (this once) so it can be passed on by hand."""
    _add_comm(db, a.contact, "note", note, user_id=user.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This doctor already has a login. Reload the page.")
    db.refresh(a)
    error = svc.send_login_details(db, a, password, new=new) if send else None
    if send and error is None:
        _add_comm(db, a.contact, "note", f"Login details emailed to {a.email}", user_id=user.id)
        db.commit()
    db.refresh(a)
    return {"account": _dict(a), "password": password, "email_sent": send and error is None, "email_error": error}


@router.get("")
def get_account(contact_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = _account(db, _own_contact(db, user, contact_id).id)
    return {"account": _dict(a) if a else None}


@router.post("", status_code=201)
def create_account(contact_id: int, data: AccountIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    if _account(db, c.id):
        raise HTTPException(status_code=409, detail="This doctor already has a login")
    email = _email(db, data.email or c.email, user, c.id)
    password = _password(data) or svc.generate_password()
    a = DrAccount(contact_id=c.id, contact=c, email=email, session_version=0)
    svc.set_password(a, password, temporary=True)
    if not c.email:
        c.email = email
    db.add(a)
    return _finish(db, a, password, data.send_email, f"Login created ({email})", user, True)


@router.put("")
def update_account(contact_id: int, data: AccountIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    c = _own_contact(db, user, contact_id)
    a = _account(db, c.id)
    if a is None:
        raise HTTPException(status_code=404, detail="This doctor has no login yet")
    changes, password = [], _password(data)
    if data.email is not None and data.email.strip().lower() != a.email:
        a.email = _email(db, data.email, user, c.id)
        a.reset_token_hash = None
        changes.append(f"login email changed to {a.email}")
    if password:
        svc.set_password(a, password, temporary=True)
        changes.append("new password set")
    if data.is_active is not None and data.is_active != a.is_active:
        a.is_active = data.is_active
        a.session_version += 1
        changes.append("login switched on" if a.is_active else "login switched off")
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to change")
    text = ", ".join(changes)
    return _finish(db, a, password, data.send_email, text[0].upper() + text[1:], user, False)
