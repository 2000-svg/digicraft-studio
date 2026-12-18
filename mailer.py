"""
שליחת מיילים מהאתר (תוצרים למשתמשת).

שתי דרכים, לפי מה שמוגדר בשרת (Render > Environment):
1. Brevo (מומלץ, עובד גם בחבילה החינמית של Render שחוסמת SMTP):
     BREVO_API_KEY = מפתח ה-API מ-Brevo
     MAIL_FROM     = כתובת השולח, שאומתה ב-Brevo (Senders)
2. SMTP רגיל (למשל Gmail עם סיסמת אפליקציה; לא עובד ב-Render החינמי):
     SMTP_EMAIL, SMTP_PASSWORD, ואם צריך SMTP_HOST (ברירת מחדל smtp.gmail.com), SMTP_PORT (465)
"""
import base64
import json
import os
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
SENDER_NAME = "DigiCraft Studio"


class MailError(Exception):
    """שגיאה שאפשר להציג למשתמשת (בעברית)."""


def _env(name, default=""):
    return os.environ.get(name, default).strip()


def provider():
    if _env("BREVO_API_KEY") and (_env("MAIL_FROM") or _env("SMTP_EMAIL")):
        return "brevo"
    if _env("SMTP_EMAIL") and _env("SMTP_PASSWORD"):
        return "smtp"
    return None


def configured():
    return provider() is not None


def send(to, subject, text, html, attachments=()):
    """attachments: רשימה של (שם קובץ, bytes, mime כמו 'application/zip')."""
    kind = provider()
    if kind == "brevo":
        return _send_brevo(to, subject, text, html, attachments)
    if kind == "smtp":
        return _send_smtp(to, subject, text, html, attachments)
    raise MailError("שליחה במייל עוד לא הוגדרה בשרת.")


def _send_brevo(to, subject, text, html, attachments):
    body = {
        "sender": {"name": SENDER_NAME, "email": _env("MAIL_FROM") or _env("SMTP_EMAIL")},
        "to": [{"email": to}],
        "subject": subject,
        "htmlContent": html,
        "textContent": text,
    }
    if attachments:
        body["attachment"] = [{"name": n, "content": base64.b64encode(b).decode()} for n, b, _ in attachments]
    req = urllib.request.Request(BREVO_URL, data=json.dumps(body).encode(), method="POST", headers={
        "api-key": _env("BREVO_API_KEY"), "accept": "application/json", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        print(f"[DigiCraft] Brevo החזיר {e.code}: {detail}")
        raise MailError("שירות המייל סירב לשלוח. מנהלת האתר יכולה לראות את הסיבה ביומן השרת.") from e
    except OSError as e:
        print(f"[DigiCraft] Brevo לא זמין: {e}")
        raise MailError("לא הצלחתי להתחבר לשירות המייל. נסי שוב עוד כמה דקות.") from e


def _send_smtp(to, subject, text, html, attachments):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{SENDER_NAME} <{_env('SMTP_EMAIL')}>"
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments:
        main, _, sub = (mime or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=main, subtype=sub or "octet-stream", filename=name)
    host, port = _env("SMTP_HOST", "smtp.gmail.com"), int(_env("SMTP_PORT", "465") or 465)
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=60) as s:
                s.login(_env("SMTP_EMAIL"), _env("SMTP_PASSWORD"))
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=60) as s:
                s.starttls()
                s.login(_env("SMTP_EMAIL"), _env("SMTP_PASSWORD"))
                s.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        print(f"[DigiCraft] שליחת SMTP נכשלה: {e}")
        raise MailError("לא הצלחתי לשלוח את המייל. מנהלת האתר יכולה לראות את הסיבה ביומן השרת.") from e
