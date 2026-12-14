import hashlib
import json
import time


def test_visitor_is_guest_and_admin_panel_locked(app):
    assert app.current_user_state.value == "guest"
    assert "🔒" in app.get_admin_dashboard("guest")


def test_admin_login_uses_env_password(app):
    assert app.handle_login("mai", "TestPass12345")[0] == "mai"
    assert app.handle_login("mai", "DigiCraft2026")[0] == "guest"


def test_passwords_are_hashed(app):
    users = json.load(open(app.USERS_FILE, encoding="utf-8"))
    assert all(app.is_hashed(u["password"]) for u in users.values())


def test_lockout_after_failed_logins(app):
    app._failed_logins.clear()
    for _ in range(5):
        app.handle_login("mai", "wrong")
    assert app.handle_login("mai", "TestPass12345")[0] == "guest"
    app._failed_logins.clear()


def test_reserved_usernames_blocked(app):
    assert app.handle_register("guest", "g@x.com", "12345678")[0] == "guest"


def test_reset_code_never_shown_and_expires(app):
    msg = app.send_recovery_email("mai@digicraft.studio")
    import re
    assert not re.search(r"\b\d{6}\b", msg)
    stats = json.load(open(app.STATS_FILE, encoding="utf-8"))
    stats.setdefault("reset_codes", {})["mai@digicraft.studio"] = {
        "code_hash": hashlib.sha256(b"123456").hexdigest(), "user": "mai", "time": time.time() - 3600, "tries": 0}
    json.dump(stats, open(app.STATS_FILE, "w", encoding="utf-8"))
    assert "שגוי" in app.reset_password_with_code("mai@digicraft.studio", "123456", "newpassword1")


def test_html_is_escaped(app):
    # שם עם HTML כבר לא עובר את ההרשמה, אבל גם אם הוא בקובץ ישן הוא מוצג כטקסט
    assert app.register_user("<b>x</b>", "x@y.z", "12345678")[0] is None
    users = json.load(open(app.USERS_FILE, encoding="utf-8"))
    users["<b>x</b>"] = {"username": "<b>x</b>", "password": app.hash_password("12345678"), "role": "user"}
    app.save_json(app.USERS_FILE, users)
    try:
        assert "&lt;b&gt;x" in app.get_admin_dashboard("mai")
    finally:
        users.pop("<b>x</b>")
        app.save_json(app.USERS_FILE, users)


def test_env_password_creates_missing_admin(app):
    """קובץ משתמשים ישן בלי 'mai' לא אמור לנעול את המנהלת בחוץ."""
    original = open(app.USERS_FILE, encoding="utf-8").read()
    try:
        json.dump({"someone": {"username": "someone", "password": app.hash_password("x12345678"), "role": "user"}},
                  open(app.USERS_FILE, "w", encoding="utf-8"))
        app.init_databases()
        app._failed_logins.clear()
        assert app.handle_login("mai", "TestPass12345")[0] == "mai"
        assert json.load(open(app.USERS_FILE, encoding="utf-8"))["mai"]["role"] == "admin"
    finally:
        open(app.USERS_FILE, "w", encoding="utf-8").write(original)
