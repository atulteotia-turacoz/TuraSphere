"""One-time move of existing separate accounts into an organisation's team.

Runs at startup, so deploying the code is all a server needs. Each move happens
once per database (recorded in `data_migrations`) and in one transaction: either
the whole account moves or nothing changes.
"""
import json
import logging
from typing import Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.database import Base
from app.core.permissions import MODULES, clean_permissions
from app.core.services import granted_for
from app.models.assessment_parameter import AssessmentParameter, UserParameterPreference
from app.models.dr_communication import DrCommunication
from app.models.email_log import EmailLog
from app.models.kol_directory import KOLDirectoryEntry
from app.models.kol_pending import KOLPendingEntry
from app.models.master_data import MasterData
from app.models.meeting import BoardMeeting
from app.models.meeting_participant import MeetingParticipant
from app.models.org import DataMigration, MemberOwned, OrgDataAccess, OrgRole, OrgUserRole
from app.models.user import User
from app.services.org_team import has_members

logger = logging.getLogger(__name__)

# (existing account, organisation admin it joins)
TRANSFERS = [
    ("priyanka.biswaskarmakar@turacoz.com", "atul.teotia@turacoz.com"),
    ("anuradha.chatterjee@turacoz.com", "atul.teotia@turacoz.com"),
]

# Columns that, together with the owner, must be unique.
_UNIQUE_WITH_OWNER = {
    KOLDirectoryEntry: ["email"], KOLPendingEntry: ["x_username"],
    MasterData: ["type", "value"], AssessmentParameter: ["code"], MeetingParticipant: ["meeting_id"],
}


def run_transfers(db: Session, transfers=None) -> None:
    for email, admin_email in (TRANSFERS if transfers is None else transfers):
        try:
            # Written first: a second server process starting at the same moment
            # waits here, then finds the move already done.
            name = f"org-transfer:{email}"
            if db.get(DataMigration, name):
                continue
            db.add(DataMigration(name=name))
            db.flush()
            result = _transfer(db, email, admin_email)
            db.commit()
            print(f"[org transfer] {email} -> {admin_email}: {result}")
        except IntegrityError as e:
            db.rollback()
            if db.get(DataMigration, name) is None:
                logger.exception("Org transfer of %s failed; nothing was changed: %s", email, e)
        except Exception:
            db.rollback()      # tried again at the next start
            logger.exception("Org transfer of %s failed; nothing was changed", email)


def _account(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(func.lower(User.email) == email.lower()).first()


def _role(user: User) -> str:
    return getattr(user.role, "value", user.role)


def _transfer(db: Session, email: str, admin_email: str) -> str:
    user, admin = _account(db, email), _account(db, admin_email)
    if not user or not admin:
        return "skipped, account not in this database"
    if user.org_owner_id == admin.id:
        return "already in the team"
    if user.org_owner_id or admin.org_owner_id or _role(user) != "user" or _role(admin) != "user" \
            or has_members(db, user.id):
        return "skipped, not two ordinary separate accounts"

    moved: Dict[str, int] = {}
    left: Dict[str, int] = {}

    def move(model, column: str, **extra) -> List[int]:
        """Hand the user's rows to the admin. Rows the admin already has a twin of
        stay where they are; returns the ids of those twins."""
        col, a, twins, stay = getattr(model, column), aliased(model), [], []
        if model in _UNIQUE_WITH_OWNER:
            pairs = db.execute(select(model.id, a.id).where(
                col == user.id, getattr(a, column) == admin.id,
                *(getattr(a, k) == getattr(model, k) for k in _UNIQUE_WITH_OWNER[model]))).all()
            stay, twins = [p[0] for p in pairs], [p[1] for p in pairs]
        values = {column: admin.id, **extra}
        if "updated_at" in model.__table__.c:
            values["updated_at"] = model.__table__.c.updated_at      # moving is not an edit
        q = db.query(model).filter(col == user.id)
        if stay:
            q = q.filter(model.id.notin_(stay))
            left[model.__tablename__] = len(stay)
        n = q.update(values, synchronize_session=False)
        if n:
            moved[model.__tablename__] = n
        return twins

    # A custom scoring parameter must not start changing the organisation's scores.
    params = [i for (i,) in db.query(AssessmentParameter.id).filter(AssessmentParameter.created_by == user.id)]

    shared_kols: List[int] = []
    for mapper in list(Base.registry.mappers):
        model = mapper.class_
        if issubclass(model, MemberOwned):
            column = next(c for c in ("user_id", "owner_user_id", "created_by") if hasattr(model, c))
            twins = move(model, column, member_id=user.id)
            if model is KOLDirectoryEntry:
                shared_kols = twins
    move(DrCommunication, "owner_user_id")
    move(EmailLog, "owner_user_id")
    # The organiser's participant row is what makes them host, so it moves along.
    meetings = [i for (i,) in db.query(BoardMeeting.id).filter(BoardMeeting.organizer_id == user.id)]
    move(BoardMeeting, "organizer_id")
    if meetings:
        has_admin = select(MeetingParticipant.meeting_id).where(MeetingParticipant.user_id == admin.id)
        taken = {i for (i,) in db.execute(has_admin)}
        db.query(MeetingParticipant).filter(
            MeetingParticipant.user_id == user.id,
            MeetingParticipant.meeting_id.in_([m for m in meetings if m not in taken])
        ).update({MeetingParticipant.user_id: admin.id}, synchronize_session=False)
    move(MasterData, "user_id")
    move(AssessmentParameter, "created_by")
    for pid in params:
        if db.query(AssessmentParameter.id).filter_by(id=pid, created_by=admin.id).first():
            db.add(UserParameterPreference(user_id=admin.id, parameter_id=pid, is_enabled=False))

    # A role with the modules they already had, so they can carry on working.
    # Settings and billing are the organisation's from now on.
    services = [s for s in granted_for(user) if s in granted_for(admin)]
    perms = clean_permissions({f"{m['key']}.{a}" for m in MODULES for a in m["actions"]
                               if m["key"] not in ("settings", "billing")}, services)
    base = f"{(user.full_name or email)[:80]} - earlier access"
    role = db.query(OrgRole).filter_by(owner_user_id=admin.id, name=base).first()
    if role is None:
        role = OrgRole(owner_user_id=admin.id, name=base, permissions=json.dumps(perms),
                       description="Same modules as before joining the organisation. Change it as you like.")
        db.add(role)
        db.flush()
    db.add(OrgUserRole(user_id=user.id, role_id=role.id))
    if shared_kols:
        db.add(OrgDataAccess(user_id=user.id, module="find_kols", scope="selected", people="[]",
                             records=json.dumps(shared_kols)))
    user.org_owner_id = admin.id
    user.organization = admin.organization
    db.flush()
    return f"moved {moved or 'no records'}" + (f", left {left} (the organisation already has the same ones)" if left else "")
