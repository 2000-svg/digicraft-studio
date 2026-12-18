"""שליחת תוצרים במייל: רק לכתובת של החשבון, רק קבצים שלך, ZIP אחד, הגבלה יומית."""
import io
import re
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture(scope="module")
def web(app):
    import web as w
    return w


@pytest.fixture
def outbox(web, monkeypatch):
    sent = []
    monkeypatch.setenv("BREVO_API_KEY", "test-key")
    monkeypatch.setenv("MAIL_FROM", "studio@example.com")
    monkeypatch.setattr(web.mailer, "_send_brevo", lambda *a: sent.append(a))
    return sent


def _png():
    buf = io.BytesIO()
    img = Image.new("RGB", (100, 100), "white")
    img.paste((176, 23, 58), (20, 20, 80, 80))
    img.save(buf, "PNG")
    return buf.getvalue()


def _user(web, app, name, email):
    users = web._users()
    if name not in users:
        app.register_user(name, email, "password123", status="active")
    c = TestClient(web.api)
    assert c.post("/login", data={"username": name, "password": "password123", "next": "/"},
                  follow_redirects=False).status_code == 303
    return c


def _make(c):
    import web
    r = c.post("/tool/contours", files={"image": ("a.png", _png(), "image/png")})
    names = re.findall(r'/files/([^"?]+)\?download=1', r.text)
    return r.text, names, web.csrf_token(web.current_user(c))


def test_no_button_without_mail_settings(web, app, monkeypatch):
    for k in ("BREVO_API_KEY", "SMTP_EMAIL", "SMTP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    c = _user(web, app, "rina", "rina@example.com")
    page, names, csrf = _make(c)
    assert "data-mail" not in page
    r = c.post("/email", data={"f": names, "csrf": csrf, "title": "x"})
    assert r.status_code == 503


def test_sends_zip_to_own_address(web, app, outbox):
    c = _user(web, app, "rina", "rina@example.com")
    page, names, csrf = _make(c)
    assert "data-mail" in page and "rina@example.com" in page
    r = c.post("/email", data={"f": names, "csrf": csrf, "title": "קווי גובה"})
    assert r.status_code == 200 and r.json() == {"ok": True, "to": "rina@example.com"}
    to, subject, text, html, att = outbox[-1]
    assert to == "rina@example.com" and "קווי גובה" in subject
    assert len(att) == 1 and att[0][0].endswith(".zip")
    assert sorted(zipfile.ZipFile(io.BytesIO(att[0][1])).namelist()) == sorted(set(names))
    assert web._users()["rina"]["emails"] == 1


def test_cannot_send_someone_elses_files_or_without_csrf(web, app, outbox):
    rina = _user(web, app, "rina", "rina@example.com")
    _, names, _ = _make(rina)
    other = _user(web, app, "tal", "tal@example.com")
    _, _, csrf = _make(other)
    assert other.post("/email", data={"f": names, "csrf": csrf}).status_code == 404
    assert rina.post("/email", data={"f": names, "csrf": "nope"}).status_code == 400
    assert other.post("/email", data={"f": ["../users.json"], "csrf": csrf}).status_code == 400
    assert not outbox


def test_change_address_saves_to_account(web, app, outbox):
    c = _user(web, app, "noam", "noam@example.com")
    _, names, csrf = _make(c)
    r = c.post("/email", data={"f": names, "csrf": csrf, "email": "tal@example.com"})
    assert r.status_code == 400 and "חשבון אחר" in r.json()["error"]
    assert c.post("/email", data={"f": names, "csrf": csrf, "email": "not-an-email"}).status_code == 400
    r = c.post("/email", data={"f": names, "csrf": csrf, "email": "Noam.New@Example.com"})
    assert r.json()["to"] == "noam.new@example.com"
    assert web._users()["noam"]["email"] == "noam.new@example.com"
    assert outbox[-1][0] == "noam.new@example.com"


def test_daily_limit(web, app, outbox):
    c = _user(web, app, "lia", "lia@example.com")
    _, names, csrf = _make(c)
    users = web._users()
    import time
    users["lia"]["mail_day"], users["lia"]["mail_today"] = time.strftime("%Y-%m-%d"), web.MAIL_DAILY_LIMIT
    web.engines.save_json(web.engines.USERS_FILE, users)
    r = c.post("/email", data={"f": names, "csrf": csrf})
    assert r.status_code == 429 and not outbox


def test_gallery_and_admin_show_mail(web, app, outbox):
    c = _user(web, app, "rina", "rina@example.com")
    assert "data-mail" in c.get("/gallery").text
    a = TestClient(web.api)
    a.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"})
    assert "מיילים" in a.get("/admin").text


def test_smtp_fallback_builds_message(web, monkeypatch):
    import smtplib
    monkeypatch.delenv("BREVO_API_KEY", raising=False)
    monkeypatch.setenv("SMTP_EMAIL", "me@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    got = {}

    class Fake:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def login(self, *a): pass
        def send_message(self, m): got["m"] = m
    monkeypatch.setattr(smtplib, "SMTP_SSL", Fake)
    web.mailer.send("a@example.com", "s", "t", "<p>h</p>", [("f.zip", b"PK", "application/zip")])
    m = got["m"]
    assert m["To"] == "a@example.com" and [p.get_filename() for p in m.iter_attachments()] == ["f.zip"]
