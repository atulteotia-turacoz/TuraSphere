"""HTML emailers, polls in an email and tracking (Dr Communications).

    ./venv/bin/python tests/test_dr_email_tracking.py

Uses an in-memory database and a fake mail sender: nothing real is read or sent.
"""
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.router as router   # loads every model
from app.api.endpoints import dr_communications as drc
from app.core.database import Base, get_db
from app.core.security import get_current_user
from app.models.dr_communication import DrCommunication, DrContact, DrEmailEvent
from app.models.email_log import EmailLog
from app.models.poll import Poll, PollStatus, PollVote
from app.models.user import User
from app.services import dr_email, email_service

compiles(MEDIUMTEXT, "sqlite")(lambda *a, **k: "TEXT")

BASE = "https://mail.example.com/api/v1"
QUESTIONS = [{"title": "Fav <drug>?", "type": "choice", "options": [{"text": "A & B"}, {"text": "C"}]},
             {"title": "Which apply?", "type": "choice", "allow_multiple": True, "options": ["X", "Y", "Z"]},
             {"title": "Why?", "type": "text"}]


class Env:
    def __init__(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        drc.SessionLocal = self.Session
        self.db = self.Session()
        for i in (1, 2):
            self.db.add(User(id=i, email=f"u{i}@x.com", full_name="U", hashed_password="x", role="user"))
        self.db.flush()
        for i, owner in ((1, 1), (2, 1), (3, 2)):
            self.db.add(DrContact(id=i, owner_user_id=owner, name=f"Dr Asha{i} Rao", title="Dr",
                                  first_name=f"Asha{i}", last_name="Rao", email=f"d{i}@x.com"))
        for i, owner in ((1, 1), (2, 2)):
            self.db.add(Poll(id=i, user_id=owner, title=f"Poll {i}", questions=json.dumps(QUESTIONS),
                             token=f"t{i}", status=PollStatus.active))
        self.db.commit()
        self.sent, self.fail = [], False
        email_service._resolve_smtp = lambda db, o: email_service._SmtpSettings("fake", 25, "", "", False, "T", "t@x.com")
        env = self

        class FakeSMTP:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def send_message(self, msg):
                if env.fail:
                    raise RuntimeError("mailbox full")
                env.sent.append(msg)
        email_service.smtplib.SMTP = FakeSMTP

        app = FastAPI()
        app.include_router(router.api_router, prefix="/api/v1")

        def _db():
            s = self.Session()
            try:
                yield s
            finally:
                s.close()
        app.dependency_overrides[get_db] = _db
        app.dependency_overrides[get_current_user] = lambda: self.Session().get(User, 1)
        self.c = TestClient(app, base_url="https://mail.example.com", follow_redirects=False)

    def send(self, body, ids=(1,), fmt="html", **kw):
        return self.c.post("/api/v1/dr-comms/send", json={
            "contact_ids": list(ids), "subject": "Hi {{last_name}}", "body": body, "body_format": fmt,
            "api_base": BASE, **kw})

    def html(self, i=-1):
        return self.sent[i].get_body(("html",)).get_content()

    def text(self, i=-1):
        return self.sent[i].get_body(("plain",)).get_content()

    def links(self, part, i=-1):
        return [html.unescape(u) for u in re.findall(r"(?:href|src)=[\"']([^\"']+)", self.html(i)) if part in u]

    def log(self):
        return self.c.get("/api/v1/dr-comms/email-log").json()


DOC = ("<!DOCTYPE html><html><head><style>.a{color:red}</style></head><body bgcolor='#eee'><h1>Dear {{last_name}}</h1>"
       "<a class=\"b\" href=\"https://site.com/p?a=1&amp;b=2\">Read</a><a href='mailto:x@y.z'>Mail</a>[[poll:1]]</body></html>")


def test_html_sent_as_designed():
    e = Env()
    assert e.send(DOC).status_code == 200
    h = e.html()
    assert h.lower().count("<html") == 1 and h.startswith("<!DOCTYPE html>") and "<h1>Dear Rao</h1>" in h
    assert "max-width:640px" not in h and "href='mailto:x@y.z'" in h
    assert "A &amp; B" in h and "Fav &lt;drug&gt;?" in h and "tq-vote:" not in h and "[[poll" not in h
    assert h.index("/open/") < h.index("</body>")
    t = e.text()
    assert "Dear Rao" in t and "https://site.com/p?a=1&b=2" in t and "<h1" not in t and "color:red" not in t


def test_stored_copy_has_no_tracking():
    e = Env()
    e.send(DOC)
    token = e.db.query(DrCommunication).one().track_token
    cid = e.log()[0]["id"]
    shown = e.c.get(f"/api/v1/dr-comms/communications/{cid}").json()["body"]
    for kept in (shown, e.db.query(EmailLog).one().body_preview, e.db.query(DrCommunication).one().body):
        assert token not in kept and "/open/" not in kept
    assert "tq-vote" not in shown
    assert e.log()[0]["tracking"]["opens"] == 0


def test_open_and_click():
    e = Env()
    e.send(DOC)
    pixel, click = e.links("/open/")[0], e.links("/click/")[0]
    for _ in range(2):
        r = e.c.get(pixel)
        assert r.headers["content-type"] == "image/gif" and "no-store" in r.headers["cache-control"]
    r = e.c.get(click)
    assert r.status_code == 302 and r.headers["location"] == "https://site.com/p?a=1&b=2"
    t = e.log()[0]["tracking"]
    assert (t["opens"], t["clicks"], t["votes"]) == (1, 1, 0) and t["first_open"]
    assert e.c.get(click.replace("site.com", "evil.com")).status_code == 400       # no open redirect
    assert e.c.get(f"{BASE}/public/dr-comms/open/nope.gif").status_code == 200


def test_click_alone_counts_as_opened():
    e = Env()
    e.send(DOC)
    e.c.get(e.links("/click/")[0])
    assert e.log()[0]["tracking"]["opens"] == 1


def test_poll_vote():
    e = Env()
    e.send(DOC)
    btn = e.links("/public/dr-comms/poll/")[1]
    page = e.c.get(btn)
    assert page.status_code == 200 and "value='1' checked" in page.text
    assert e.db.query(PollVote).count() == 0                  # a scanner opening the link does not vote
    r = e.c.post(btn, data={"q0": "1", "q1": ["0", "2"], "q2": "Because <b>"})
    assert r.status_code == 200 and "Thank you" in r.text
    v = e.db.query(PollVote).one()
    assert json.loads(v.selected_options) == {"0": [1], "1": [0, 2], "2": "Because <b>"}
    assert (v.voter_name, v.voter_email) == ("Dr Asha1 Rao", "d1@x.com")
    e.c.post(btn, data={"q0": "0"})                           # changing the answer does not add a vote
    e.db.expire_all()
    assert json.loads(e.db.query(PollVote).one().selected_options) == {"0": [0]}
    t = e.log()[0]["tracking"]
    assert t["votes"] == 2 and t["answer"] == "Fav <drug>?: A & B"
    assert e.c.get("/api/v1/polls/1/results").json()["total_votes"] == 1
    notes = [m["body"] for m in e.c.get("/api/v1/dr-comms/contacts/1/communications").json() if m["channel"] == "note"]
    assert len(notes) == 2


def test_same_poll_in_two_emails_is_one_vote():
    e = Env()
    e.send(DOC); e.send(DOC)
    for i in (0, 1):
        e.c.post(e.links("/public/dr-comms/poll/", i)[0], data={"q0": str(i)})
    assert e.db.query(PollVote).count() == 1


def test_bad_votes():
    e = Env()
    e.send(DOC)
    url = e.links("/public/dr-comms/poll/")[0].split("?")[0]
    for data in ({}, {"q0": "9"}, {"q0": "-1"}, {"q0": "\u00b2"}, {"q0": ["0", "1"]}):
        assert e.c.post(url, data=data).status_code == 400, data
    assert e.c.get(url[:-1] + "2").status_code == 404         # a poll that was not in this email
    e.db.query(Poll).filter(Poll.id == 1).one().status = PollStatus.closed
    e.db.commit()
    assert e.c.get(url).status_code == 410 and e.c.post(url, data={"q0": "0"}).status_code == 410
    assert e.db.query(PollVote).count() == 0


def test_poll_must_be_mine_and_open():
    e = Env()
    assert e.send("<p>[[poll:2]]</p>").status_code == 400     # another account's poll
    e.db.query(Poll).filter(Poll.id == 1).one().status = PollStatus.draft
    e.db.commit()
    r = e.send("<p>[[poll:1]]</p>")
    assert r.status_code == 400 and "not open" in r.json()["detail"] and not e.sent
    p = e.c.post("/api/v1/dr-comms/preview", json={"contact_ids": [], "subject": "", "body": "[[poll:1]]", "body_format": "html"}).json()
    assert "A &amp; B" in p["html"] and "tq-vote" not in p["html"] and p["warnings"]


def test_bulk_each_doctor_own_links_and_unsubscribe():
    e = Env()
    assert e.send(DOC, ids=(1, 2, 3)).json()["queued"] == 2   # 3 belongs to someone else
    assert len(e.sent) == 2 and e.links("/open/", 0) != e.links("/open/", 1)
    assert len(e.links("/unsubscribe/")) == 1
    e.send("<p>x</p><a href=\"{{unsubscribe_url}}\">Stop</a>", ids=(1, 2))
    assert len(e.links("/unsubscribe/")) == 1 and "Don't want" not in e.html()


def test_failed_then_resent_gets_new_links():
    e = Env()
    e.fail = True
    assert e.send(DOC).status_code == 502
    assert e.log()[0]["tracking"] is None
    e.fail = False
    r = e.c.post("/api/v1/dr-comms/resend", json={"comm_ids": [e.log()[0]["id"]], "api_base": BASE})
    assert r.status_code == 200 and e.links("/public/dr-comms/poll/")
    assert e.c.post(e.links("/public/dr-comms/poll/")[0], data={"q0": "0"}).status_code == 200


def test_plain_text_still_works():
    e = Env()
    e.send("Dear {{last_name}},\n\nLine one\nline two\n\n[[poll:1]]", fmt="text")
    h = e.html()
    assert "<p style='margin:0 0 14px'>Line one<br>line two</p>" in h and "<p style='margin:0 0 14px'><table" not in h
    assert e.links("/public/dr-comms/poll/")


def test_templates_and_stats():
    e = Env()
    big = "<p>" + "x" * 70000 + "</p>"
    t = e.c.post("/api/v1/dr-comms/templates", json={"name": "N", "subject": "S", "body": big, "body_format": "html"}).json()
    assert t["body_format"] == "html" and t["body"] == big
    assert e.c.post("/api/v1/dr-comms/templates", json={"name": "N", "subject": "S", "body": "b", "body_format": "x"}).status_code == 400
    e.send(DOC, ids=(1, 2), template_id=t["id"])
    e.c.get(e.links("/open/")[0])
    assert e.c.get("/api/v1/dr-comms/templates").json()[0]["stats"] == {"sent": 2, "opened": 1, "clicked": 0, "voted": 0}


def test_export_and_warnings():
    e = Env()
    e.send(DOC)
    e.c.post(e.links("/public/dr-comms/poll/")[0], data={"q0": "0"})
    r = e.c.post("/api/v1/dr-comms/email-log/export", json={"ids": [e.log()[0]["id"]], "format": "csv"})
    assert "Poll answer" in r.text and "Fav <drug>?: A & B" in r.text
    assert e.c.post("/api/v1/dr-comms/email-log/export", json={"ids": [e.log()[0]["id"]]}).status_code == 200
    assert len(dr_email.body_warnings("<script>1</script><img src='a.png'><img src='data:x'>", "y" * 110000)) == 4
    assert dr_email.body_warnings("<img src='https://x/a.png'>[[image:1]]", "") == []


if __name__ == "__main__":
    bad = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("ok  ", name)
            except Exception as ex:   # noqa: BLE001
                import traceback
                bad += 1; print("FAIL", name, repr(ex)); traceback.print_exc(limit=-2)
    sys.exit(1 if bad else 0)
