"""
DigiCraft Studio: הממשק החדש.

שרת FastAPI עם דפי HTML פשוטים, שעוטף את מנועי היצירה הקיימים ב-app.py.
ההגדרות של כל כלי (סליידרים, בחירות, צבעים) נקראות אוטומטית מהממשק הישן,
כך שאין שני מקומות לתחזק.
"""
import hashlib
import hmac
import os
import re
import secrets
import shutil
import tempfile
import time

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import app as engines

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
SESSION_COOKIE = "dc_session"
SESSION_TTL = 14 * 24 * 3600
# מפתח לחתימת עוגיית הכניסה. בלי SECRET_KEY בשרת, נוצר מפתח חדש בכל הפעלה (ואז צריך להתחבר מחדש).
SECRET_KEY = (os.environ.get("SECRET_KEY") or secrets.token_hex(32)).encode()

# ------------------------------------------------------------------
# קטלוג הכלים, מסודר לפי המכונות
# ------------------------------------------------------------------
CATEGORIES = [
    {"slug": "print3d", "title": "הדפסת תלת־ממד", "machine": "Bambu A1", "desc": "קובצי STL מוכנים להדפסה"},
    {"slug": "textile", "title": "סריגה ורקמה", "machine": "KH-840 · bernette b70", "desc": "דוגמאות לסריגה, רקמה וטקסטיל"},
    {"slug": "laser", "title": "לייזר וחריטה", "machine": "AtomStack", "desc": "קווים וקטוריים לחריטה ולחיתוך"},
    {"slug": "print", "title": "דפוס ואריזה", "machine": "", "desc": "גזרות אריזה וסימני הדפסה"},
    {"slug": "graphics", "title": "גרפיקה וניסויים", "machine": "", "desc": "אפקטים, קולאז' וטיפוגרפיה"},
]

TOOLS = [
    # slug, category, title, one-line description, engine function
    ("relief", "print3d", "תבליט מתמונה", "הופך תמונה לתבליט תלת־ממדי שנחתך לפי צורת האובייקט", "generate_pbr_and_stl"),
    ("raster-lines", "print3d", "קווי סריקה", "קווים גליים שעוקבים אחרי בהירות התמונה, כ־SVG וכ־STL", "generate_raster_lines"),
    ("voxels", "print3d", "פסל קוביות", "פסל איזומטרי מקוביות, עם קובץ STL", "generate_iso_voxels"),
    ("panels", "print3d", "אריחים מתחברים", "אריחים עם מחברים מכניים שננעלים זה בזה", "generate_panel_connector"),
    ("textile-matrix", "textile", "מטריצת טקסטיל", "ז'קארד, סריגה, רקמת איקסים וגובלן, עם צבעי חוטי DMC", "generate_pixel_matrix"),
    ("contours", "laser", "קווי גובה", "קווי גובה טופוגרפיים מתוך התמונה", "generate_contours"),
    ("guilloche", "laser", "גיליושה", "דוגמה גיאומטרית מסתובבת שמגיבה לתמונה", "generate_adaptive_guilloche"),
    ("waveform", "laser", "גלי קול", "שורות גלים שהגובה שלהן נקבע לפי התמונה", "generate_waveform"),
    ("depth-texture", "laser", "טקסטורת עומק", "עיגולים, ריבועים או משושים בגדלים לפי עומק", "generate_depth_texture"),
    ("dieline", "print", "גזרת אריזה", "פריסת קופסה עם קווי חיתוך וקיפול", "generate_custom_dieline"),
    ("print-marks", "print", "סימני רישום", "סימני חיתוך, רישום ושולי גלישה לדפוס", "generate_print_marks"),
    ("heatmap", "graphics", "מפת חום", "הדפס נקודות, רעש תרמי ושכבות חום", "generate_heatmap_room"),
    ("liquid", "graphics", "מסך נוזלי", "פיקסלים זוהרים שנוזלים כלפי מטה", "generate_liquid_screen"),
    ("xerox", "graphics", "קולאז' צילום", "הדפס מכונת צילום עם ברקוד וטקסט", "generate_xerox_collage"),
    ("gentype", "graphics", "טיפוגרפיה", "אותיות גנרטיביות בעברית ובאנגלית", "generate_gentype_typography"),
]

# כמה הגדרות מוצגות מיד; השאר תחת "הגדרות מתקדמות"
BASIC_FIELDS = 3

_HEB = re.compile(r"[֐-׿]")
_EMOJI = re.compile(r"^[^\w֐-׿\"'(]+")


def hebrew_label(text):
    """מנקה תוויות דו-לשוניות: 'אריגת ז'קארד (Jacquard Weave)' הופך ל'אריגת ז'קארד'."""
    if text is None:
        return ""
    text = _EMOJI.sub("", str(text)).strip()
    m = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", text)
    if not m:
        return text
    main, paren = m.group(1).strip(), m.group(2).strip()
    if _HEB.search(main):
        return main
    if _HEB.search(paren):
        return paren
    return text


def _read_wiring():
    """קורא מ-app.py איזה רכיב ממשק נכנס לאיזה פרמטר של כל מנוע."""
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    wiring = {}
    for fn, names in re.findall(r"\.click\(\s*fn=(generate_\w+),\s*inputs=\[([^\]]*)\]", src):
        wiring[fn] = [n.strip() for n in names.split(",")]
    return wiring


def _field(name):
    comp = getattr(engines, name)
    kind = type(comp).__name__
    f = {"name": name, "label": hebrew_label(comp.label), "value": comp.value}
    if kind in ("Image", "File"):
        f["type"] = "file"
    elif kind == "Slider":
        f.update(type="range", min=comp.minimum, max=comp.maximum, step=comp.step)
    elif kind in ("Radio", "Dropdown"):
        choices = [c[0] if isinstance(c, (list, tuple)) else c for c in comp.choices]
        f.update(type="choice", choices=[{"value": c, "label": hebrew_label(c)} for c in choices])
    elif kind == "Checkbox":
        f["type"] = "checkbox"
    elif kind == "ColorPicker":
        f["type"] = "color"
    else:
        f["type"] = "text"
        f["value"] = comp.value or ""
    return f


def build_catalog():
    wiring = _read_wiring()
    tools = {}
    for slug, cat, title, desc, fn in TOOLS:
        names = [n for n in wiring[fn] if n != "current_user_state"]
        fields = [_field(n) for n in names]
        file_field = next((f for f in fields if f["type"] == "file"), None)
        settings = [f for f in fields if f["type"] != "file"]
        tools[slug] = {
            "slug": slug, "category": cat, "title": title, "desc": desc, "fn": fn,
            "names": wiring[fn], "fields": {f["name"]: f for f in fields},
            "file_field": file_field,
            "image_optional": fn == "generate_panel_connector",
            "basic": settings[:BASIC_FIELDS], "advanced": settings[BASIC_FIELDS:],
            "sample": f"samples/{slug}.jpg",
        }
    return tools


CATALOG = build_catalog()

# ------------------------------------------------------------------
# כניסה: משתמשת אחת (מנהלת), עוגייה חתומה
# ------------------------------------------------------------------


def _sign(value):
    return hmac.new(SECRET_KEY, value.encode(), hashlib.sha256).hexdigest()


def make_session(username):
    payload = f"{username}|{int(time.time())}"
    return f"{payload}|{_sign(payload)}"


def current_user(request):
    raw = request.cookies.get(SESSION_COOKIE, "")
    parts = raw.split("|")
    if len(parts) != 3:
        return None
    user, ts, sig = parts
    if not hmac.compare_digest(sig, _sign(f"{user}|{ts}")):
        return None
    if not ts.isdigit() or time.time() - int(ts) > SESSION_TTL:
        return None
    users = engines.load_json(engines.USERS_FILE, {})
    if users.get(user, {}).get("role") != "admin":
        return None
    return user


# ------------------------------------------------------------------
# האפליקציה
# ------------------------------------------------------------------
api = FastAPI(title="DigiCraft Studio", docs_url=None, redoc_url=None, openapi_url=None)
api.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")
api.mount("/fonts", StaticFiles(directory=os.path.join(ROOT, "fonts")), name="fonts")
templates = Jinja2Templates(directory=os.path.join(ROOT, "templates"))
templates.env.globals.update(categories=CATEGORIES)


def _page(request, name, **ctx):
    ctx.setdefault("user", current_user(request))
    return templates.TemplateResponse(request, name, ctx)


def _need_login(request):
    if current_user(request) is None:
        return RedirectResponse(f"/login?next={request.url.path}", status_code=303)
    return None


@api.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/"):
    return _page(request, "login.html", next=next, error=None)


@api.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/")):
    user, _badge, _msg = engines.handle_login(username, password)
    users = engines.load_json(engines.USERS_FILE, {})
    if user == "guest" or users.get(user, {}).get("role") != "admin":
        locked = engines._login_locked((username or "").strip().lower())
        error = "יותר מדי ניסיונות. נסי שוב בעוד 15 דקות." if locked else "שם משתמש או סיסמה שגויים."
        return _page(request, "login.html", next=next, error=error)
    target = next if next.startswith("/") and not next.startswith("//") else "/"
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(SESSION_COOKIE, make_session(user), max_age=SESSION_TTL, httponly=True,
                    samesite="lax", secure=request.url.scheme == "https")
    return resp


@api.post("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@api.get("/", response_class=HTMLResponse)
def home(request: Request):
    if (r := _need_login(request)):
        return r
    by_cat = {c["slug"]: [t for t in CATALOG.values() if t["category"] == c["slug"]] for c in CATEGORIES}
    return _page(request, "home.html", by_cat=by_cat)


@api.get("/tool/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    if (r := _need_login(request)):
        return r
    tool = CATALOG.get(slug)
    if not tool:
        return _page(request, "404.html")
    return _page(request, "tool.html", tool=tool, values={}, result=None, error=None)


def _coerce(field, raw):
    t = field["type"]
    if t == "checkbox":
        return raw is not None
    if raw is None:
        return field["value"]
    if t == "range":
        try:
            v = float(raw)
        except ValueError:
            return field["value"]
        v = min(max(v, field["min"]), field["max"])
        return int(v) if float(field["step"]).is_integer() and float(field["min"]).is_integer() else v
    if t == "choice":
        allowed = [c["value"] for c in field["choices"]]
        return raw if raw in allowed else field["value"]
    if t == "color":
        return raw if re.fullmatch(r"#[0-9a-fA-F]{6}", raw or "") else field["value"]
    return str(raw)[:300]


@api.post("/tool/{slug}", response_class=HTMLResponse)
async def tool_run(request: Request, slug: str, image: UploadFile | None = File(None)):
    if (r := _need_login(request)):
        return r
    tool = CATALOG.get(slug)
    if not tool:
        return _page(request, "404.html")
    form = await request.form()
    user = current_user(request)
    values = {}
    tmpdir = tempfile.mkdtemp(prefix="dc_upload_")
    try:
        args = []
        for name in tool["names"]:
            if name == "current_user_state":
                args.append(user)
                continue
            field = tool["fields"][name]
            if field["type"] == "file":
                path = None
                if image is not None and image.filename:
                    data = await image.read(MAX_UPLOAD_BYTES + 1)
                    if len(data) > MAX_UPLOAD_BYTES:
                        return _page(request, "tool.html", tool=tool, values=values, result=None,
                                     error="הקובץ גדול מדי (עד 15MB).")
                    ext = os.path.splitext(image.filename)[1].lower()[:6] or ".png"
                    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"):
                        return _page(request, "tool.html", tool=tool, values=values, result=None,
                                     error="אפשר להעלות רק תמונות (PNG, JPG, WEBP, GIF, BMP, SVG).")
                    path = os.path.join(tmpdir, "upload" + ext)
                    with open(path, "wb") as fh:
                        fh.write(data)
                elif not tool["image_optional"]:
                    return _page(request, "tool.html", tool=tool, values=values, result=None,
                                 error="צריך להעלות תמונה.")
                args.append(path)
                continue
            val = _coerce(field, form.get(name))
            values[name] = val
            args.append(val)

        started = time.time()
        try:
            out = getattr(engines, tool["fn"])(*args)
        except Exception as ex:  # מנוע שנכשל לא מפיל את האתר
            print(f"[DigiCraft] {tool['fn']} failed: {ex!r}")
            return _page(request, "tool.html", tool=tool, values=values, result=None,
                         error="משהו השתבש ביצירה. נסי תמונה אחרת או הגדרות אחרות.")
        outs = out if isinstance(out, (list, tuple)) else [out]
        files = []
        for o in outs:
            if isinstance(o, str) and os.path.isfile(o) and o not in files:
                if os.path.abspath(o).startswith(os.path.abspath(engines.HISTORY_DIR)):
                    files.append(o)
        result = {
            "png": next((os.path.basename(f) for f in files if f.endswith(".png")), None),
            "downloads": [{"name": os.path.basename(f), "kind": os.path.splitext(f)[1][1:].upper()} for f in files],
            "seconds": round(time.time() - started, 1),
        }
        return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


@api.get("/files/{name}")
def get_file(request: Request, name: str, download: int = 0):
    if current_user(request) is None:
        return RedirectResponse("/login", status_code=303)
    safe = os.path.basename(name)
    path = os.path.join(engines.HISTORY_DIR, safe)
    if safe != name or not os.path.isfile(path):
        return HTMLResponse("לא נמצא", status_code=404)
    return FileResponse(path, filename=safe if download else None)


@api.get("/gallery", response_class=HTMLResponse)
def gallery(request: Request):
    if (r := _need_login(request)):
        return r
    items = []
    for it in engines.clean_and_load_history():
        files = []
        for key in ("png_path", "svg_path", "stl_path"):
            p = it.get(key)
            if p and os.path.isfile(p):
                files.append({"name": os.path.basename(p), "kind": key.split("_")[0].upper()})
        if files:
            png = next((f["name"] for f in files if f["kind"] == "PNG"), None)
            items.append({"title": hebrew_label(it.get("room", "")), "date": it.get("date", ""), "png": png, "files": files})
    return _page(request, "gallery.html", items=items, days=engines.RETENTION_SECONDS // 86400)


@api.get("/healthz")
def health():
    return {"ok": True}


def run():
    import uvicorn
    port = int(os.environ.get("PORT", 7860))
    uvicorn.run(api, host="0.0.0.0", port=port, proxy_headers=True, forwarded_allow_ips="*")


if __name__ == "__main__":
    run()
