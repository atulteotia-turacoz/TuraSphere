from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


def get_login_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    """The person who signed in. Endpoints that work on data want get_current_user."""
    from app.models.user import User
    payload = decode_token(token)
    # Scoped tokens (client-portal sessions, recording play links) carry `typ`
    # and are only valid on their own routes, never as a login.
    if payload.get("typ"):
        raise HTTPException(status_code=401, detail="Invalid token")
    user_id = payload.get("sub")
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = db.query(User).filter(User.id == int(user_id)).first()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    return user


def workspace_of(user, db: Session):
    """(account whose data `user` works on, their permissions or None for all).
    For a team member this also limits `db` to the records they may see."""
    from app.core import workspace
    from app.models.user import User
    if user.org_owner_id is None:
        return user, None
    owner = db.query(User).filter(User.id == user.org_owner_id).first()
    # Only an ordinary account can have a team. Otherwise a member would inherit
    # the platform admin's rights over every organisation.
    if owner is None or not owner.is_active or owner.role != "user":
        raise HTTPException(status_code=403, detail="Your organisation's account is not active")
    perms = workspace.member_permissions(db, user, owner)
    workspace.enter(db, user, owner, perms)
    return owner, perms


def get_current_user(request: Request, user=Depends(get_login_user), db: Session = Depends(get_db)):
    """The account whose data this request works on.

    A team member gets their organisation admin's account back, once their roles
    are found to allow this endpoint. See app/core/workspace.py."""
    from app.core.permissions import allowed, denial
    owner, perms = workspace_of(user, db)
    endpoint = request.scope.get("endpoint")
    if perms is not None and not allowed(endpoint, set(perms)):
        raise HTTPException(status_code=403, detail=denial(endpoint))
    return owner


def get_org_admin(user=Depends(get_login_user)):
    if user.org_owner_id is not None:
        raise HTTPException(status_code=403, detail="Only your organisation admin can manage users and roles")
    if user.role != "user":
        raise HTTPException(status_code=403, detail="Platform admins manage accounts in the admin panel")
    return user


def get_current_admin(current_user=Depends(get_current_user)):
    if current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


def get_super_admin(current_user=Depends(get_current_user)):
    if current_user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Super admin access required")
    return current_user
