import json
import re
import secrets
import uuid
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Query, Header
from fastapi.responses import Response
from sqlalchemy.orm import Session
from typing import Optional, List, Any
from pydantic import BaseModel

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user, get_super_admin, workspace_of, verify_password, create_access_token, decode_token
from app.core.workspace import actor, can
from app.models.user import User
from app.models.poll import Poll, PollVote, PollStatus

router = APIRouter(tags=["Polls"])


# ── Schemas ──────────────────────────────────────────────

class PollQuestionSchema(BaseModel):
    title: str
    options: List[Any]  # [{text, image}] or ["text"]
    allow_multiple: bool = False


class PollCreate(BaseModel):
    title: str
    description: Optional[str] = None
    cover_image: Optional[str] = None
    questions: List[PollQuestionSchema] = []
    show_results: bool = True
    require_name: bool = False
    is_live: bool = False  # created from Live Polls → listed there


class PollUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    cover_image: Optional[str] = None
    questions: Optional[List[Any]] = None
    show_results: Optional[bool] = None
    require_name: Optional[bool] = None
    status: Optional[str] = None
    is_live: Optional[bool] = None  # add to / remove from Live Polls


class PublicVoteSchema(BaseModel):
    # {question_index: [selected_option_indices]}
    answers: dict
    voter_name: Optional[str] = None
    voter_email: Optional[str] = None


class PresentControl(BaseModel):
    # Send `question` (an index, or null to end the live session) and/or `status`
    # ("active" / "closed" to open or lock voting). Omitted fields are left alone.
    question: Optional[int] = None
    status: Optional[str] = None


# ── Helpers ──────────────────────────────────────────────

def _parse_json(val):
    if not val:
        return None
    if isinstance(val, (list, dict)):
        return val
    try:
        return json.loads(val)
    except (json.JSONDecodeError, TypeError):
        return None


def _get_questions(poll: Poll):
    """Get questions list — supports both new multi-question and old single-question format."""
    qs = _parse_json(poll.questions)
    if qs:
        return qs
    # Fallback: old format (single question from title + options)
    opts = _parse_json(poll.options)
    if opts:
        return [{"title": poll.title, "options": opts, "allow_multiple": poll.allow_multiple}]
    return []


def _poll_to_dict(poll: Poll, include_votes: bool = False):
    questions = _get_questions(poll)
    result = {
        "id": poll.id,
        "user_id": poll.user_id,
        "title": poll.title,
        "description": poll.description,
        "cover_image": poll.cover_image,
        "questions": questions,
        "show_results": poll.show_results,
        "require_name": poll.require_name,
        "token": poll.token,
        "status": poll.status.value if hasattr(poll.status, 'value') else poll.status,
        "join_code": poll.join_code,
        # Whoever holds this key controls the live poll.
        "present_token": poll.present_token if can(poll, "polling.edit") else None,
        "live_question": poll.live_question,
        "is_live": bool(poll.is_live),
        "vote_count": len(poll.votes),
        "created_at": poll.created_at.isoformat(),
        "updated_at": poll.updated_at.isoformat(),
    }

    if include_votes:
        tallies = _compute_tallies(poll.votes, len(questions))
        result["tallies"] = tallies
        result["respondents"] = _respondent_counts(poll.votes)
        result["total_votes"] = len(poll.votes)
        result["votes"] = [{
            "id": v.id,
            "answers": _parse_json(v.selected_options) or {},
            "voter_name": v.voter_name,
            "voter_email": v.voter_email,
            "created_at": v.created_at.isoformat(),
        } for v in poll.votes]

    return result


def _compute_tallies(votes, num_questions):
    """Compute per-question tallies: {question_idx: {option_idx: count}}"""
    tallies = {}
    for v in votes:
        answers = _parse_json(v.selected_options) or {}
        for q_idx_str, selected in answers.items():
            q_idx = str(q_idx_str)
            if isinstance(selected, str):
                continue  # text answer, no tally
            if q_idx not in tallies:
                tallies[q_idx] = {}
            for opt_idx in (selected if isinstance(selected, list) else [selected]):
                if isinstance(opt_idx, str):
                    continue  # skip text values
                opt_key = str(opt_idx)
                tallies[q_idx][opt_key] = tallies[q_idx].get(opt_key, 0) + 1
    return tallies


def _answered(selected) -> bool:
    if isinstance(selected, str):
        return bool(selected.strip())
    if isinstance(selected, list):
        return len(selected) > 0
    return selected is not None


def _respondent_counts(votes):
    """{question_idx: how many votes answered it}. In a live session each vote
    answers one question, so percentages must use this, not the vote total."""
    counts = {}
    for v in votes:
        for q_idx, selected in (_parse_json(v.selected_options) or {}).items():
            if _answered(selected):
                counts[str(q_idx)] = counts.get(str(q_idx), 0) + 1
    return counts


def _text_answers(votes, limit=60):
    """{question_idx: [latest text answers]} for open (text) questions."""
    out = {}
    for v in sorted(votes, key=lambda x: x.created_at, reverse=True):
        for q_idx, selected in (_parse_json(v.selected_options) or {}).items():
            if isinstance(selected, str) and selected.strip():
                lst = out.setdefault(str(q_idx), [])
                if len(lst) < limit:
                    lst.append({"text": selected.strip()[:500], "voter_name": v.voter_name})
    return out


def _ensure_live_keys(poll: Poll, db: Session) -> bool:
    """Give a poll its join code and presenter key if it has none (polls made before
    live presenting existed). Returns True when something changed (caller commits)."""
    changed = False
    if not poll.join_code:
        for _ in range(30):
            code = f"{secrets.randbelow(900000) + 100000}"
            if not db.query(Poll.id).filter(Poll.join_code == code).first():
                poll.join_code = code
                changed = True
                break
    if not poll.present_token:
        poll.present_token = secrets.token_urlsafe(24)
        changed = True
    return changed


_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")


def _public_base(origin: Optional[str]) -> str:
    """Base URL that links / QR codes point at. The browser's own origin when given
    (so it works on localhost, a LAN IP and the live domain alike), else the configured
    APP_PUBLIC_URL."""
    if origin and _ORIGIN_RE.match(origin.strip().rstrip("/")):
        return origin.strip().rstrip("/")
    return (settings.APP_PUBLIC_URL or "http://localhost:3000").rstrip("/")


def _live_question_valid(poll: Poll, questions) -> Optional[int]:
    lq = poll.live_question
    if lq is None or lq < 0 or lq >= len(questions):
        return None
    return lq


def _present_state(poll: Poll):
    questions = _get_questions(poll)
    return {
        "title": poll.title,
        "questions": questions,
        "status": poll.status.value if hasattr(poll.status, "value") else poll.status,
        "live_question": _live_question_valid(poll, questions),
        "join_code": poll.join_code,
        "token": poll.token,
        "tallies": _compute_tallies(poll.votes, len(questions)),
        "respondents": _respondent_counts(poll.votes),
        "text_answers": _text_answers(poll.votes),
        "total_votes": len(poll.votes),
    }


def _get_by_present_key(key: str, db: Session) -> Poll:
    poll = db.query(Poll).filter(Poll.present_token == key).first() if key else None
    if not poll:
        raise HTTPException(status_code=404, detail="Presentation not found")
    return poll


# ── User Endpoints ───────────────────────────────────────

@router.post("/polls", status_code=201)
def create_poll(data: PollCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    if not data.questions:
        raise HTTPException(status_code=400, detail="At least one question is required")

    poll = Poll(
        user_id=current_user.id,
        title=data.title,
        description=data.description,
        cover_image=data.cover_image,
        questions=json.dumps([q.dict() for q in data.questions]),
        show_results=data.show_results,
        require_name=data.require_name,
        token=uuid.uuid4().hex,
        status=PollStatus.draft,
        is_live=bool(data.is_live),
    )
    _ensure_live_keys(poll, db)
    db.add(poll)
    db.commit()
    db.refresh(poll)
    return _poll_to_dict(poll)


@router.get("/polls")
def list_polls(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    polls = db.query(Poll).filter(Poll.user_id == current_user.id).order_by(Poll.created_at.desc()).all()
    if any([_ensure_live_keys(p, db) for p in polls]):
        db.commit()
    return [_poll_to_dict(p) for p in polls]


@router.get("/polls/{poll_id}")
def get_poll(poll_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")
    if _ensure_live_keys(poll, db):
        db.commit()
    return _poll_to_dict(poll, include_votes=True)


@router.put("/polls/{poll_id}")
def update_poll(poll_id: int, data: PollUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")

    if data.title is not None:
        poll.title = data.title
    if data.description is not None:
        poll.description = data.description
    if data.cover_image is not None:
        poll.cover_image = data.cover_image or None
    if data.questions is not None:
        poll.questions = json.dumps(data.questions)
    if data.show_results is not None:
        poll.show_results = data.show_results
    if data.is_live is not None:
        poll.is_live = data.is_live
    if data.require_name is not None:
        poll.require_name = data.require_name
    if data.status is not None:
        poll.status = data.status

    db.commit()
    db.refresh(poll)
    return _poll_to_dict(poll)


@router.delete("/polls/{poll_id}")
def delete_poll(poll_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")
    db.delete(poll)
    db.commit()
    return {"detail": "Poll deleted"}


@router.get("/polls/{poll_id}/results")
def get_poll_results(poll_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")
    return _poll_to_dict(poll, include_votes=True)


@router.delete("/polls/{poll_id}/votes/{vote_id}")
def delete_vote(poll_id: int, vote_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")
    vote = db.query(PollVote).filter(PollVote.id == vote_id, PollVote.poll_id == poll_id).first()
    if not vote:
        raise HTTPException(status_code=404, detail="Vote not found")
    db.delete(vote)
    db.commit()
    return {"detail": "Vote deleted"}


# ── Public Endpoints ─────────────────────────────────────

@router.get("/public/poll/{token}")
def get_public_poll(token: str, db: Session = Depends(get_db)):
    poll = db.query(Poll).filter(Poll.token == token).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.status != PollStatus.active:
        raise HTTPException(status_code=410, detail="This poll is not currently accepting votes")

    questions = _get_questions(poll)
    result = {
        "title": poll.title,
        "description": poll.description,
        "cover_image": poll.cover_image,
        "questions": questions,
        "show_results": poll.show_results,
        "require_name": poll.require_name,
        "live_question": _live_question_valid(poll, questions),
    }

    if poll.show_results:
        tallies = _compute_tallies(poll.votes, len(questions))
        result["tallies"] = tallies
        result["respondents"] = _respondent_counts(poll.votes)
        result["total_votes"] = len(poll.votes)

    return result


@router.post("/public/poll/{token}/vote")
def submit_vote(token: str, data: PublicVoteSchema, db: Session = Depends(get_db)):
    poll = db.query(Poll).filter(Poll.token == token).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.status != PollStatus.active:
        raise HTTPException(status_code=410, detail="This poll is not currently accepting votes")

    questions = _get_questions(poll)
    if not data.answers:
        raise HTTPException(status_code=400, detail="Please answer at least one question")

    # Validate answers
    for q_idx_str, selected in data.answers.items():
        q_idx = int(q_idx_str)
        if q_idx < 0 or q_idx >= len(questions):
            raise HTTPException(status_code=400, detail="Invalid question")
        q = questions[q_idx]
        q_type = q.get("type", "choice")
        if q_type == "text":
            # Text answers are strings — no validation needed
            continue
        opts = q.get("options", [])
        sel_list = selected if isinstance(selected, list) else [selected]
        if not q.get("allow_multiple", False) and len(sel_list) > 1:
            raise HTTPException(status_code=400, detail=f"Question '{q['title']}' allows only one selection")
        for idx in sel_list:
            if isinstance(idx, str):
                continue  # text value in wrong field, skip
            if idx < 0 or idx >= len(opts):
                raise HTTPException(status_code=400, detail="Invalid option selected")

    if poll.require_name and not (data.voter_name or "").strip():
        raise HTTPException(status_code=400, detail="Name is required")

    vote = PollVote(
        poll_id=poll.id,
        selected_options=json.dumps(data.answers),
        voter_name=data.voter_name,
        voter_email=data.voter_email,
    )
    db.add(vote)
    db.commit()
    db.refresh(poll)

    return {
        "detail": "Vote submitted successfully",
        "tallies": _compute_tallies(poll.votes, len(questions)),
        "respondents": _respondent_counts(poll.votes),
        "total_votes": len(poll.votes),
    }


# ── Live presentation (Slido-style) ──────────────────────

@router.get("/polls/{poll_id}/pptx")
def download_poll_pptx(poll_id: int, origin: Optional[str] = Query(None),
                       db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """PowerPoint deck: a join slide, then one slide per question with a
    "Show live results" button that opens (and activates) the live screen."""
    from app.services.poll_pptx import build_poll_pptx

    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if poll.user_id != current_user.id and current_user.role not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Access denied")
    _ensure_live_keys(poll, db)
    poll.is_live = True  # presented → listed in Live Polls
    db.commit()

    data = build_poll_pptx(poll.title, _get_questions(poll), poll.join_code,
                           _public_base(origin), poll.present_token)
    safe = re.sub(r"[^A-Za-z0-9 _-]+", "", poll.title or "poll").strip().replace(" ", "_")[:60] or "poll"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{safe}_live_poll.pptx"'},
    )


@router.get("/public/join/{code}")
def resolve_join_code(code: str, db: Session = Depends(get_db)):
    """The audience types the 6-digit code at /join; this turns it into the poll link."""
    code = re.sub(r"\D", "", code or "")
    poll = db.query(Poll).filter(Poll.join_code == code).first() if code else None
    if not poll:
        raise HTTPException(status_code=404, detail="No poll with this code")
    return {"token": poll.token, "title": poll.title}


@router.get("/public/poll/{token}/qr.png")
def poll_qr(token: str, origin: Optional[str] = Query(None), db: Session = Depends(get_db)):
    from app.services.poll_pptx import qr_png

    poll = db.query(Poll).filter(Poll.token == token).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    if _ensure_live_keys(poll, db):
        db.commit()
    png = qr_png(f"{_public_base(origin)}/join/{poll.join_code}", scale=10)
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=3600"})


@router.get("/public/poll/{token}/live")
def public_live_state(token: str, db: Session = Depends(get_db)):
    """Polled by the audience page every few seconds: which question is live, and
    (if the poll shows results) its running tally."""
    poll = db.query(Poll).filter(Poll.token == token).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found")
    questions = _get_questions(poll)
    out = {
        "status": poll.status.value if hasattr(poll.status, "value") else poll.status,
        "live_question": _live_question_valid(poll, questions),
        "question_count": len(questions),
    }
    if poll.show_results:
        out["tallies"] = _compute_tallies(poll.votes, len(questions))
        out["respondents"] = _respondent_counts(poll.votes)
        out["total_votes"] = len(poll.votes)
    return out


@router.get("/public/present/{key}")
def present_state(key: str, db: Session = Depends(get_db)):
    """Presenter screen / PowerPoint slide. `key` is the poll's present_token, a secret
    kept apart from the voting token, so voters cannot drive the presentation."""
    return _present_state(_get_by_present_key(key, db))


@router.post("/public/present/{key}/control")
def present_control(key: str, data: PresentControl, db: Session = Depends(get_db)):
    poll = _get_by_present_key(key, db)
    questions = _get_questions(poll)
    sent = data.model_fields_set
    poll.is_live = True  # presented → listed in Live Polls

    if "question" in sent:
        q = data.question
        if q is not None and (q < 0 or q >= len(questions)):
            raise HTTPException(status_code=400, detail="Invalid question")
        poll.live_question = q
        # Activating a question opens voting, as on Slido.
        if q is not None and poll.status != PollStatus.active:
            poll.status = PollStatus.active
    if "status" in sent and data.status is not None:
        if data.status not in ("active", "closed"):
            raise HTTPException(status_code=400, detail="Invalid status")
        poll.status = PollStatus(data.status)

    db.commit()
    db.refresh(poll)
    return _present_state(poll)


# Fixed id: Office matches add-in instances already placed in decks by this id.
OFFICE_ADDIN_ID = "6b1d3f0e-7c2a-4e8b-9a51-2f4c8d7e3b10"


def office_addin_manifest_xml(base: str) -> str:
    """PowerPoint content add-in manifest for a given public base URL (must be HTTPS
    for Office to load it). Also embedded in the Mac installer package."""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
           xsi:type="ContentApp">
  <Id>{OFFICE_ADDIN_ID}</Id>
  <Version>1.0.0.0</Version>
  <ProviderName>TuraQuant</ProviderName>
  <DefaultLocale>en-US</DefaultLocale>
  <DisplayName DefaultValue="TuraQuant Slide Results"/>
  <Description DefaultValue="Live poll results on a slide. Added for you by TuraQuant Poll → Insert; no need to open it yourself."/>
  <IconUrl DefaultValue="{base}/logo192.png"/>
  <HighResolutionIconUrl DefaultValue="{base}/logo512.png"/>
  <SupportUrl DefaultValue="{base}/live-polls"/>
  <AppDomains>
    <AppDomain>{base}</AppDomain>
  </AppDomains>
  <Hosts>
    <Host Name="Presentation"/>
  </Hosts>
  <DefaultSettings>
    <SourceLocation DefaultValue="{base}/office/poll"/>
    <RequestedWidth>960</RequestedWidth>
    <RequestedHeight>540</RequestedHeight>
  </DefaultSettings>
  <Permissions>ReadWriteDocument</Permissions>
  <AllowSnapshot>true</AllowSnapshot>
</OfficeApp>
"""


# The Slido-style side panel: a ribbon button (Home → TuraQuant Poll) opens a task pane
# where you sign in, create a poll, pick an existing one and insert it as a slide.
OFFICE_TASKPANE_ID = "3f9c2a71-58d4-4c0e-b6a2-91e7d4c50a2f"


def office_taskpane_manifest_xml(base: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<OfficeApp xmlns="http://schemas.microsoft.com/office/appforoffice/1.1"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
           xmlns:bt="http://schemas.microsoft.com/office/officeappbasictypes/1.0"
           xmlns:ov="http://schemas.microsoft.com/office/taskpaneappversionoverrides"
           xsi:type="TaskPaneApp">
  <Id>{OFFICE_TASKPANE_ID}</Id>
  <Version>1.0.0.0</Version>
  <ProviderName>TuraQuant</ProviderName>
  <DefaultLocale>en-US</DefaultLocale>
  <DisplayName DefaultValue="TuraQuant Poll"/>
  <Description DefaultValue="Create TuraQuant polls and insert them as live slides, right inside PowerPoint."/>
  <IconUrl DefaultValue="{base}/logo192.png"/>
  <HighResolutionIconUrl DefaultValue="{base}/logo512.png"/>
  <SupportUrl DefaultValue="{base}/live-polls"/>
  <AppDomains>
    <AppDomain>{base}</AppDomain>
  </AppDomains>
  <Hosts>
    <Host Name="Presentation"/>
  </Hosts>
  <DefaultSettings>
    <SourceLocation DefaultValue="{base}/office/taskpane"/>
  </DefaultSettings>
  <Permissions>ReadWriteDocument</Permissions>
  <VersionOverrides xmlns="http://schemas.microsoft.com/office/taskpaneappversionoverrides" xsi:type="VersionOverridesV1_0">
    <Hosts>
      <Host xsi:type="Presentation">
        <DesktopFormFactor>
          <ExtensionPoint xsi:type="PrimaryCommandSurface">
            <OfficeTab id="TabHome">
              <Group id="TQ.Group">
                <Label resid="TQ.GroupLabel"/>
                <Icon>
                  <bt:Image size="16" resid="TQ.Icon"/>
                  <bt:Image size="32" resid="TQ.Icon"/>
                  <bt:Image size="80" resid="TQ.Icon"/>
                </Icon>
                <Control xsi:type="Button" id="TQ.OpenPane">
                  <Label resid="TQ.ButtonLabel"/>
                  <Supertip>
                    <Title resid="TQ.ButtonLabel"/>
                    <Description resid="TQ.ButtonTip"/>
                  </Supertip>
                  <Icon>
                    <bt:Image size="16" resid="TQ.Icon"/>
                    <bt:Image size="32" resid="TQ.Icon"/>
                    <bt:Image size="80" resid="TQ.Icon"/>
                  </Icon>
                  <Action xsi:type="ShowTaskpane">
                    <TaskpaneId>TQPollPane</TaskpaneId>
                    <SourceLocation resid="TQ.PaneUrl"/>
                  </Action>
                </Control>
              </Group>
            </OfficeTab>
          </ExtensionPoint>
        </DesktopFormFactor>
      </Host>
    </Hosts>
    <Resources>
      <bt:Images>
        <bt:Image id="TQ.Icon" DefaultValue="{base}/logo192.png"/>
      </bt:Images>
      <bt:Urls>
        <bt:Url id="TQ.PaneUrl" DefaultValue="{base}/office/taskpane"/>
      </bt:Urls>
      <bt:ShortStrings>
        <bt:String id="TQ.GroupLabel" DefaultValue="TuraQuant"/>
        <bt:String id="TQ.ButtonLabel" DefaultValue="TuraQuant Poll"/>
      </bt:ShortStrings>
      <bt:LongStrings>
        <bt:String id="TQ.ButtonTip" DefaultValue="Sign in, create a poll or pick one of yours, and insert it as a live slide."/>
      </bt:LongStrings>
    </Resources>
  </VersionOverrides>
</OfficeApp>
"""


@router.get("/public/office-addin/taskpane-manifest.xml")
def office_taskpane_manifest(origin: Optional[str] = Query(None)):
    return Response(content=office_taskpane_manifest_xml(_public_base(origin)), media_type="application/xml",
                    headers={"Content-Disposition": 'attachment; filename="turaquant-poll-taskpane-manifest.xml"'})


@router.get("/public/office-addin/install-mac.sh")
def office_addin_mac_installer(origin: Optional[str] = Query(None)):
    """Mac installer as a shell script, run from Terminal with
    `curl -fsSL <url> | bash`. Unlike a downloaded .pkg (unsigned, so Gatekeeper
    blocks it), nothing is quarantined. Writes both manifests into PowerPoint's
    sideload folder and clears PowerPoint's add-in cache."""
    base = _public_base(origin)
    script = f"""#!/bin/bash
set -e
echo "Installing TuraQuant Poll for PowerPoint..."
C="$HOME/Library/Containers/com.microsoft.Powerpoint/Data"
D="$C/Documents/wef"
mkdir -p "$D"
rm -f "$D"/turaquant-live-poll-manifest*.xml
curl -fsSL "{base}/api/v1/public/office-addin/manifest.xml?origin={base}" -o "$D/turaquant-live-poll.xml"
curl -fsSL "{base}/api/v1/public/office-addin/taskpane-manifest.xml?origin={base}" -o "$D/turaquant-poll-taskpane.xml"
# PowerPoint keeps a cache of add-in manifests; clear it so the new ones are read.
rm -rf "$C/Library/Application Support/Microsoft/Office/16.0/Wef" 2>/dev/null || true
rm -rf "$C/Library/Caches/com.microsoft.Powerpoint/Wef" 2>/dev/null || true
if pgrep -xq "Microsoft PowerPoint"; then
  echo "Closing PowerPoint so it picks up the add-in..."
  osascript -e 'tell application "Microsoft PowerPoint" to quit' >/dev/null 2>&1 || true
fi
echo ""
echo "Done. Open PowerPoint: the TuraQuant Poll button is on the Home tab"
echo "(or Insert > Add-ins > My Add-ins > Developer Add-ins)."
"""
    return Response(content=script, media_type="text/plain; charset=utf-8",
                    headers={"Cache-Control": "no-store"})


@router.get("/public/office-addin/manifest.xml")
def office_addin_manifest(origin: Optional[str] = Query(None)):
    """PowerPoint content add-in: puts the live results inside a slide (like Slido for
    PowerPoint). Office only loads add-ins over HTTPS, so use the live domain."""
    return Response(content=office_addin_manifest_xml(_public_base(origin)), media_type="application/xml",
                    headers={"Content-Disposition": 'attachment; filename="turaquant-live-poll-manifest.xml"'})


@router.get("/public/office-addin/install-windows.cmd")
def office_addin_windows_installer(origin: Optional[str] = Query(None)):
    """One-click Windows installer: saves the manifest under %LOCALAPPDATA% and registers
    it for Office (the same per-user key Microsoft's own sideload tooling uses), so the
    add-in shows in PowerPoint → Insert → My Add-ins. No admin rights needed."""
    base = _public_base(origin)
    url = f"{base}/api/v1/public/office-addin/manifest.xml?origin={base}"
    pane_url = f"{base}/api/v1/public/office-addin/taskpane-manifest.xml?origin={base}"
    script = "\r\n".join([
        "@echo off",
        "title TuraQuant Live Poll - PowerPoint add-in installer",
        "echo Installing the TuraQuant Live Poll add-in for PowerPoint...",
        'set "TQDIR=%LOCALAPPDATA%\\TuraQuant"',
        'set "TQFILE=%TQDIR%\\turaquant-live-poll.xml"',
        'set "TQPANE=%TQDIR%\\turaquant-poll-taskpane.xml"',
        'if not exist "%TQDIR%" mkdir "%TQDIR%"',
        f'powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri \'{url}\' -OutFile $env:TQFILE; Invoke-WebRequest -UseBasicParsing -Uri \'{pane_url}\' -OutFile $env:TQPANE"',
        'if not exist "%TQFILE%" (',
        "  echo.",
        "  echo Could not download the add-in. Check your internet connection and try again.",
        "  pause",
        "  exit /b 1",
        ")",
        'reg add "HKCU\\Software\\Microsoft\\Office\\16.0\\WEF\\Developer" /v "%TQFILE%" /t REG_SZ /d "%TQFILE%" /f >nul',
        'if exist "%TQPANE%" reg add "HKCU\\Software\\Microsoft\\Office\\16.0\\WEF\\Developer" /v "%TQPANE%" /t REG_SZ /d "%TQPANE%" /f >nul',
        'if exist "%LOCALAPPDATA%\\Microsoft\\Office\\16.0\\Wef" rmdir /s /q "%LOCALAPPDATA%\\Microsoft\\Office\\16.0\\Wef" >nul 2>&1',
        "echo.",
        "echo Done! Close PowerPoint completely and open it again.",
        "echo Then click TuraQuant Poll on the Home tab: sign in, create or pick a poll, Insert.",
        "echo.",
        "pause",
        "",
    ])
    return Response(content=script, media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="TuraQuant-PowerPoint-AddIn-Setup.cmd"'})


# ── Add-in sign-in: once per device. A long-lived token that can ONLY list the
# user's polls for the add-in (get_current_user rejects any token with `typ`). It
# is bound to the password hash, so changing the password signs the add-in out.
ADDIN_TOKEN_DAYS = 365


class AddinLogin(BaseModel):
    email: str
    password: str


def _pw_tag(user: User) -> str:
    return (user.hashed_password or "")[-12:]


@router.post("/public/office-addin/login")
def office_addin_login(data: AddinLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email.strip()).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    _addin_workspace(user, db)
    token = create_access_token({"sub": str(user.id), "typ": "poll_addin", "pw": _pw_tag(user)},
                                expires_delta=timedelta(days=ADDIN_TOKEN_DAYS))
    return {"token": token, "name": user.full_name or user.email}


def _addin_workspace(user: User, db: Session) -> User:
    """A team member presents their organisation's polls, if a role lets them."""
    owner, perms = workspace_of(user, db)
    if perms is not None and "polling.edit" not in perms:
        raise HTTPException(status_code=403, detail="Presenting needs the Edit permission for Polling. "
                                                    "Ask your organisation admin.")
    return owner


def _addin_user(authorization: Optional[str], db: Session) -> User:
    raw = (authorization or "").removeprefix("Bearer ").strip()
    try:
        payload = decode_token(raw) if raw else {}
    except HTTPException:
        payload = {}
    if payload.get("typ") != "poll_addin":
        raise HTTPException(status_code=401, detail="Please sign in again")
    user = db.query(User).filter(User.id == int(payload.get("sub") or 0)).first()
    if not user or not user.is_active or payload.get("pw") != _pw_tag(user):
        raise HTTPException(status_code=401, detail="Please sign in again")
    return _addin_workspace(user, db)


def _addin_poll_dict(p: Poll) -> dict:
    qs = _get_questions(p) or []
    return {
        "id": p.id, "title": p.title, "join_code": p.join_code, "present_token": p.present_token,
        "status": p.status.value if hasattr(p.status, "value") else p.status,
        "live_question": p.live_question,
        "questions": [{"title": (q or {}).get("title"), "type": (q or {}).get("type"),
                       "options": [_opt_text(o) for o in ((q or {}).get("options") or [])],
                       "allow_multiple": bool((q or {}).get("allow_multiple"))} for q in qs],
    }


def _opt_text(o) -> str:
    return o if isinstance(o, str) else ((o or {}).get("text") or "")


@router.get("/public/office-addin/polls")
def office_addin_polls(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    user = _addin_user(authorization, db)
    # Only Live Polls: normal Polling polls (e.g. Advisory Board ones) never show in PowerPoint.
    polls = (db.query(Poll).filter(Poll.user_id == user.id, Poll.is_live.is_(True))
             .order_by(Poll.created_at.desc()).all())
    if any([_ensure_live_keys(p, db) for p in polls]):
        db.commit()
    out = [_addin_poll_dict(p) for p in polls if _get_questions(p)]
    person = actor(user)
    return {"name": person.full_name or person.email, "polls": out}


class AddinQuestion(BaseModel):
    title: str
    type: str = "choice"  # choice | text
    options: List[str] = []
    allow_multiple: bool = False


class AddinPollCreate(BaseModel):
    title: Optional[str] = None
    poll_id: Optional[int] = None  # add the question to this poll instead of a new one
    question: AddinQuestion


@router.post("/public/office-addin/polls")
def office_addin_create(data: AddinPollCreate, authorization: Optional[str] = Header(None),
                        db: Session = Depends(get_db)):
    """Create a poll (or add a question to one of yours) from the PowerPoint side panel.
    Returns the poll and the new question's index, ready to insert as a slide."""
    user = _addin_user(authorization, db)
    q = data.question
    title = (q.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Type the question")
    qtype = "text" if q.type == "text" else "choice"
    opts = [o.strip() for o in q.options if (o or "").strip()]
    if qtype == "choice" and len(opts) < 2:
        raise HTTPException(status_code=400, detail="Add at least two options")
    question = {"title": title, "type": qtype, "allow_multiple": bool(q.allow_multiple) and qtype == "choice",
                "options": [{"text": o} for o in opts] if qtype == "choice" else []}

    if data.poll_id:
        poll = db.query(Poll).filter(Poll.id == data.poll_id, Poll.user_id == user.id,
                                     Poll.is_live.is_(True)).first()
        if not poll:
            raise HTTPException(status_code=404, detail="Poll not found in Live Polls")
        qs = _get_questions(poll) or []
        qs.append(question)
        poll.questions = json.dumps(qs)
        # Made from PowerPoint to be presented, so it is open for voting (not a draft).
        if poll.status == PollStatus.draft:
            poll.status = PollStatus.active
        poll.is_live = True
        _ensure_live_keys(poll, db)
    else:
        if not can(db, "polling.create"):
            raise HTTPException(status_code=403, detail="Creating a poll needs the Create permission for Polling. "
                                                        "Ask your organisation admin.")
        poll = Poll(user_id=user.id, title=(data.title or "").strip() or title[:200],
                    questions=json.dumps([question]), show_results=True, require_name=False,
                    token=uuid.uuid4().hex, status=PollStatus.active, is_live=True)
        _ensure_live_keys(poll, db)
        db.add(poll)
    db.commit()
    db.refresh(poll)
    return {"poll": _addin_poll_dict(poll), "question": len(_get_questions(poll)) - 1}


@router.get("/public/office-addin/slide")
def office_addin_slide(poll_id: int, question: Optional[int] = Query(None), origin: Optional[str] = Query(None),
                       authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    """One-slide deck (base64) for PowerPoint.insertSlidesFromBase64: the question on the
    slide plus the TuraQuant Live Poll add-in already set to it. question omitted =
    the slide follows whichever question is live."""
    import base64
    from app.services.poll_pptx import build_addin_slide_pptx

    user = _addin_user(authorization, db)
    poll = db.query(Poll).filter(Poll.id == poll_id, Poll.user_id == user.id, Poll.is_live.is_(True)).first()
    if not poll:
        raise HTTPException(status_code=404, detail="Poll not found in Live Polls")
    qs = _get_questions(poll) or []
    if question is not None and (question < 0 or question >= len(qs)):
        raise HTTPException(status_code=400, detail="Invalid question")
    _ensure_live_keys(poll, db)
    poll.is_live = True  # inserted in a deck → listed in Live Polls
    db.commit()
    data = build_addin_slide_pptx(qs, question, poll.join_code, _public_base(origin),
                                  poll.present_token, OFFICE_ADDIN_ID)
    return {"base64": base64.b64encode(data).decode("ascii")}
