"""Organisation users: roles, permissions and whose data they see.

    ./venv/bin/python tests/test_team_access.py

Runs the real API with real logins on a temporary in-memory database.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.router as router
from app.core import permissions as P
from app.core import security
from app.core.database import Base, get_db
from app.models.assessment import Assessment
from app.models.assessment_score import AssessmentParameterScore
from app.models.audit_log import AuditLog
from app.models.dr_communication import DrCommunication, DrContact
from app.models.hcp import HCPProfile
from app.models.meeting import BoardMeeting
from app.models.poll import Poll
from app.models.user import User

compiles(MEDIUMTEXT, "sqlite")(lambda *a, **k: "TEXT")
PW = "Passw0rd!"
HASH = security.get_password_hash(PW)
Q = [{"title": "Q?", "options": [{"text": "A"}, {"text": "B"}], "type": "choice"}]


class Env:
    """Admin account 1 (org A), 2 (org B), 3 platform super admin."""

    def __init__(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        for i, role in ((1, "user"), (2, "user"), (3, "super_admin")):
            self.db.add(User(id=i, email=f"a{i}@x.com", full_name=f"Admin {i}", hashed_password=HASH, role=role))
        self.db.commit()
        app = FastAPI()
        app.include_router(router.api_router, prefix="/api/v1")

        def _db():
            s = sessionmaker(bind=engine)()
            try:
                yield s
            finally:
                s.close()
        app.dependency_overrides[get_db] = _db
        self.http = TestClient(app)
        self.tokens = {}

    def login(self, email):
        r = self.http.post("/api/v1/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        self.tokens[email] = r.json()["access_token"]
        return r.json()

    def call(self, who, method, path, expect=200, **kw):
        if who not in self.tokens:
            self.login(who)
        r = self.http.request(method, "/api/v1" + path, headers={"Authorization": f"Bearer {self.tokens[who]}"}, **kw)
        assert r.status_code == expect, f"{who} {method} {path}: {r.status_code} (wanted {expect}) {r.text[:300]}"
        return r.json() if "json" in r.headers.get("content-type", "") else r.content

    def role(self, name, *perms, admin="a1@x.com"):
        return self.call(admin, "POST", "/team/roles", 201, json={"name": name, "permissions": list(perms)})["id"]

    def member(self, email, *roles, admin="a1@x.com", **access):
        return self.call(admin, "POST", "/team/users", 201, json={
            "full_name": email.split("@")[0].title(), "email": email, "password": PW,
            "role_ids": list(roles), "access": access})["id"]

    def poll(self, who, title):
        return self.call(who, "POST", "/polls", 201, json={"title": title, "questions": Q})["id"]

    def titles(self, who, path="/polls"):
        d = self.call(who, "GET", path)
        d = d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))
        return {p["title"] for p in d}


A = "a1@x.com"
ALL_POLL = [f"polling.{a}" for a in ("view", "create", "edit", "delete", "export")]


def test_every_endpoint_has_a_rule():
    def deps(d):
        for x in d.dependencies:
            yield x.call
            yield from deps(x)
    names = set()
    for r in router.api_router.routes:
        calls, name = set(deps(r.dependant)), P.endpoint_name(r.endpoint)
        names.add(name)
        if security.get_current_user in calls and not calls & {security.get_current_admin, security.get_super_admin}:
            assert name in P.ROUTES, f"Add {name} to app/core/permissions.py"
    assert not set(P.ROUTES) - names, "rules for endpoints that no longer exist"
    known = {f"{m['key']}.{a}" for m in P.MODULES for a in m["actions"]}
    assert {p for need in P.ROUTES.values() for p in need} - {"*"} <= known


def test_roles_add_up_and_apply_at_once():
    e = Env()
    viewer, maker = e.role("Viewer", "polling.view"), e.role("Maker", "polling.create")
    uid = e.member("u@x.com", viewer)
    e.call("u@x.com", "POST", "/polls", 403, json={"title": "x", "questions": Q})
    e.call("u@x.com", "GET", "/surveys", 403)
    e.call(A, "PUT", f"/team/users/{uid}", json={"role_ids": [viewer, maker]})
    pid = e.poll("u@x.com", "mine")
    e.call("u@x.com", "DELETE", f"/polls/{pid}", 403)
    me = e.call("u@x.com", "GET", "/auth/me")
    assert me["email"] == "u@x.com" and me["permissions"] == ["polling.view", "polling.create"], me
    assert me["effective_services"] == ["polling"] and me["is_org_admin"] is False
    # One role on several users, and changing it reaches them on the next request.
    e.member("v@x.com", viewer)
    e.call(A, "PUT", f"/team/roles/{viewer}", json={"name": "Viewer", "permissions": ["surveys.view"]})
    e.call("v@x.com", "GET", "/polls", 403)
    e.call("v@x.com", "GET", "/surveys")
    e.call(A, "DELETE", f"/team/roles/{viewer}")
    e.call("v@x.com", "GET", "/surveys", 403)


def test_no_role_means_no_access():
    e = Env()
    e.member("u@x.com")
    for path in ("/polls", "/surveys", "/hcp/", "/dr-comms/contacts", "/advisory-boards", "/account/smtp-config",
                 "/account/billing", "/kol-directory/", "/form-links", "/team/users", "/team/roles", "/admin/users"):
        e.call("u@x.com", "GET", path, 403)
    assert e.call("u@x.com", "GET", "/auth/me")["permissions"] == []


def test_data_scopes():
    e = Env()
    r = e.role("Polls", *ALL_POLL)
    u, v = e.member("u@x.com", r), e.member("v@x.com", r)
    ids = {t: e.poll(w, t) for t, w in (("admin1", A), ("admin2", A), ("u1", "u@x.com"), ("v1", "v@x.com"))}
    everything = set(ids)
    assert e.titles(A) == everything
    assert e.titles("u@x.com") == {"u1"} and e.titles("v@x.com") == {"v1"}

    # Not visible = not found, for every action and not only in the list.
    for method, path in (("GET", ""), ("PUT", ""), ("DELETE", ""), ("GET", "/results"), ("GET", "/pptx")):
        kw = {"json": {"title": "hacked"}} if method == "PUT" else {}
        e.call("u@x.com", method, f"/polls/{ids['v1']}{path}", 404, **kw)
    assert e.titles(A) == everything

    def scope(**a):
        e.call(A, "PUT", f"/team/users/{u}", json={"access": {"polling": a}})
        return e.titles("u@x.com")
    assert scope(scope="all") == everything
    assert scope(scope="selected", people=[v]) == {"u1", "v1"}
    assert scope(scope="selected", people=[1]) == {"u1", "admin1", "admin2"}
    assert scope(scope="selected", people=[1, v]) == everything
    assert scope(scope="selected", records=[ids["admin2"]]) == {"u1", "admin2"}
    assert scope(scope="selected", people=[v], records=[ids["admin2"]]) == {"u1", "v1", "admin2"}
    e.call("u@x.com", "PUT", f"/polls/{ids['admin2']}", json={"title": "admin2"})
    assert scope(scope="own") == {"u1"}
    assert e.titles("v@x.com") == {"v1"}


def test_scopes_are_per_module():
    e = Env()
    r = e.role("Both", *ALL_POLL, "surveys.view")
    e.call(A, "POST", "/surveys", 201, json={"title": "S-admin", "questions": []})
    e.poll(A, "P-admin")
    e.member("u@x.com", r, surveys={"scope": "all"})
    assert e.titles("u@x.com", "/surveys") == {"S-admin"} and e.titles("u@x.com") == set()


def test_organisations_are_separate():
    e = Env()
    other = e.poll("a2@x.com", "B's poll")
    role_b = e.role("B role", *ALL_POLL, admin="a2@x.com")
    ub = e.member("ub@x.com", role_b, admin="a2@x.com")
    r = e.role("Polls", *ALL_POLL)
    u = e.member("u@x.com", r, polling={"scope": "all"})
    assert e.titles("u@x.com") == set()
    e.call("u@x.com", "GET", f"/polls/{other}", 403)
    # Another organisation's roles, users and records can't be used or touched.
    e.call(A, "PUT", f"/team/users/{u}", 400, json={"role_ids": [role_b]})
    for method, path in (("PUT", f"/team/users/{ub}"), ("DELETE", f"/team/users/{ub}"), ("DELETE", f"/team/roles/{role_b}")):
        e.call(A, method, path, 404, **({"json": {}} if method == "PUT" else {}))
    got = e.call(A, "PUT", f"/team/users/{u}", json={"access": {"polling": {
        "scope": "selected", "people": [ub, 2], "records": [other]}}})["access"]["polling"]
    assert got == {"scope": "selected", "people": [], "records": []}
    assert e.call(A, "GET", "/team/records/polling") == []


def test_children_follow_their_parent():
    e = Env()
    db = e.db
    r = e.role("KOL", "assessments.view", "assessments.edit", "assessments.approve", "assessments.delete",
               "kol_database.view", "kol_database.delete", "advisory_boards.view", "advisory_boards.delete")
    e.member("u@x.com", r)
    db.add_all([HCPProfile(id=1, user_id=1, full_name="Dr Hidden", specialty="x", institution="x", country="x"),
                Assessment(id=1, hcp_id=1, assessed_by=1, final_score=10, tier="T"),
                DrContact(id=1, owner_user_id=1, name="Dr Hidden", first_name="Hidden", email="h@x.com"),
                DrCommunication(id=1, owner_user_id=1, contact_id=1, channel="email", direction="out", body="secret")])
    db.flush()
    from app.models.assessment_parameter import AssessmentParameter
    db.add(AssessmentParameter(id=1, category="c", code="c", name="n", max_score=5))
    db.flush()
    db.add(AssessmentParameterScore(id=1, assessment_id=1, parameter_id=1, parameter_code="c", parameter_name="n",
                                    parameter_category="c", score=1, max_score=5))
    db.commit()
    board = e.call(A, "POST", "/advisory-boards", 201, json={"title": "Hidden board", "status": "planning"})["id"]
    meeting = db.query(BoardMeeting).filter(BoardMeeting.board_id == board).first()
    for method, path, body in (
            ("GET", "/hcp/1", None), ("DELETE", "/hcp/1", None), ("GET", "/assessments/1", None),
            ("PUT", "/assessments/parameter-score/1", {"score": 5}), ("PUT", "/assessments/parameter-score/1/verify", None),
            ("POST", "/assessments/1/approve", None), ("POST", "/assessments/1/reject", {"reason": "no"}),
            ("GET", "/dr-comms/communications/1", None), ("DELETE", "/dr-comms/communications/1", None),
            ("GET", "/dr-comms/contacts/1/communications", None), ("DELETE", "/dr-comms/contacts/1", None),
            ("GET", f"/advisory-boards/{board}", None), ("DELETE", f"/advisory-boards/{board}", None),
            *([("GET", f"/meetings/{meeting.id}", None), ("DELETE", f"/meetings/{meeting.id}", None)] if meeting else [])):
        e.call("u@x.com", method, path, 404, **({"json": body} if body is not None else {}))
    for path in ("/hcp/", "/assessments/", "/dr-comms/contacts", "/advisory-boards", "/meetings"):
        assert "Hidden" not in str(e.call("u@x.com", "GET", path)), path
    assert "'total': 1" not in str(e.call("u@x.com", "GET", "/assessments/stats"))


def test_work_is_stored_for_the_organisation_and_credited_to_the_person():
    e = Env()
    r = e.role("KOL", "assessments.view", "assessments.create", "assessments.edit", "assessments.delete")
    u = e.member("u@x.com", r)
    h = e.call("u@x.com", "POST", "/hcp/", 201, json={"full_name": "Dr New", "specialty": "Cardiology",
                                                      "institution": "AIIMS", "country": "India"})["id"]
    row = e.db.query(HCPProfile).filter(HCPProfile.id == h).one()
    assert (row.user_id, row.member_id) == (1, u)
    e.call("u@x.com", "PUT", f"/hcp/{h}", json={"full_name": "Dr New", "specialty": "Oncology"})
    assert {x.performed_by for x in e.db.query(AuditLog)} == {u}
    # Removing the person keeps the work, now the admin's.
    e.call(A, "DELETE", f"/team/users/{u}")
    e.db.expire_all()
    assert e.db.query(HCPProfile).filter(HCPProfile.id == h).one().member_id is None
    e.call("u@x.com", "GET", "/auth/me", 401)
    assert "Dr New" in str(e.call(A, "GET", "/hcp/"))


def test_duplicate_kol_is_refused_even_if_hidden():
    e = Env()
    e.member("u@x.com", e.role("K", "find_kols.view", "find_kols.create"))
    kol = {"first_name": "Asha", "email": "asha@x.com"}
    e.call(A, "POST", "/kol-directory/", 201, json=kol)
    e.call("u@x.com", "POST", "/kol-directory/", 409, json=kol)
    assert e.call("u@x.com", "POST", "/kol-directory/bulk", 201, json={"items": [kol]})["skipped"] == 1


def test_secret_links_need_edit():
    e = Env()
    pid = e.poll(A, "P")
    ro = e.member("ro@x.com", e.role("RO", "polling.view"), polling={"scope": "all"})
    assert e.call("ro@x.com", "GET", f"/polls/{pid}")["present_token"] is None
    e.http.post("/api/v1/public/office-addin/login", json={"email": "ro@x.com", "password": PW}).status_code == 403
    e.call(A, "PUT", f"/team/users/{ro}", json={"role_ids": [e.role("RW", "polling.edit")]})
    assert e.call("ro@x.com", "GET", f"/polls/{pid}")["present_token"] is not None
    r = e.http.post("/api/v1/public/office-addin/login", json={"email": "ro@x.com", "password": PW})
    assert r.status_code == 200 and r.json()["name"] == "Ro", r.text


def test_nobody_can_raise_their_own_rights():
    e = Env()
    e.member("u@x.com", e.role("All", *[f"{m['key']}.{a}" for m in P.MODULES for a in m["actions"]]))
    u = e.db.query(User).filter(User.email == "u@x.com").one()
    for method, path, body in (("POST", "/team/roles", {"name": "x", "permissions": ["polling.view"]}),
                               ("PUT", f"/team/users/{u.id}", {"role_ids": []}), ("GET", "/admin/users", None),
                               ("PUT", f"/admin/users/{u.id}", {"role": "super_admin"})):
        e.call("u@x.com", method, path, 403, **({"json": body} if body else {}))
    e.call("u@x.com", "PUT", "/account/profile", json={"full_name": "New Name", "organization": "X",
                                                       "allowed_services": ["surveys"]})
    e.db.expire_all()
    assert u.full_name == "New Name" and u.organization is None and u.allowed_services is None
    assert e.db.get(User, 1).full_name == "Admin 1"
    # The platform admin can't turn a member into one either, and has no team.
    e.call("a3@x.com", "PUT", f"/admin/users/{u.id}", 400, json={"role": "admin"})
    e.call("a3@x.com", "PUT", "/admin/users/1", 400, json={"role": "admin"})
    e.call("a3@x.com", "DELETE", "/admin/users/1", 400)
    e.call("a3@x.com", "GET", "/team/users", 403)
    # Public sign-up never creates an admin.
    r = e.http.post("/api/v1/auth/register", json={"email": "z@x.com", "full_name": "Z", "password": PW,
                                                   "role": "super_admin"})
    assert r.status_code == 201 and r.json()["role"] == "user"


def test_limited_to_what_the_organisation_has():
    e = Env()
    e.db.get(User, 1).granted_services = '["polling"]'
    e.db.commit()
    assert {m["key"] for m in e.call(A, "GET", "/team/catalog")["modules"]} == {"polling", "settings", "billing"}
    r = e.role("R", "polling.view", "surveys.view", "made.up")
    assert e.call(A, "GET", "/team/roles")[0]["permissions"] == ["polling.view"]
    e.member("u@x.com", r)
    e.db.get(User, 1).granted_services = "[]"
    e.db.commit()
    e.call("u@x.com", "GET", "/polls", 403)


def test_deactivated():
    e = Env()
    u = e.member("u@x.com", e.role("R", "polling.view"))
    e.call("u@x.com", "GET", "/polls")
    e.call(A, "PUT", f"/team/users/{u}", json={"is_active": False})
    e.call("u@x.com", "GET", "/polls", 403)
    e.call(A, "PUT", f"/team/users/{u}", json={"is_active": True})
    e.db.get(User, 1).is_active = False
    e.db.commit()
    e.call("u@x.com", "GET", "/polls", 403)


def test_board_team_member_sees_the_board():
    e = Env()
    e.member("u@x.com", e.role("R", "advisory_boards.view"))
    b1, b2 = [e.call(A, "POST", "/advisory-boards", 201, json={"title": t, "status": "planning"})["id"] for t in ("One", "Two")]
    e.call(A, "POST", f"/advisory-boards/{b1}/team", 201, json={"email": "u@x.com", "role": "medical_writer"})
    assert e.titles("u@x.com", "/advisory-boards") == {"One"}
    e.call("u@x.com", "GET", f"/advisory-boards/{b2}", 404)


def test_form_errors():
    e = Env()
    r = e.role("R", "polling.view")
    e.call(A, "POST", "/team/roles", 409, json={"name": "R", "permissions": ["polling.view"]})
    e.call(A, "POST", "/team/roles", 400, json={"name": "Empty", "permissions": []})
    ok = {"full_name": "U", "email": "u@x.com", "password": PW, "role_ids": [r]}
    for bad, code in (({"email": "nope"}, 400), ({"password": "short"}, 400), ({"email": "A2@X.com"}, 409),
                      ({"role_ids": [999]}, 400), ({"full_name": " "}, 400)):
        e.call(A, "POST", "/team/users", code, json={**ok, **bad})
    assert e.call(A, "GET", "/team/users") == []


def test_existing_account_moves_into_the_team_once():
    from app.models.assessment_parameter import AssessmentParameter, UserParameterPreference
    from app.models.kol_directory import KOLDirectoryEntry
    from app.models.org import DataMigration
    from app.services.org_transfer import run_transfers
    e = Env()
    e.db.get(User, 2).granted_services = '["assessments", "polling", "find_kols"]'
    e.db.add_all([
        HCPProfile(id=1, user_id=2, full_name="Dr Two"), HCPProfile(id=2, user_id=1, full_name="Dr One"),
        KOLDirectoryEntry(id=1, user_id=1, first_name="Same", email="same@x.com"),
        KOLDirectoryEntry(id=2, user_id=2, first_name="Same", email="same@x.com"),
        KOLDirectoryEntry(id=3, user_id=2, first_name="Two", email="two@x.com"),
        AssessmentParameter(id=1, category="c", code="MINE", name="n", is_standard=False, created_by=2)])
    e.db.commit()
    e.db.add_all([Assessment(id=1, hcp_id=1, assessed_by=2), Assessment(id=2, hcp_id=2, assessed_by=1)])
    e.db.commit()
    e.poll(A, "Admin poll")
    e.poll("a2@x.com", "Moved poll")
    pairs = [("A2@x.com", "a1@x.com"), ("nobody@x.com", "a1@x.com"), ("a3@x.com", "a1@x.com")]
    run_transfers(e.db, pairs)

    u = e.call(A, "GET", "/team/users")
    assert [x["email"] for x in u] == ["a2@x.com"] and len(u[0]["roles"]) == 1
    assert e.titles("a2@x.com") == {"Moved poll"} and e.titles(A) == {"Admin poll", "Moved poll"}
    e.call("a2@x.com", "GET", "/hcp/1")
    e.call("a2@x.com", "GET", "/hcp/2", 404)
    for who, ids in ((A, [1, 2]), ("a2@x.com", [1])):
        d = e.call(who, "GET", "/assessments")
        assert (d["total"], sorted(x["id"] for x in d["items"])) == (len(ids), ids)
    e.call("a2@x.com", "GET", "/surveys", 403)          # did not have it before either
    e.call("a2@x.com", "GET", "/team/users", 403)
    rows = {k.id: (k.user_id, k.member_id) for k in e.db.query(KOLDirectoryEntry)}
    assert rows == {1: (1, None), 2: (2, None), 3: (1, 2)}      # the duplicate is kept, not deleted
    assert u[0]["access"]["find_kols"] == {"scope": "selected", "people": [], "records": [1]}
    assert not e.db.query(UserParameterPreference).filter_by(user_id=1, parameter_id=1).one().is_enabled
    assert e.db.get(User, 3).org_owner_id is None

    # Once only: undoing it by hand, or a new sign-up with that email, is left alone.
    e.db.get(User, 2).org_owner_id = None
    e.db.commit()
    run_transfers(e.db, pairs)
    e.db.expire_all()
    assert e.db.get(User, 2).org_owner_id is None and e.db.query(DataMigration).count() == 3


def test_failed_move_changes_nothing():
    from app.models.org import DataMigration
    from app.services import org_transfer
    e = Env()
    e.poll("a2@x.com", "P")
    real, org_transfer.clean_permissions = org_transfer.clean_permissions, lambda *a: 1 / 0
    try:
        org_transfer.run_transfers(e.db, [("a2@x.com", "a1@x.com")])
    finally:
        org_transfer.clean_permissions = real
    assert e.db.query(Poll).one().user_id == 2 and e.db.query(DataMigration).count() == 0
    org_transfer.run_transfers(e.db, [("a2@x.com", "a1@x.com")])
    e.db.expire_all()
    assert e.db.query(Poll).one().user_id == 1


if __name__ == "__main__":
    import traceback
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_")]
    failed = 0
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except Exception:
            failed += 1
            print("FAIL", n)
            traceback.print_exc(limit=-3)
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(bool(failed))
