"""The doctors an advisory board can pick: the KOL Database. Boards have no KOL list
of their own; a doctor is added in the KOL Database and selected here."""
import json
from typing import Dict, Set

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.core.workspace import all_members
from app.models.advisory_board import AdvisoryBoard
from app.models.board_kol import BoardKol
from app.models.dr_communication import DrContact
from app.models.hcp import HCPProfile
from app.models.user import User

router = APIRouter(tags=["MABM - Board KOLs"])


def _doctor(c: DrContact) -> dict:
    return {"id": f"dr:{c.id}", "name": c.name, "specialty": c.speciality, "affiliation": c.institution,
            "country": c.region, "email": c.email, "source": "dr"}


@router.get("/board-kols")
def list_board_kols(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Every doctor this person may see in the KOL Database, plus whoever is already
    on a board they can open (older boards may hold an HCP profile)."""
    rows = [_doctor(c) for c in db.query(DrContact).filter(DrContact.owner_user_id == current_user.id)]
    have = {r["id"] for r in rows}
    want: Dict[str, Set[int]] = {"dr": set(), "hcp": set(), "own": set()}
    for (raw,) in db.query(AdvisoryBoard.kol_ids).filter(AdvisoryBoard.created_by == current_user.id,
                                                         AdvisoryBoard.kol_ids.isnot(None)):
        try:
            ids = json.loads(raw) or []
        except (ValueError, TypeError):
            continue
        for v in ids:
            src, _, num = str(v).rpartition(":")
            src = src or "hcp"                       # a bare id is an HCP profile
            if src in want and num.isdigit() and f"{src}:{num}" not in have:
                want[src].add(int(num))
    with all_members(db):
        if want["dr"]:
            rows += [_doctor(c) for c in db.query(DrContact).filter(
                DrContact.owner_user_id == current_user.id, DrContact.id.in_(want["dr"]))]
        if want["hcp"]:
            rows += [{"id": f"hcp:{h.id}", "name": h.full_name, "specialty": h.specialty,
                      "affiliation": h.institution, "country": h.country, "email": h.email, "source": "hcp"}
                     for h in db.query(HCPProfile).filter(HCPProfile.user_id == current_user.id,
                                                          HCPProfile.id.in_(want["hcp"]))]
        if want["own"]:
            rows += [{"id": f"own:{k.id}", "name": k.name, "specialty": k.specialty, "affiliation": k.affiliation,
                      "country": k.country, "email": k.email, "source": "own"}
                     for k in db.query(BoardKol).filter(BoardKol.owner_user_id == current_user.id,
                                                        BoardKol.id.in_(want["own"]))]
    return sorted(rows, key=lambda r: (r["name"] or "").lower())
