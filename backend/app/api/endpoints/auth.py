import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import verify_password, get_password_hash, create_access_token, get_login_user, workspace_of
from app.models.user import User
from app.core.permissions import modules_for
from app.core.services import granted_for, effective_for
from app.services import dr_accounts
from app.schemas.user import UserCreate, UserLogin, UserResponse, Token

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _member_view(user: User, db: Session) -> dict:
    """What the app needs to know about who is signed in."""
    if user.role != "user":
        return {"granted": granted_for(user), "effective": effective_for(user), "permissions": None,
                "is_org_admin": False}
    owner, perms = workspace_of(user, db)
    if perms is None:
        return {"granted": granted_for(user), "effective": effective_for(user), "permissions": None,
                "is_org_admin": True}
    # A member's modules are the ones their roles let them open.
    services = [s for m in modules_for(granted_for(owner)) if m["services"] and f"{m['key']}.view" in perms
                for s in m["services"] if s == m["key"]]
    return {"granted": services, "effective": services, "permissions": perms, "is_org_admin": False}


@router.post("/register", response_model=UserResponse, status_code=201)
def register(user_data: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == user_data.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        email=user_data.email,
        full_name=user_data.full_name,
        hashed_password=get_password_hash(user_data.password),
        role="user",   # sign-up is public: never take the role from the request
        organization=user_data.organization,
        allowed_services=json.dumps(user_data.allowed_services) if user_data.allowed_services else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _doctor_login(credentials: UserLogin, db: Session) -> dict:
    """Sign in a doctor from the KOL Database. Their token opens the doctor portal only."""
    found = dr_accounts.matching(db, credentials.email, credentials.password)
    if not found:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    usable = [a for a in found if a.is_active and dr_accounts.organisation_of(db, a)]
    if not usable:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    if credentials.account_id is not None:
        usable = [a for a in usable if a.id == credentials.account_id]
        if not usable:
            raise HTTPException(status_code=401, detail="Invalid email or password")
    if len(usable) > 1:
        return {"choose": [{"id": a.id, "organization": dr_accounts.organisation_name(dr_accounts.organisation_of(db, a))}
                           for a in usable]}
    a = usable[0]
    a.last_login_at = datetime.utcnow()
    db.commit()
    return {"access_token": dr_accounts.session_token(a), "token_type": "bearer",
            "user": {"id": a.id, "email": a.email, "full_name": a.contact.name, "role": "doctor"}}


@router.post("/login", response_model=Token)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == credentials.email).first()
    if not user or not verify_password(credentials.password, user.hashed_password):
        return _doctor_login(credentials, db)     # same page for everyone
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    role_str = user.role.value if hasattr(user.role, 'value') else str(user.role)
    token = create_access_token(data={"sub": str(user.id), "role": role_str})
    view = _member_view(user, db)
    try:
        services = json.loads(user.allowed_services) if user.allowed_services else None
    except (json.JSONDecodeError, TypeError):
        services = None

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": role_str,
            "organization": user.organization,
            "allowed_services": services,
            "granted_services": view["granted"],
            "effective_services": view["effective"],
        }
    }


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_login_user), db: Session = Depends(get_db)):
    # Attached to the instance, not stored — Pydantic picks them up via
    # from_attributes and the UI gets ready-made lists.
    view = _member_view(current_user, db)
    current_user.granted_service_list = view["granted"]
    current_user.effective_services = view["effective"]
    current_user.permissions = view["permissions"]
    current_user.is_org_admin = view["is_org_admin"]
    return current_user
