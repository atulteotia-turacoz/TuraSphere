"""Users & Roles: an organisation admin's team.

Every query here is limited to the signed-in admin's own organisation
(owner_user_id / org_owner_id == admin.id).
"""
import json
import re
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import ACTION_LABELS, DATA_MODULES, clean_permissions, modules_for
from app.core.security import get_org_admin, get_password_hash
from app.core.services import granted_for
from app.core.workspace import member_access, shareable_model
from app.models.org import OrgDataAccess, OrgRole, OrgUserRole
from app.models.user import User
from app.services import org_team

router = APIRouter(prefix="/team", tags=["Users & Roles"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8


# ── Roles ────────────────────────────────────────────────

class RoleIn(BaseModel):
    name: str
    description: Optional[str] = None
    permissions: List[str] = []


def _role_dict(r: OrgRole, services, users: int = 0) -> dict:
    return {"id": r.id, "name": r.name, "description": r.description,
            "permissions": clean_permissions(json.loads(r.permissions or "[]"), services), "user_count": users}


def _role(role_id: int, db: Session, admin: User) -> OrgRole:
    r = db.query(OrgRole).filter(OrgRole.id == role_id, OrgRole.owner_user_id == admin.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Role not found")
    return r


def _save_role(r: OrgRole, data: RoleIn, db: Session, admin: User) -> dict:
    name = data.name.strip()
    perms = clean_permissions(data.permissions, granted_for(admin))
    if not name:
        raise HTTPException(status_code=400, detail="Give the role a name")
    if len(name) > 100:
        raise HTTPException(status_code=400, detail="Role name is too long (100 characters at most)")
    if not perms:
        raise HTTPException(status_code=400, detail="Tick at least one permission")
    clash = db.query(OrgRole.id).filter(OrgRole.owner_user_id == admin.id, OrgRole.name == name)
    if r.id:
        clash = clash.filter(OrgRole.id != r.id)
    if clash.first():
        raise HTTPException(status_code=409, detail=f"You already have a role called {name}")
    r.name, r.permissions = name, json.dumps(perms)
    r.description = (data.description or "").strip()[:500] or None
    db.add(r)
    db.commit()
    db.refresh(r)
    return _role_dict(r, granted_for(admin), db.query(OrgUserRole).filter(OrgUserRole.role_id == r.id).count())


@router.get("/catalog")
def catalog(admin: User = Depends(get_org_admin)):
    """Modules and permissions this organisation can give out."""
    return {"modules": modules_for(granted_for(admin)), "actions": ACTION_LABELS}


@router.get("/roles")
def list_roles(db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    roles = db.query(OrgRole).filter(OrgRole.owner_user_id == admin.id).order_by(OrgRole.name).all()
    counts: Dict[int, int] = {}
    for (rid,) in db.query(OrgUserRole.role_id).filter(OrgUserRole.role_id.in_([r.id for r in roles])):
        counts[rid] = counts.get(rid, 0) + 1
    services = granted_for(admin)
    return [_role_dict(r, services, counts.get(r.id, 0)) for r in roles]


@router.post("/roles", status_code=201)
def create_role(data: RoleIn, db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    return _save_role(OrgRole(owner_user_id=admin.id), data, db, admin)


@router.put("/roles/{role_id}")
def update_role(role_id: int, data: RoleIn, db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    return _save_role(_role(role_id, db, admin), data, db, admin)


@router.delete("/roles/{role_id}")
def delete_role(role_id: int, db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    r = _role(role_id, db, admin)
    db.query(OrgUserRole).filter(OrgUserRole.role_id == r.id).delete(synchronize_session=False)
    db.delete(r)
    db.commit()
    return {"detail": "Role deleted"}


# ── Users ────────────────────────────────────────────────

class AccessIn(BaseModel):
    scope: Literal["own", "selected", "all"] = "own"
    people: List[int] = []
    records: List[int] = []


class MemberIn(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None
    role_ids: Optional[List[int]] = None
    access: Optional[Dict[str, AccessIn]] = None


def _member(user_id: int, db: Session, admin: User) -> User:
    u = db.query(User).filter(User.id == user_id, User.org_owner_id == admin.id).first()
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    return u


def _member_dict(u: User, db: Session) -> dict:
    roles = (db.query(OrgRole.id, OrgRole.name).join(OrgUserRole, OrgUserRole.role_id == OrgRole.id)
             .filter(OrgUserRole.user_id == u.id).order_by(OrgRole.name).all())
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "is_active": u.is_active,
            "roles": [{"id": i, "name": n} for i, n in roles], "access": member_access(db, u.id),
            "created_at": u.created_at.isoformat() if u.created_at else None}


def _apply(u: User, data: MemberIn, db: Session, admin: User) -> dict:
    """Validate and save; nothing is written unless all of it is valid."""
    if data.full_name is not None:
        if not data.full_name.strip():
            raise HTTPException(status_code=400, detail="Enter the user's name")
        u.full_name = data.full_name.strip()[:255]
    if data.email is not None:
        email = data.email.strip().lower()
        if not _EMAIL_RE.match(email) or len(email) > 255:
            raise HTTPException(status_code=400, detail="Enter a valid email address")
        if db.query(User.id).filter(User.email == email, User.id != (u.id or 0)).first():
            raise HTTPException(status_code=409, detail="This email already has an account")
        u.email = email
    if data.password:
        if len(data.password) < MIN_PASSWORD:
            raise HTTPException(status_code=400, detail=f"Password needs at least {MIN_PASSWORD} characters")
        if len(data.password.encode()) > 72:   # bcrypt's limit
            raise HTTPException(status_code=400, detail="Password is too long (72 characters at most)")
        u.hashed_password = get_password_hash(data.password)
    if data.is_active is not None:
        u.is_active = data.is_active

    role_ids = None
    if data.role_ids is not None:
        role_ids = set(data.role_ids)
        found = {i for (i,) in db.query(OrgRole.id).filter(OrgRole.owner_user_id == admin.id,
                                                           OrgRole.id.in_(role_ids))}
        if found != role_ids:
            raise HTTPException(status_code=400, detail="One of the roles no longer exists. Reload and try again")

    access = {}
    if data.access is not None:
        people_ok = {admin.id} | {i for (i,) in db.query(User.id).filter(User.org_owner_id == admin.id)}
        for module, a in data.access.items():
            if module not in DATA_MODULES:
                raise HTTPException(status_code=400, detail=f"Unknown module: {module}")
            chosen = a.scope == "selected"
            people = [p for p in dict.fromkeys(a.people) if p in people_ok and p != u.id] if chosen else []
            records = []
            if chosen and a.records:
                model = shareable_model(module)
                records = [i for (i,) in db.query(model.id).filter(_owner_col(model) == admin.id,
                                                                   model.id.in_(a.records))]
            access[module] = (a.scope, people, records)

    try:
        db.add(u)
        db.flush()
        if role_ids is not None:
            db.query(OrgUserRole).filter(OrgUserRole.user_id == u.id).delete(synchronize_session=False)
            db.add_all([OrgUserRole(user_id=u.id, role_id=i) for i in role_ids])
        for module, (scope, people, records) in access.items():
            db.merge(OrgDataAccess(user_id=u.id, module=module, scope=scope,
                                   people=json.dumps(people), records=json.dumps(records)))
        db.commit()
    except IntegrityError:   # the same email or role change, saved twice at once
        db.rollback()
        raise HTTPException(status_code=409, detail="This was changed at the same time elsewhere. Reload and try again")
    db.refresh(u)
    return _member_dict(u, db)


@router.get("/users")
def list_members(db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    rows = db.query(User).filter(User.org_owner_id == admin.id).order_by(User.full_name).all()
    return [_member_dict(u, db) for u in rows]


@router.post("/users", status_code=201)
def create_member(data: MemberIn, db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    if not (data.full_name or "").strip() or not data.email or not data.password:
        raise HTTPException(status_code=400, detail="Name, email and password are required")
    u = User(role="user", org_owner_id=admin.id, organization=admin.organization, is_active=True)
    return _apply(u, data, db, admin)


@router.put("/users/{user_id}")
def update_member(user_id: int, data: MemberIn, db: Session = Depends(get_db),
                  admin: User = Depends(get_org_admin)):
    return _apply(_member(user_id, db, admin), data, db, admin)


@router.delete("/users/{user_id}")
def delete_member(user_id: int, db: Session = Depends(get_db), admin: User = Depends(get_org_admin)):
    org_team.remove_member(db, _member(user_id, db, admin))
    return {"detail": "User deleted. Their records are now yours."}


# ── Records to share one by one ──────────────────────────

def _owner_col(model):
    return next(getattr(model, c) for c in ("user_id", "owner_user_id", "created_by") if hasattr(model, c))


def _label_cols(model):
    names = ("full_name", "name", "title", "label", "first_name", "last_name", "email")
    return [getattr(model, n) for n in names if hasattr(model, n)]


def _label(r) -> str:
    for n in ("full_name", "name"):
        if getattr(r, n, None):
            return getattr(r, n)
    if hasattr(r, "first_name"):
        return " ".join(x for x in (r.title, r.first_name, r.last_name) if x) or r.email or f"#{r.id}"
    return getattr(r, "title", None) or getattr(r, "label", None) or f"#{r.id}"


@router.get("/records/{module}")
def list_records(module: str, q: str = "", ids: str = "", db: Session = Depends(get_db),
                 admin: User = Depends(get_org_admin)):
    """Records of a module, newest first: a search for the picker, or the given ids."""
    if module not in DATA_MODULES:
        raise HTTPException(status_code=404, detail="Unknown module")
    model = shareable_model(module)
    query = db.query(model).filter(_owner_col(model) == admin.id)
    if ids:
        query = query.filter(model.id.in_([int(i) for i in ids.split(",") if i.isdigit()]))
    elif q.strip():
        # Each word has to appear somewhere, so "asha rao" finds first + last name.
        for word in q.split()[:6]:
            query = query.filter(or_(*[c.contains(word, autoescape=True) for c in _label_cols(model)]))
    if hasattr(model, "moved_contact_id"):       # now in the KOL Database, picked there
        query = query.filter(model.moved_contact_id.is_(None))
    rows = query.order_by(model.id.desc()).limit(500 if ids else 50).all()
    names = {u.id: u.full_name for u in db.query(User).filter(User.org_owner_id == admin.id)}
    return [{"id": r.id, "label": _label(r), "by": names.get(r.member_id, admin.full_name)} for r in rows]
