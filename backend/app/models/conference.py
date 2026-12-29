"""Medical conferences the organisation shares with its doctors (KOL → Conference
Calendar). Every doctor with a login sees them; notifications are ordinary KOL
Database emails carrying `conference_id` (DrCommunication)."""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base
from app.models.org import MemberOwned


class Conference(MemberOwned, Base):
    __tablename__ = "conferences"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    start_date = Column(Date, nullable=False, index=True)
    end_date = Column(Date, nullable=False)
    venue = Column(String(255), nullable=True)
    region = Column(String(255), nullable=True)            # city / country
    speciality = Column(String(255), nullable=True)
    website = Column(String(1000), nullable=True)
    description = Column(Text, nullable=True)
    abstract_deadline = Column(Date, nullable=True)
    registration_deadline = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
