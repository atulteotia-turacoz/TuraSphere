"""Team members work inside their organisation admin's workspace.

Every record in the app hangs off one account (user_id / owner_user_id /
created_by). So on a member's request `current_user` IS the organisation admin's
account, and the member is attached as `current_user.acting_member`. Two things
keep that safe:

* security.get_current_user refuses the request unless one of the member's roles
  allows that endpoint (app.core.permissions).
* The listeners below narrow every ORM query on the request's session to the
  records this member may see, and stamp what they create. Doing it on the
  session means an endpoint cannot forget to.

Sessions without a member (the admin's own requests, public links, background
jobs) are not touched.
"""
import json
from contextlib import contextmanager
from functools import wraps
from typing import Dict, Set

from sqlalchemy import and_, event, inspect, or_, select
from sqlalchemy.orm import Session, object_session, with_loader_criteria

from app.core.permissions import DATA_MODULES, clean_permissions
from app.core.services import granted_for
from app.models.org import MemberOwned, OrgDataAccess, OrgRole, OrgUserRole

KEY = "team_member"


class Member:
    def __init__(self, user_id: int, owner_id: int, perms: Set[str], access: Dict[str, dict]):
        self.user_id, self.owner_id, self.perms, self.access = user_id, owner_id, perms, access
        self.criteria = None      # built on the first query
        self.paused = False


def _ids(raw) -> list:
    try:
        return [int(x) for x in json.loads(raw or "[]")]
    except (ValueError, TypeError):
        return []


def member_permissions(db: Session, user, owner) -> list:
    """Everything the member's roles add up to, within what the organisation has."""
    perms = set()
    for (raw,) in (db.query(OrgRole.permissions).join(OrgUserRole, OrgUserRole.role_id == OrgRole.id)
                   .filter(OrgUserRole.user_id == user.id, OrgRole.owner_user_id == owner.id)):
        try:
            perms.update(json.loads(raw))
        except (ValueError, TypeError):
            continue
    return clean_permissions(perms, granted_for(owner))


def member_access(db: Session, user_id: int) -> Dict[str, dict]:
    rows = {r.module: r for r in db.query(OrgDataAccess).filter(OrgDataAccess.user_id == user_id)}
    return {m: ({"scope": rows[m].scope, "people": _ids(rows[m].people), "records": _ids(rows[m].records)}
                if m in rows else {"scope": "own", "people": [], "records": []})
            for m in DATA_MODULES}


def enter(db: Session, user, owner, perms) -> None:
    """Restrict this session to what the member may see."""
    db.info[KEY] = Member(user.id, owner.id, set(perms), member_access(db, user.id))
    owner.acting_member = user


def actor(user):
    """The person doing this: the team member, or the account itself."""
    return getattr(user, "acting_member", None) or user


def can(source, perm: str) -> bool:
    """Whether the request may do `perm`. `source` is a session or a loaded record.
    True when no team member is involved."""
    db = source if isinstance(source, Session) else object_session(source)
    m = db.info.get(KEY) if db is not None else None
    return m is None or perm in m.perms


@contextmanager
def all_members(db: Session):
    """See the whole workspace, for checks such as "is this email already used?"."""
    m = db.info.get(KEY)
    if m is None or m.paused:
        yield
        return
    m.paused = True
    try:
        yield
    finally:
        m.paused = False


def across_members(fn):
    """Run a whole helper with all_members()."""
    @wraps(fn)
    def run(*args, **kwargs):
        db = next(a for a in (*args, *kwargs.values()) if isinstance(a, Session))
        with all_members(db):
            return fn(*args, **kwargs)
    return run


# ── What a member sees ───────────────────────────────────

def _root_models():
    """(model, module, whether `records` lists this model's ids)"""
    from app.models.advisory_board import AdvisoryBoard
    from app.models.board_kol import BoardKol
    from app.models.conference import Conference
    from app.models.ctri import CTRIHarvest
    from app.models.dr_communication import DrAttachment, DrContact, DrEmailTemplate
    from app.models.form_link import FormLink
    from app.models.hcp import HCPProfile
    from app.models.kol_directory import KOLDirectoryEntry
    from app.models.kol_pending import KOLPendingEntry
    from app.models.poll import Poll
    from app.models.survey import Survey
    return [
        (DrContact, "kol_database", True), (DrEmailTemplate, "kol_database", False),
        (DrAttachment, "kol_database", False),
        (Conference, "conferences", True),
        (HCPProfile, "assessments", True), (FormLink, "assessment_forms", True),
        (KOLDirectoryEntry, "find_kols", True), (KOLPendingEntry, "find_kols", False),
        (CTRIHarvest, "find_kols", False),
        (AdvisoryBoard, "advisory_boards", True), (BoardKol, "advisory_boards", False),
        (Survey, "surveys", True), (Poll, "polling", True),
    ]


def shareable_model(module: str):
    return next(m for m, key, primary in _root_models() if key == module and primary)


def _visible(cols, m: Member, module: str, primary: bool):
    """Condition on a root table's columns, or None for "everything"."""
    a = m.access[module]
    if a["scope"] == "all":
        return None
    conds = [cols.member_id == m.user_id]
    if a["scope"] == "selected":
        others = [p for p in a["people"] if p != m.owner_id]
        if others:
            conds.append(cols.member_id.in_(others))
        if m.owner_id in a["people"]:
            conds.append(cols.member_id.is_(None))
        if primary and a["records"]:
            conds.append(cols.id.in_(a["records"]))
    if primary and module == "advisory_boards":
        # Put on a board's team = sees that board.
        from app.models.board_workspace import BoardTeamMember
        team = BoardTeamMember.__table__
        conds.append(cols.id.in_(select(team.c.board_id).where(team.c.user_id == m.user_id)))
    return or_(*conds)


def _build_criteria(m: Member) -> list:
    from app.models.advisory_board import AdvisoryBoard
    from app.models.assessment import Assessment
    from app.models.assessment_score import AssessmentParameterScore
    from app.models.dr_communication import DrCommunication, DrContact
    from app.models.dr_project import DrProject
    from app.models.form_link import FormLink, FormSubmission
    from app.models.hcp import HCPProfile
    from app.models.manuscript import Manuscript
    from app.models.meeting import BoardMeeting
    from app.models.poll import Poll, PollVote
    from app.models.survey import Survey, SurveyResponse

    out, parents = [], {}

    def narrow(model, cond):
        # Relationship loads from a record the member can already see stay whole,
        # so a visible meeting still shows a participant whose HCP is not shared.
        out.append(with_loader_criteria(model, cond, include_aliases=True, propagate_to_loaders=False))

    for model, module, primary in _root_models():
        cond = _visible(model, m, module, primary)
        if cond is not None:
            # The workspace check is repeated here so a shared id can never reach
            # into another organisation's records.
            owner_col = getattr(model, "user_id", None) or getattr(model, "owner_user_id", None) \
                or getattr(model, "created_by")
            narrow(model, and_(owner_col == m.owner_id, cond))
            t = model.__table__
            parents[model] = select(t.c.id).where(_visible(t.c, m, module, primary))

    # Records reached by their own id: visible when their parent is.
    for child, fk, parent in [
        (DrProject, "contact_id", DrContact), (DrCommunication, "contact_id", DrContact), (Assessment, "hcp_id", HCPProfile),
        (FormSubmission, "form_link_id", FormLink), (BoardMeeting, "board_id", AdvisoryBoard),
        (SurveyResponse, "survey_id", Survey), (PollVote, "poll_id", Poll),
    ]:
        if parent in parents:
            narrow(child, getattr(child, fk).in_(parents[parent]))
    if HCPProfile in parents:
        t = Assessment.__table__
        narrow(AssessmentParameterScore, AssessmentParameterScore.assessment_id.in_(
            select(t.c.id).where(t.c.hcp_id.in_(parents[HCPProfile]))))
    if AdvisoryBoard in parents:
        t = BoardMeeting.__table__
        narrow(Manuscript, Manuscript.meeting_id.in_(
            select(t.c.id).where(t.c.board_id.in_(parents[AdvisoryBoard]))))
    return out


@event.listens_for(Session, "do_orm_execute")
def _narrow_queries(state):
    m = state.session.info.get(KEY)
    if m is None or m.paused or state.is_column_load or state.is_relationship_load:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if m.criteria is None:
        m.criteria = _build_criteria(m)
    if m.criteria:
        state.statement = state.statement.options(*m.criteria)


# ── What a member creates ────────────────────────────────

# "Who did this" columns. Endpoints write current_user.id there, which is the
# organisation admin's; the member's own id is the truth. Columns that decide who
# OWNS a record (created_by on a board, organizer_id) are deliberately absent.
_ACTOR_COLUMNS = {
    "AuditLog": ["performed_by"], "BoardActivity": ["performed_by"],
    "AssessmentParameterScore": ["verified_by"], "DrCommunication": ["created_by"],
    "KOLPendingEntry": ["reviewed_by_user_id"], "BoardTeamMember": ["assigned_by"],
    "MeetingMinutes": ["finalized_by"], "MeetingTranscript": ["edited_by", "finalized_by"],
    "ManuscriptStatusHistory": ["changed_by"], "MeetingDocumentComment": ["user_id"],
    "MeetingMinutesComment": ["user_id"], "ManuscriptComment": ["user_id"],
    "MeetingSessionComment": ["user_id"], "MeetingChatMessage": ["user_id"],
}


@event.listens_for(Session, "before_flush")
def _stamp_member(session, flush_context, instances):
    m = session.info.get(KEY)
    if m is None:
        return
    for obj in session.new:
        if isinstance(obj, MemberOwned) and obj.member_id is None:
            obj.member_id = m.user_id
    for obj in list(session.new) + list(session.dirty):
        for col in _ACTOR_COLUMNS.get(type(obj).__name__, ()):
            if getattr(obj, col) == m.owner_id and inspect(obj).attrs[col].history.added:
                setattr(obj, col, m.user_id)
