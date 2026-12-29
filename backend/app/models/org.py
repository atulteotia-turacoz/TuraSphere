"""Team members of an organisation account: roles and data access.

An organisation admin is an ordinary top-level account (users.org_owner_id is
NULL). The people they add are users whose org_owner_id points at them, and who
work inside the admin's workspace.
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.core.database import Base


class MemberOwned:
    """Mixin for records a team member can create.

    member_id is the team member who made the record; NULL means the
    organisation admin. It is filled in by app.core.workspace, not by endpoints.
    No foreign key: it would make every existing `relationship("User")` on these
    models ambiguous. org_team.remove_member() clears it instead.
    """
    member_id = Column(Integer, nullable=True, index=True)


class OrgRole(Base):
    __tablename__ = "org_roles"
    __table_args__ = (UniqueConstraint("owner_user_id", "name", name="uq_org_role_owner_name"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(String(500), nullable=True)
    permissions = Column(Text, nullable=False, default="[]")   # JSON: ["surveys.view", ...]
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OrgUserRole(Base):
    __tablename__ = "org_user_roles"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id = Column(Integer, ForeignKey("org_roles.id", ondelete="CASCADE"), primary_key=True, index=True)


class OrgDataAccess(Base):
    """Whose records a member sees in one module. No row means "own"."""
    __tablename__ = "org_data_access"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    module = Column(String(50), primary_key=True)
    scope = Column(String(10), nullable=False)                 # own | selected | all
    people = Column(Text, nullable=False, default="[]")        # JSON user ids whose records are shared
    records = Column(Text, nullable=False, default="[]")       # JSON record ids shared one by one


class DataMigration(Base):
    """One-time data changes this database has already had."""
    __tablename__ = "data_migrations"

    name = Column(String(255), primary_key=True)
    applied_at = Column(DateTime, default=datetime.utcnow, nullable=False)
