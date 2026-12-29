"""A doctor's own login, for a doctor in the KOL Database. Not a `users` row on
purpose: it can open the doctor portal and nothing else."""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class DrAccount(Base):
    __tablename__ = "dr_accounts"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    contact_id = Column(Integer, ForeignKey("dr_contacts.id", ondelete="CASCADE"), nullable=False, unique=True)
    # Sign-in name, lower case. One per organisation: two organisations may each
    # know the same doctor.
    email = Column(String(320), nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    must_change_password = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)
    # Written into the sign-in token; raising it signs the doctor out everywhere.
    session_version = Column(Integer, nullable=False, default=1)
    reset_token_hash = Column(String(64), nullable=True, index=True)
    reset_sent_at = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    contact = relationship("DrContact")
