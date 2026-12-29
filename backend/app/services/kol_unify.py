"""One list of doctors: everything that brings a KOL into the KOL Database.

* move_directory_kols: Find New KOLs -> KOL Database, when someone asks for it.
* move_board_kols: the advisory boards' old separate KOL list, once per database at
  startup, so deploying the code is all a server needs.
"""
import json
import logging
from typing import Dict, List, Optional, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.workspace import all_members
from app.models.advisory_board import AdvisoryBoard
from app.models.board_kol import BoardKol
from app.models.dr_communication import DrCommunication, DrContact, join_name, split_name
from app.models.kol_directory import KOLDirectoryEntry
from app.models.meeting_participant import MeetingParticipant
from app.models.org import DataMigration
from app.services.kol_match import ContactIndex, clean

logger = logging.getLogger(__name__)
BOARD_KOLS_DONE = "board-kols-to-kol-database"


def _index(db: Session, owner_id: int) -> ContactIndex:
    with all_members(db):
        return ContactIndex(db.query(DrContact).filter(DrContact.owner_user_id == owner_id).all())


def _find_or_add(db: Session, index: ContactIndex, owner_id: int, name: str, fields: dict, *,
                 source: str, note: Optional[str], member_id: Optional[int]) -> Tuple[DrContact, bool]:
    """The doctor's KOL Database record. One already there keeps its details; only
    its blanks are filled."""
    fields = {k: (clean(v) or "")[:DrContact.__table__.c[k].type.length] or None for k, v in fields.items()}
    c = index.find(name, fields.get("email"), fields.get("phone"))
    is_new = c is None
    if is_new:
        t, f, m, l = split_name(name)
        f, m, l = ((x or "")[:100] or None for x in (f, m, l))
        c = DrContact(owner_user_id=owner_id, title=t, first_name=f, middle_name=m, last_name=l,
                      name=join_name(t, f, m, l)[:255], status="new", source=source, member_id=member_id, **fields)
        db.add(c)
    else:
        for k, v in fields.items():
            if v and not getattr(c, k):
                setattr(c, k, v)
    db.flush()
    index.add(c)
    db.add(DrCommunication(contact_id=c.id, owner_user_id=owner_id, channel="note", direction="out",
                           body=note, success=True, created_by=member_id))
    return c, is_new


def move_directory_kols(db: Session, owner_id: int, entries: List[KOLDirectoryEntry]) -> Dict[str, int]:
    index, created, merged, unnamed = _index(db, owner_id), 0, 0, 0
    for k in entries:
        name = join_name((k.title or "").rstrip("."), k.first_name, None, k.last_name)
        if not (k.first_name or k.last_name):
            unnamed += 1
            continue
        note = "Moved here from Find New KOLs"
        extra = [clean(k.designation), clean(k.therapeutic_area), (k.notes or "").strip() or None]
        if any(extra):
            note += "\n" + "\n".join(x for x in extra if x)
        c, is_new = _find_or_add(db, index, owner_id, name, {
            "speciality": k.specialty, "region": k.state_city or k.geographic_zone, "institution": k.institution,
            "email": k.email, "phone": k.contact_no}, source="Find New KOLs", note=note,
            member_id=k.member_id)
        k.moved_contact_id = c.id
        created, merged = created + is_new, merged + (not is_new)
    db.commit()
    return {"moved": created + merged, "created": created, "merged": merged, "unnamed": unnamed}


def move_board_kols(db: Session) -> None:
    try:
        # Written first: a second server process starting at the same moment waits
        # here, then finds the move already done.
        if db.get(DataMigration, BOARD_KOLS_DONE):
            return
        db.add(DataMigration(name=BOARD_KOLS_DONE))
        db.flush()
        n = _move_board_kols(db)
        db.commit()
        print(f"[board KOLs] {n} moved to the KOL Database")
    except IntegrityError as e:
        db.rollback()
        if db.get(DataMigration, BOARD_KOLS_DONE) is None:
            logger.exception("Moving the board KOLs failed; nothing was changed: %s", e)
    except Exception:
        db.rollback()          # tried again at the next start
        logger.exception("Moving the board KOLs failed; nothing was changed")


def _move_board_kols(db: Session) -> int:
    indexes: Dict[int, ContactIndex] = {}
    moved: Dict[int, int] = {}                       # board_kols.id -> dr_contacts.id
    for k in db.query(BoardKol).order_by(BoardKol.id).all():
        index = indexes.setdefault(k.owner_user_id, None) or _index(db, k.owner_user_id)
        indexes[k.owner_user_id] = index
        note = "Moved here from Advisory Boards → KOLs" + (f"\n{k.notes.strip()}" if (k.notes or "").strip() else "")
        c, _ = _find_or_add(db, index, k.owner_user_id, k.name, {
            "speciality": k.specialty, "region": k.country, "institution": k.affiliation,
            "email": k.email, "phone": k.phone}, source="Advisory Boards", note=note, member_id=k.member_id)
        moved[k.id] = c.id

    # Meeting invitations keep their row, so links, codes and activity stay valid.
    taken = {(m, c) for m, c in db.query(MeetingParticipant.meeting_id, MeetingParticipant.dr_contact_id)
             .filter(MeetingParticipant.dr_contact_id.isnot(None))}
    for p in db.query(MeetingParticipant).filter(MeetingParticipant.board_kol_id.isnot(None)).all():
        key = (p.meeting_id, moved.get(p.board_kol_id))
        if key[1] and key not in taken:              # the same doctor twice on a meeting: leave the second
            taken.add(key)
            p.dr_contact_id, p.board_kol_id = key[1], None

    for b in db.query(AdvisoryBoard).filter(AdvisoryBoard.kol_ids.isnot(None)).all():
        try:
            old = json.loads(b.kol_ids) or []
        except (ValueError, TypeError):
            continue
        new = []
        for v in old:
            text = str(v)
            if text.startswith("own:") and text[4:].isdigit() and int(text[4:]) in moved:
                v = f"dr:{moved[int(text[4:])]}"
            if v not in new:
                new.append(v)
        if new != old:
            db.query(AdvisoryBoard).filter(AdvisoryBoard.id == b.id).update(
                {AdvisoryBoard.kol_ids: json.dumps(new), AdvisoryBoard.updated_at: AdvisoryBoard.updated_at},
                synchronize_session=False)
    return len(moved)
