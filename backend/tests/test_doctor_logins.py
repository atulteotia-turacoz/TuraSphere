"""One list of doctors: boards, Find New KOLs, and doctors' own logins.

    ./venv/bin/python tests/test_doctor_logins.py
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
from test_team_access import Env, PW

from app.api.endpoints import doctor_portal
from app.models.advisory_board import AdvisoryBoard
from app.models.board_kol import BoardKol
from app.models.dr_account import DrAccount
from app.models.dr_communication import DrCommunication, DrContact
from app.models.email_log import EmailLog
from app.models.kol_directory import KOLDirectoryEntry
from app.models.meeting import BoardMeeting
from app.models.meeting_participant import MeetingParticipant
from app.models.poll import Poll, PollStatus
from app.services import dr_accounts as svc, email_service, kol_unify

A = "a1@x.com"
OUTBOX = []


class _Smtp:
    host, port, username, password, use_tls = "smtp.test", 25, None, None, False
    from_name, from_email = "T", "t@x.com"


class _Server:
    fail = False

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def send_message(self, m):
        if _Server.fail:
            raise OSError("mail server down")
        OUTBOX.append(m)


def mail_on():
    OUTBOX.clear()
    _Server.fail = False
    email_service._resolve_smtp = lambda *a: _Smtp()
    email_service.smtplib.SMTP = _Server


def text_of(m):
    return m.get_body(("plain",)).get_content()


def doctor(e, name="Dr Asha Rao", email="asha@d.com", who=A, **kw):
    return e.call(who, "POST", "/dr-comms/contacts", json={"name": name, "email": email, **kw})["id"]


def account(e, cid, who=A, expect=201, **kw):
    return e.call(who, "POST", f"/dr-comms/contacts/{cid}/account", expect, json=kw)


def sign_in(e, email, password, expect=200, **kw):
    r = e.http.post("/api/v1/auth/login", json={"email": email, "password": password, **kw})
    assert r.status_code == expect, r.text
    return r.json()


def portal(e, token, method, path, expect=200, **kw):
    r = e.http.request(method, "/api/v1" + path, headers={"Authorization": f"Bearer {token}"}, **kw)
    assert r.status_code == expect, (path, r.status_code, r.text[:200])
    return r.json()


def ready_doctor(e, cid, email, pw="MyOwnPass1"):
    p = account(e, cid, email=email)["password"]
    t = sign_in(e, email, p)["access_token"]
    return portal(e, t, "POST", "/doctor/change-password", json={"current_password": p, "new_password": pw})["access_token"]


def board(e, title="B", who=A):
    b = e.call(who, "POST", "/advisory-boards", 201, json={"title": title, "status": "planning"})
    m = e.call(who, "GET", f"/advisory-boards/{b['id']}/primary-meeting")
    return b["id"], m["id"]


def test_create_login_and_first_sign_in():
    e = Env(); mail_on()
    cid = doctor(e, email="Asha@D.com")
    r = account(e, cid, send_email=True)
    assert r["email_sent"] and r["account"]["email"] == "asha@d.com" and len(r["password"]) == 12
    assert r["password"] in text_of(OUTBOX[0]) and "/login" in text_of(OUTBOX[0])
    e.db.expire_all()
    assert all(r["password"] not in (l.body_preview or "") for l in e.db.query(EmailLog)), "password in the email log"
    assert all(r["password"] not in (c.body or "") for c in e.db.query(DrCommunication))
    s = sign_in(e, " ASHA@d.com ", r["password"])
    assert s["user"]["role"] == "doctor"
    t = s["access_token"]
    assert portal(e, t, "GET", "/doctor/me")["must_change_password"]
    portal(e, t, "GET", "/doctor/boards", 403)
    portal(e, t, "PUT", "/doctor/me", 403, json={"phone": "1"})
    portal(e, t, "POST", "/doctor/change-password", 400, json={"current_password": "nope", "new_password": "MyOwnPass1"})
    portal(e, t, "POST", "/doctor/change-password", 400, json={"current_password": r["password"], "new_password": "short"})
    t2 = portal(e, t, "POST", "/doctor/change-password",
                json={"current_password": r["password"], "new_password": "MyOwnPass1"})["access_token"]
    portal(e, t, "GET", "/doctor/me", 401)
    assert portal(e, t2, "GET", "/doctor/boards") == []
    sign_in(e, "asha@d.com", r["password"], 401)
    c = next(x for x in e.call(A, "GET", "/dr-comms/contacts") if x["id"] == cid)
    assert c["login"] == "active"
    assert e.call(A, "GET", f"/dr-comms/contacts/{cid}/account")["account"]["last_login_at"]


def test_doctor_token_opens_nothing_else():
    e = Env()
    t = ready_doctor(e, doctor(e), "asha@d.com")
    for path in ("/auth/me", "/dr-comms/contacts", "/advisory-boards", "/board-kols", "/team/users", "/hcp/", "/polls"):
        portal(e, t, "GET", path, 401)
    e.login(A)
    portal(e, e.tokens[A], "GET", "/doctor/me", 401)


def test_change_credentials_and_switch_off():
    e = Env(); mail_on()
    cid = doctor(e)
    t = ready_doctor(e, cid, "asha@d.com")
    url = f"/dr-comms/contacts/{cid}/account"
    r = e.call(A, "PUT", url, json={"email": "new@d.com", "send_email": True})
    assert r["password"] is None and "unchanged" in text_of(OUTBOX[-1])
    sign_in(e, "asha@d.com", "MyOwnPass1", 401)
    sign_in(e, "new@d.com", "MyOwnPass1")
    r = e.call(A, "PUT", url, json={"password": "Admin-Set-1"})
    portal(e, t, "GET", "/doctor/me", 401)
    t = sign_in(e, "new@d.com", "Admin-Set-1")["access_token"]
    assert portal(e, t, "GET", "/doctor/me")["must_change_password"]
    e.call(A, "PUT", url, json={"is_active": False})
    portal(e, t, "GET", "/doctor/me", 401)
    sign_in(e, "new@d.com", "Admin-Set-1", 403)
    sign_in(e, "new@d.com", "wrong-one", 401)
    e.call(A, "PUT", url, json={"is_active": True})
    sign_in(e, "new@d.com", "Admin-Set-1")
    e.call(A, "PUT", url, 400, json={})
    e.call(A, "PUT", url, 400, json={"password": "short"})


def test_which_emails_can_be_used():
    e = Env()
    c1, c2, c3 = doctor(e), doctor(e, "Dr Bala K", "asha@d.com"), doctor(e, "Dr No Mail", None)
    account(e, c1)
    account(e, c1, expect=409)
    account(e, c2, expect=409)                        # shares the first doctor's email
    account(e, c2, email="bala@d.com")
    account(e, c3, expect=400)
    account(e, c3, email="A2@x.com", expect=409)      # a team login
    account(e, c3, email="c3@d.com")
    e.db.expire_all()
    assert e.db.get(DrContact, c3).email == "c3@d.com" and e.db.get(DrContact, c2).email == "asha@d.com"


def test_failed_email_keeps_the_account():
    e = Env(); mail_on(); _Server.fail = True
    r = account(e, doctor(e), send_email=True)
    assert not r["email_sent"] and "down" in r["email_error"] and r["password"]
    sign_in(e, "asha@d.com", r["password"])


def test_two_organisations_know_the_doctor():
    e = Env()
    c1, c2 = doctor(e), doctor(e, who="a2@x.com")
    account(e, c1, password="Same-Pass-1")
    account(e, c2, who="a2@x.com", password="Same-Pass-1")
    r = sign_in(e, "asha@d.com", "Same-Pass-1")
    assert not r.get("access_token") and len(r["choose"]) == 2
    r = sign_in(e, "asha@d.com", "Same-Pass-1", account_id=r["choose"][1]["id"])
    assert r["access_token"]
    e.call("a2@x.com", "GET", f"/dr-comms/contacts/{c1}/account", 404)
    e.call("a2@x.com", "PUT", f"/dr-comms/contacts/{c1}/account", 404, json={"is_active": False})


def test_forgot_password():
    e = Env(); mail_on()
    cid = doctor(e)
    ready_doctor(e, cid, "asha@d.com")
    doctor_portal._reset_job = lambda email: svc.send_reset_links(e.db, email)
    ask = lambda m: e.http.post("/api/v1/public/doctor/forgot-password", json={"email": m})
    assert ask("nobody@d.com").json() == ask("asha@d.com").json() == {"ok": True}
    assert len(OUTBOX) == 1
    ask("asha@d.com")
    assert len(OUTBOX) == 1, "no second email straight away"
    token = re.search(r"reset-password#(\S+)", text_of(OUTBOX[0])).group(1)
    assert all(token not in (l.body_preview or "") for l in e.db.query(EmailLog))
    reset = lambda t, p: e.http.post("/api/v1/public/doctor/reset-password", json={"token": t, "new_password": p}).status_code
    assert reset(token, "short") == 400 and reset("", "Another-1x") == 400
    assert reset(token, "Another-1x") == 200 and reset(token, "Another-2x") == 400
    sign_in(e, "asha@d.com", "Another-1x")
    a = e.db.query(DrAccount).one()
    a.reset_sent_at = datetime.utcnow() - timedelta(hours=1); e.db.commit()
    ask("asha@d.com")
    token = re.search(r"reset-password#(\S+)", text_of(OUTBOX[-1])).group(1)
    a.reset_sent_at = datetime.utcnow() - timedelta(minutes=61); e.db.commit()
    assert reset(token, "Another-3x") == 400, "expired"


def test_board_uses_kol_database_and_doctor_sees_meeting():
    e = Env()
    c1, c2 = doctor(e, institution="City Hospital"), doctor(e, "Dr Bala K", "bala@d.com")
    bid, mid = board(e, "Cardio board")
    assert {k["id"] for k in e.call(A, "GET", "/board-kols")} == {f"dr:{c1}", f"dr:{c2}"}
    e.call(A, "PATCH", f"/advisory-boards/{bid}", json={"kol_ids": [f"dr:{c1}"]})
    assert e.call(A, "GET", f"/advisory-boards/{bid}")["kol_ids"] == [f"dr:{c1}"]
    p = e.call(A, "POST", f"/meetings/{mid}/participants", 201, json={"invitees": [{"dr_contact_id": c1, "role": "panel_member"}]})
    assert p[0]["user_name"] == "Dr Asha Rao" and p[0]["organization"] == "City Hospital" and p[0]["join_token"]
    assert e.call(A, "POST", f"/meetings/{mid}/participants", 201, json={"invitees": [{"dr_contact_id": c1, "role": "panel_member"}]}) == []
    assert e.http.get(f"/api/v1/public/meeting/join/{p[0]['join_token']}").json()["participant"]["name"] == "Dr Asha Rao"
    panel = e.call(A, "GET", f"/meetings/{mid}/engagement")["panel"]
    assert [x["name"] for x in panel] == ["Dr Asha Rao"] and panel[0]["invited"]

    t1, t2 = ready_doctor(e, c1, "asha@d.com"), ready_doctor(e, c2, "bala@d.com")
    m = portal(e, t1, "GET", "/doctor/boards")
    assert m[0]["title"] == "Cardio board" and m[0]["meetings"][0]["join_path"].endswith(p[0]["join_token"])
    assert portal(e, t2, "GET", "/doctor/boards") == []

    other = doctor(e, "Dr Other", "o@d.com", who="a2@x.com")
    e.call(A, "POST", f"/meetings/{mid}/participants", 400, json={"invitees": [{"dr_contact_id": other}]})
    e.call(A, "DELETE", f"/dr-comms/contacts/{c1}", 409)
    e.call(A, "DELETE", f"/dr-comms/contacts/{c2}")
    portal(e, t2, "GET", "/doctor/me", 401)


def test_doctor_edits_own_profile():
    e = Env()
    cid = doctor(e, phone="99")
    t = ready_doctor(e, cid, "asha@d.com")
    r = portal(e, t, "PUT", "/doctor/me", json={"phone": "98765", "region": " Pune ", "name": "Hacker", "email": "h@x.com"})
    assert (r["phone"], r["region"], r["name"], r["email"]) == ("98765", "Pune", "Dr Asha Rao", "asha@d.com")
    log = e.call(A, "GET", f"/dr-comms/contacts/{cid}/communications")
    assert any("phone: 99 → 98765" in (m["body"] or "") for m in log)


def test_move_from_find_new_kols():
    e = Env()
    have = doctor(e, "Dr. Asha Rao", "asha@d.com")
    mk = lambda **k: e.call(A, "POST", "/kol-directory/", 201, json=k)["id"]
    k1 = mk(title="Dr.", first_name="Asha", last_name="Rao", email="ASHA@d.com", state_city="Pune", institution="CH")
    k2 = mk(title="Dr.", first_name="Vik", last_name="Shah", email="vik@d.com", specialty="Cardio", contact_no="9876543210", notes="From CTRI")
    k3 = mk(first_name="Stays", last_name="Here", email="s@d.com")
    r = e.call(A, "POST", "/kol-directory/move-to-database", json={"ids": [k1, k2]})
    assert (r["moved"], r["created"], r["merged"]) == (2, 1, 1), r
    assert e.call(A, "POST", "/kol-directory/move-to-database", json={"ids": [k1, k2]})["moved"] == 0
    left = e.call(A, "GET", "/kol-directory/")
    assert [k["id"] for k in left["items"]] == [k3] and e.call(A, "GET", "/kol-directory/facets")["total"] == 1
    db = {c["name"]: c for c in e.call(A, "GET", "/dr-comms/contacts")}
    assert db["Dr. Asha Rao" if "Dr. Asha Rao" in db else "Dr Asha Rao"]["region"] == "Pune" and len(db) == 2
    v = db["Dr Vik Shah"]
    assert (v["speciality"], v["phone"], v["kol_id"]) == ("Cardio", "9876543210", k2)
    e.call(A, "GET", f"/kol-directory/{k2}")          # research profile still opens
    r = e.call(A, "POST", "/kol-directory/", 409, json={"first_name": "Vik", "email": "vik@d.com"})
    assert "KOL Database" in r["detail"]
    e.call("a2@x.com", "POST", "/kol-directory/move-to-database", json={"ids": [k3]})
    assert e.call(A, "GET", "/kol-directory/")["total"] == 1
    e.call(A, "DELETE", f"/dr-comms/contacts/{v['id']}")
    assert e.call(A, "GET", "/kol-directory/")["total"] == 2, "back in Find New KOLs"
    assert have


def test_team_permissions():
    e = Env()
    c1 = doctor(e)
    e.member("v@x.com", e.role("v", "kol_database.edit", "find_kols.edit", "advisory_boards.edit"))
    e.member("m@x.com", e.role("m", "kol_database.accounts"), kol_database={"scope": "all"})
    e.call("v@x.com", "POST", f"/dr-comms/contacts/{c1}/account", 403, json={})
    e.call("v@x.com", "POST", "/kol-directory/move-to-database", 403, json={"ids": [1]})
    account(e, c1, who="m@x.com")
    bid, mid = board(e)
    e.call(A, "PATCH", f"/advisory-boards/{bid}", json={"kol_ids": [f"dr:{c1}"]})
    assert e.call("v@x.com", "GET", "/board-kols") == []
    uid = next(u["id"] for u in e.call(A, "GET", "/team/users") if u["email"] == "v@x.com")
    e.call(A, "PUT", f"/team/users/{uid}", json={"access": {"advisory_boards": {"scope": "all"}}})
    assert [k["id"] for k in e.call("v@x.com", "GET", "/board-kols")] == [f"dr:{c1}"]
    e.call("v@x.com", "POST", f"/meetings/{mid}/participants", 201, json={"invitees": [{"dr_contact_id": c1}]})
    c2 = doctor(e, "Dr Hidden", "h@d.com")
    e.call("v@x.com", "POST", f"/meetings/{mid}/participants", 400, json={"invitees": [{"dr_contact_id": c2}]})


def test_old_board_kols_move_once():
    e = Env()
    have = doctor(e, "Dr Asha Rao", "asha@d.com")
    bid, mid = board(e)
    for i, (n, m, o) in enumerate([("Asha Rao", "asha@d.com", 1), ("Dr Bala K", "bala@d.com", 1), ("Asha R", "asha@d.com", 2)], 1):
        e.db.add(BoardKol(id=i, owner_user_id=o, name=n, email=m, affiliation="AIIMS", country="India", notes="hi"))
    e.db.commit()
    e.db.get(AdvisoryBoard, bid).kol_ids = '["own:1", "hcp:7", "own:2"]'
    e.db.add(MeetingParticipant(id=50, meeting_id=mid, board_kol_id=2, role="panel_member", access_token="tok", access_code="1234"))
    e.db.commit()
    for _ in range(2):
        kol_unify.move_board_kols(e.db)
        e.db.expire_all()
    docs = e.db.query(DrContact).filter(DrContact.owner_user_id == 1).all()
    assert len(docs) == 2 and e.db.query(DrContact).filter(DrContact.owner_user_id == 2).count() == 1
    bala = next(d for d in docs if d.id != have)
    assert (bala.institution, bala.region) == ("AIIMS", "India") and e.db.get(DrContact, have).institution == "AIIMS"
    assert json.loads(e.db.get(AdvisoryBoard, bid).kol_ids) == [f"dr:{have}", "hcp:7", f"dr:{bala.id}"]
    p = e.db.get(MeetingParticipant, 50)
    assert (p.dr_contact_id, p.board_kol_id, p.access_token, p.access_code) == (bala.id, None, "tok", "1234")
    assert e.http.get("/api/v1/public/meeting/join/tok").json()["participant"]["name"] == "Dr Bala K"


def test_board_shows_before_the_invitation():
    e = Env(); mail_on()
    cid, other = doctor(e), doctor(e, "Dr Bala K", "bala@d.com")
    t = ready_doctor(e, cid, "asha@d.com")
    bid, _ = board(e, "Cardio board")
    # "dr:1" must not match a board that only has "dr:1x"
    e.call(A, "PATCH", f"/advisory-boards/{bid}", json={"kol_ids": [f"dr:{cid}{other}"]})
    assert portal(e, t, "GET", "/doctor/boards") == []
    e.call(A, "PATCH", f"/advisory-boards/{bid}", json={"kol_ids": [f"dr:{cid}"]})
    b = portal(e, t, "GET", "/doctor/boards")
    assert [(x["title"], x["meetings"]) for x in b] == [("Cardio board", [])]


def test_portal_communications():
    e = Env(); mail_on()
    cid, other = doctor(e), doctor(e, "Dr Bala K", "bala@d.com")
    t = ready_doctor(e, cid, "asha@d.com")
    e.call(A, "POST", f"/dr-comms/contacts/{cid}/communications", json={"channel": "email", "body": "internal remark"})
    poll = e.poll(A, "P")
    e.db.get(Poll, poll).status = PollStatus.active
    e.db.commit()
    def send(to, kind, body="Hello"):
        e.call(A, "POST", "/dr-comms/send", json={"contact_ids": [to], "kind": kind, "subject": kind, "body": body})
    for k in ("Newsletter", "Publication update", "Invitation"):
        send(cid, k)
    send(cid, "Email", f"Vote\n\n[[poll:{poll}]]")
    send(other, "Email")
    rows = portal(e, t, "GET", "/doctor/communications")
    assert [(r["subject"], r["category"], r["read"]) for r in rows] == [
        ("Email", "email", False), ("Invitation", "email", False),
        ("Publication update", "publication", False), ("Newsletter", "newsletter", False)], rows
    m = portal(e, t, "GET", f"/doctor/communications/{rows[0]['id']}?api_base=https://api.test/api/v1")
    assert "https://api.test/api/v1/public/dr-comms/poll/" in m["html"] and "tq-vote" not in m["html"]
    assert "<base target='_blank'>" in m["html"]
    assert portal(e, t, "GET", "/doctor/communications")[0]["read"]
    log = e.call(A, "GET", "/dr-comms/email-log")
    theirs = next(r["id"] for r in log if r["contact_id"] == other)
    assert next(r for r in log if r["id"] == m["id"])["tracking"]["opens"] == 1
    portal(e, t, "GET", f"/doctor/communications/{theirs}", 404)


def test_conferences():
    e = Env(); mail_on()
    cid = doctor(e)
    t = ready_doctor(e, cid, "asha@d.com")
    add = lambda who=A, expect=201, **kw: e.call(who, "POST", "/conferences", expect,
                                                 json={"name": "DERMACON", "start_date": "2027-02-04", **kw})
    c = add(end_date="2027-02-07", website="dermacon.in")
    assert c["website"] == "https://dermacon.in"
    add(expect=400, end_date="2027-01-01"); add(expect=400, website="javascript:alert(1)"); add(expect=400, name=" ")
    add("a2@x.com", name="Other organisation")
    assert add()["end_date"] == "2027-02-04"
    assert [x["id"] for x in portal(e, t, "GET", "/doctor/conferences")][0] == c["id"]
    assert len(portal(e, t, "GET", "/doctor/conferences")) == 2
    body = {"contact_ids": [cid], "kind": "Conference", "subject": "S", "body": "B"}
    e.call(A, "POST", "/dr-comms/send", 404, json={**body, "conference_id": 2})
    e.call(A, "POST", "/dr-comms/send", json={**body, "conference_id": c["id"]})
    assert e.call(A, "GET", "/conferences")[0]["notified_ids"] == [cid]
    e.call("a2@x.com", "PUT", f"/conferences/{c['id']}", 404, json={"name": "x", "start_date": "2027-02-04"})
    e.member("u@x.com", e.role("Conf", "conferences.create"))
    mine = e.call("u@x.com", "POST", "/conferences", 201, json={"name": "Mine", "start_date": "2027-03-01"})
    assert [x["id"] for x in e.call("u@x.com", "GET", "/conferences")] == [mine["id"]]
    e.call("u@x.com", "DELETE", f"/conferences/{mine['id']}", 403)
    e.call(A, "DELETE", f"/conferences/{c['id']}")
    assert portal(e, t, "GET", "/doctor/communications")[0]["subject"] == "S"


def test_projects():
    e = Env(); mail_on()
    cid, other = doctor(e), doctor(e, "Dr B", "b@d.com")
    t = ready_doctor(e, cid, "asha@d.com")
    url = f"/dr-comms/contacts/{cid}/projects"
    p = e.call(A, "POST", url, 201, json={"code": " TP-1 ", "title": "Registry", "brief": "Line 1\nLine 2"})
    assert (p["code"], p["brief"]) == ("TP-1", "Line 1\nLine 2")
    e.call(A, "POST", url, 409, json={"code": "TP-1", "title": "Again"})
    e.call(A, "POST", url, 400, json={"code": " ", "title": "x"})
    q = e.call(A, "POST", f"/dr-comms/contacts/{other}/projects", 201, json={"code": "TP-1", "title": "Theirs"})
    e.call(A, "PUT", f"{url}/{p['id']}", json={"code": "TP-1", "title": "Registry 2"})
    e.call(A, "PUT", f"{url}/{q['id']}", 404, json={"code": "Z", "title": "Z"})
    e.call("a2@x.com", "GET", url, 404); e.call("a2@x.com", "DELETE", f"{url}/{p['id']}", 404)
    assert [(x["title"], x["brief"]) for x in portal(e, t, "GET", "/doctor/projects")] == [("Registry 2", None)]
    # A member needs the permission, and to see that doctor.
    e.member("u@x.com", e.role("Viewer", "kol_database.view"))
    e.call("u@x.com", "GET", url, 404); e.call("u@x.com", "POST", url, 403, json={"code": "a", "title": "b"})
    e.call(A, "DELETE", f"{url}/{p['id']}")
    assert portal(e, t, "GET", "/doctor/projects") == []
    e.call(A, "DELETE", f"/dr-comms/contacts/{other}")


def test_failed_board_move_changes_nothing():
    e = Env()
    e.db.add(BoardKol(owner_user_id=1, name="Dr X", email="x@d.com")); e.db.commit()
    real, kol_unify._move_board_kols = kol_unify._move_board_kols, lambda db: (real(db), 1 / 0)
    try:
        kol_unify.move_board_kols(e.db)
    finally:
        kol_unify._move_board_kols = real
    assert e.db.query(DrContact).count() == 0
    kol_unify.move_board_kols(e.db)
    assert e.db.query(DrContact).count() == 1


if __name__ == "__main__":
    import traceback
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_")]
    failed = 0
    for n, f in tests:
        try:
            f(); print("PASS", n)
        except Exception:
            failed += 1; print("FAIL", n); traceback.print_exc(limit=-3)
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(bool(failed))
