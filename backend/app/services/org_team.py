"""Removing people from an organisation's team."""
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models.org import MemberOwned
from app.models.user import User


def has_members(db: Session, owner_id: int) -> bool:
    return db.query(User.id).filter(User.org_owner_id == owner_id).first() is not None


def remove_member(db: Session, member: User) -> None:
    """Delete the login. Everything they made stays, and becomes the admin's."""
    for mapper in Base.registry.mappers:
        model = mapper.class_
        if issubclass(model, MemberOwned):
            db.query(model).filter(model.member_id == member.id).update(
                {model.member_id: None}, synchronize_session=False)
    db.delete(member)
    db.commit()
