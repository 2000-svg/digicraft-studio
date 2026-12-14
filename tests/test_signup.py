"""הרשמה של משתמשים נוספים: אישור מנהלת, חסימה, גלריה וקבצים לכל משתמש בנפרד."""
import io
import re

import pytest
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture(scope="module")
def web(app):
    import web as w
    return w


def _client(web):
    return TestClient(web.api)


def _png():
    buf = io.BytesIO()
    img = Image.new("RGB", (100, 100), "white")
    img.paste((176, 23, 58), (20, 20, 80, 80))
    img.save(buf, "PNG")
    return buf.getvalue()


def _login(c, user, pw):
    return c.post("/login", data={"username": user, "password": pw, "next": "/"}, follow_redirects=False)


def _admin(web):
    c = _client(web)
    assert _login(c, "mai", "TestPass12345").status_code == 303
    return c


def _csrf(c):
    return re.search(r'name="csrf" value="([^"]+)"', c.get("/admin").text).group(1)


def _set_mode(web, mode):
    a = _admin(web)
    a.post("/admin/signup", data={"mode": mode, "csrf": _csrf(a)}, follow_redirects=False)
    assert web.signup_mode() == mode


def _register(c, name, email, pw="password123", pw2=None):
    return c.post("/register", data={"username": name, "email": email, "password": pw, "password2": pw2 or pw},
                  follow_redirects=False)


def test_login_page_links_to_signup(web):
    assert 'href="/register"' in _client(web).get("/login").text


def test_signup_waits_for_approval_then_works(web, app):
    web._signups_by_ip.clear()
    _set_mode(web, "approval")
    c = _client(web)
    r = _register(c, "dana", "dana@example.com")
    assert r.status_code == 200 and "מחכה לאישור" in r.text
    r = _login(c, "dana", "password123")
    assert r.status_code == 200 and "מחכה לאישור" in r.text
    assert c.get("/", follow_redirects=False).status_code == 303

    a = _admin(web)
    page = a.get("/admin").text
    assert "dana" in page and 'class="badge"' in page
    a.post("/admin/user", data={"name": "dana", "action": "approve", "csrf": _csrf(a)})
    assert _login(c, "dana", "password123").status_code == 303
    assert c.get("/", follow_redirects=False).status_code == 200
    # משתמש רגיל לא רואה את מסך הניהול
    assert "ניהול משתמשים" not in c.get("/admin").text
    assert 'href="/admin"' not in c.get("/").text


def test_bad_signups_rejected(web):
    web._signups_by_ip.clear()
    c = _client(web)
    assert "לא זהות" in _register(c, "noa", "noa@example.com", "password123", "password124").text
    assert "שמור" in _register(c, "mai", "x@example.com").text
    assert "תפוס" in _register(c, "dana", "other@example.com").text
    assert "רשומה" in _register(c, "dana2", "dana@example.com").text
    assert "8 תווים" in _register(c, "noa", "noa@example.com", "short", "short").text
    assert "בלי רווחים" in _register(c, "a b", "ab@example.com").text


def test_signup_rate_limited(web):
    web._signups_by_ip.clear()
    c = _client(web)
    for i in range(web.SIGNUPS_PER_IP_PER_HOUR):
        _register(c, f"bulk{i}", f"bulk{i}@example.com")
    assert "יותר מדי" in _register(c, "bulkx", "bulkx@example.com").text
    web._signups_by_ip.clear()


def test_honeypot_creates_nothing(web):
    c = _client(web)
    c.post("/register", data={"username": "robot", "email": "r@example.com", "password": "password123",
                              "password2": "password123", "website": "spam"})
    assert "robot" not in web._users()


def test_admin_actions_need_csrf(web):
    a = _admin(web)
    a.post("/admin/user", data={"name": "bulk0", "action": "approve", "csrf": "wrong"})
    assert web.engines.user_status(web._users()["bulk0"]) == "pending"


def test_each_user_sees_only_own_files(web):
    c = _client(web)
    assert _login(c, "dana", "password123").status_code == 303
    r = c.post("/tool/contours", files={"image": ("a.png", _png(), "image/png")})
    dana_svg = re.search(r'/files/([^"?]+\.svg)\?download=1', r.text).group(1)
    assert c.get(f"/files/{dana_svg}?download=1").status_code == 200
    assert web._users()["dana"]["downloads"] == 1

    a = _admin(web)
    r = a.post("/tool/contours", files={"image": ("b.png", _png(), "image/png")})
    mai_svg = re.search(r'/files/([^"?]+\.svg)\?download=1', r.text).group(1)
    assert c.get(f"/files/{mai_svg}").status_code == 404      # dana לא רואה קבצים של mai
    assert dana_svg[:-4] not in c.get("/gallery").text.replace(mai_svg, "") or mai_svg not in c.get("/gallery").text
    assert mai_svg[:-4] + ".png" not in c.get("/gallery").text
    assert a.get(f"/files/{dana_svg}").status_code == 200     # המנהלת רואה הכל
    assert "· dana" in a.get("/gallery").text


def test_blocked_user_is_logged_out(web):
    c = _client(web)
    assert _login(c, "dana", "password123").status_code == 303
    a = _admin(web)
    a.post("/admin/user", data={"name": "dana", "action": "block", "csrf": _csrf(a)})
    assert c.get("/", follow_redirects=False).status_code == 303
    assert "לא פעיל" in _login(c, "dana", "password123").text
    a.post("/admin/user", data={"name": "dana", "action": "unblock", "csrf": _csrf(a)})
    assert _login(c, "dana", "password123").status_code == 303


def test_open_and_closed_modes(web):
    web._signups_by_ip.clear()
    _set_mode(web, "open")
    c = _client(web)
    r = _register(c, "openuser", "open@example.com")
    assert r.status_code == 303 and c.get("/", follow_redirects=False).status_code == 200
    _set_mode(web, "closed")
    c2 = _client(web)
    assert "סגורה" in _register(c2, "late", "late@example.com").text
    assert "late" not in web._users()
    assert 'href="/register"' not in c2.get("/login").text
    _set_mode(web, "approval")


def test_admin_cannot_be_deleted(web):
    a = _admin(web)
    a.post("/admin/user", data={"name": "mai", "action": "delete", "csrf": _csrf(a)})
    assert "mai" in web._users()
    a.post("/admin/user", data={"name": "openuser", "action": "delete", "csrf": _csrf(a)})
    assert "openuser" not in web._users()


def test_old_accounts_without_status_wait_for_approval(app):
    assert app.user_status({"role": "user"}) == "pending"
    assert app.user_status({"role": "admin", "status": "blocked"}) == "active"
