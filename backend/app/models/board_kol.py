"""
The advisory-board module's OLD KOL list. Doctors are now added only in the KOL
Database (`dr_contacts`); services/kol_unify.py moved these rows there once. The
table is kept as a record of what was moved and nothing writes to it any more.
"""
from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.org import MemberOwned


class BoardKol(MemberOwned, Base):
    __tablename__ = "board_kols"
    __table_args__ = (
        Index("ix_board_kols_owner_active", "owner_user_id", "is_active"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    # Per account, like the participant contact book — one team's panel list is
    # not another's.
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    name = Column(String(255), nullable=False)
    specialty = Column(String(255), nullable=True)
    affiliation = Column(String(255), nullable=True)
    country = Column(String(120), nullable=True)
    email = Column(String(255), nullable=True, index=True)
    phone = Column(String(60), nullable=True)
    # tier_1 (Global) | tier_2 (Regional) | tier_3 (Local) — matches the labels
    # the KOLs tab has always shown.
    tier = Column(String(20), nullable=True, default="tier_2")
    notes = Column(Text, nullable=True)

    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    owner = relationship("User", foreign_keys=[owner_user_id])
