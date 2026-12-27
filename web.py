"""
DigiCraft Studio: הממשק החדש.

שרת FastAPI עם דפי HTML פשוטים, שעוטף את מנועי היצירה הקיימים ב-app.py.
ההגדרות של כל כלי (סליידרים, בחירות, צבעים) נקראות אוטומטית מהממשק הישן,
כך שאין שני מקומות לתחזק.
"""
import asyncio
import functools
import hashlib
import hmac
import io
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
import zipfile
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import app as engines
import embroidery
import mailer
import palette
import photo
import print3d_prep
import relief_brush
import sand
import simplify
import flat_sketch
import stl_maker
import wordgrid
import typewriter
import svg_read

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
SESSION_COOKIE = "dc_session"
SESSION_TTL = 14 * 24 * 3600
# מפתח לחתימת עוגיית הכניסה. בלי SECRET_KEY בשרת, נוצר מפתח חדש בכל הפעלה (ואז צריך להתחבר מחדש).
SECRET_KEY = (os.environ.get("SECRET_KEY") or secrets.token_hex(32)).encode()

# ------------------------------------------------------------------
# קטלוג הכלים, מסודר לפי המכונות
# ------------------------------------------------------------------
# אייקונים בקו דק (24x24, צבע לפי הטקסט)
_ICON = {
    "print3d": '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>',
    "textile": '<circle cx="11" cy="13" r="7"/><path d="M5.5 9.5c3 1 7 1 11-1M4.5 14c3.5 1.5 8.5 1.5 13-1M8 19c1-3 4-6 9-8"/><path d="M17 6c1.5-1.5 3-2 4-2"/>',
    "laser": '<path d="M12 2v8"/><path d="M9 4h6l-1 4h-4L9 4Z"/><path d="M4 20h16"/><path d="M12 13v3M8.5 14.5 10 16M15.5 14.5 14 16M12 18v2"/>',
    "print": '<path d="M7 8V3h10v5"/><rect x="3" y="8" width="18" height="9" rx="2"/><path d="M7 14h10v7H7z"/><path d="M17.5 11h.01"/>',
    "graphics": '<path d="M12 3a9 9 0 1 0 0 18c1.2 0 1.7-.8 1.7-1.6 0-1.3-1-1.6-1-2.6 0-.9.7-1.5 1.6-1.5H17a4 4 0 0 0 4-4c0-4.6-4-8.3-9-8.3Z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="14.5" cy="7" r="1"/>',
    "draw": '<path d="M18.4 2.6a2 2 0 0 1 2.9 2.9L12 14.8 9.2 12Z"/><path d="M9 12.2c-2.3-.4-4.2 1.4-4.4 3.6-.2 1.8-.9 3.2-2.6 4.2 3.6.9 7.4.1 8.6-2.6.6-1.4.3-3.3-1.6-5.2Z"/>',
    "words": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 7h2v2H7zM11 7h2v2h-2zM9 9h2v2H9zM7 11h2v2H7zM9 13h2v2H9zM11 15h2v2h-2zM15 7h2v10h-2z"/>',
    "sand": '<circle cx="5" cy="12" r="1.6"/><circle cx="9" cy="7" r="1.3"/><circle cx="9" cy="17" r="1.3"/><circle cx="13" cy="12" r="1.1"/><circle cx="16.5" cy="8" r=".9"/><circle cx="17" cy="15.5" r=".8"/><circle cx="20.5" cy="11" r=".6"/><circle cx="21" cy="18" r=".5"/><path d="M5 12 9 7M5 12l4 5M9 7l4 5"/>',
    "colors": '<rect x="3" y="4" width="5" height="16" rx="1.5"/><rect x="9.5" y="4" width="5" height="16" rx="1.5"/><rect x="16" y="4" width="5" height="16" rx="1.5"/><path d="M3 9h5M9.5 13h5M16 16h5"/>',
    "weave": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M12 3v18M17 3v18"/><path d="M3 8h4m5 0h5M7 13h5m5 0h4M3 18h4m5 0h5"/>',
    "helpers": '<path d="M14.5 6.5a4 4 0 0 0-5.3 5.3L3.5 17.5a1.4 1.4 0 0 0 2 2l5.7-5.7a4 4 0 0 0 5.3-5.3l-2.4 2.4-2-2 2.4-2.4Z"/>',
}


def _icon(slug):
    return ('<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.6" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_ICON[slug]}</svg>')


CATEGORIES = [
    {"slug": "print3d", "title": "הדפסת תלת־ממד", "machine": "Bambu A1", "desc": "קובצי STL מוכנים להדפסה"},
    {"slug": "textile", "title": "סריגה, רקמה ותפירה", "machine": "KH-840 · מכונות רקמה · Embrilliance", "desc": "דוגמאות לסריגה, קובצי רקמה, שרטוטים וגזרות"},
    {"slug": "laser", "title": "לייזר וחריטה", "machine": "AtomStack", "desc": "קווים וקטוריים לחריטה ולחיתוך"},
    {"slug": "print", "title": "דפוס ואריזה", "machine": "", "desc": "גזרות אריזה וסימני הדפסה"},
    {"slug": "graphics", "title": "גרפיקה וניסויים", "machine": "", "desc": "אפקטים, קולאז' וטיפוגרפיה"},
    {"slug": "weave", "title": "אריגה בנול", "machine": "נול רידג'יד הדל", "desc": "כמה חוט צריך, תכנון פסים ומשבצות בצבעי הפלטה, ומתמונה לדוגמת אריגה"},
    {"slug": "draw", "title": "סדנת ציור", "machine": "", "desc": "מציירים ביד על המסך ומקבלים קובץ למכונה"},
    {"slug": "words", "title": "סכמות מילים", "machine": "", "desc": "מילים ומספרים כמשבצות: צבעים וצורות, ASCII, רקמת צלב וכרטיס סריגה"},
    {"slug": "sand", "title": "חדר חול", "machine": "", "desc": "תמונות שמתפרקות לנקודות ומתאספות מחדש: קבצים ללייזר ולהדפסה, וסרטון לאינסטגרם"},
    {"slug": "colors", "title": "פלטות צבעים", "machine": "", "desc": "בונים פלטה, בוחנים אותה על עיצובים, בודקים שהיא עובדת ושומרים לשימוש חוזר"},
    {"slug": "helpers", "title": "כלי עזר", "machine": "", "desc": "הכנת קבצים לפני שליחה למכונה או לתוכנה"},
]
for _c in CATEGORIES:
    _c["icon"] = _icon(_c["slug"])
CATEGORY_BY_SLUG = {c["slug"]: c for c in CATEGORIES}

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

# כלים שלא מוציאים SVG (רק STL ותמונה), אז אין מה לפשט
NO_SVG_TOOLS = {"relief"}
SIMPLIFY_SLUG = "svg-simplify"
PRINT3D_SLUG = "svg-to-3d"
STL_SLUG = "to-stl"
EMB_SLUG = "embroidery"
EMB_CONVERT_SLUG = "embroidery-convert"
PALETTE_SLUG = "palette"
RELIEF_BRUSH_SLUG = "relief-brush"
WORD_SLUGS = {"colors": "words-colors", "ascii": "words-ascii", "cross": "words-cross", "knit": "words-knit"}
TYPEWRITER_SLUG = "typewriter"
FLAT_SLUG = "flat-sketch"
SAND_DOTS_SLUG = "sand-dots"
SAND_DRIFT_SLUG = "sand-drift"
SAND_VIDEO_SLUG = "sand-video"
# חדר פלטות צבעים: ארבעה כלים בדפדפן שחולקים פלטה אחת
STUDIO_MODES = [
    ("palette-build", "build", "בניית פלטה",
     "בוחרים צבע אחד ומקבלים צבעים שמתאימים לו: משלים, שכנים, משולש, בהיר וכהה. נועלים מה שאהבת ומערבבים את השאר"),
    ("palette-preview", "preview", "בחינה על עיצובים",
     "רואים את הפלטה על פוסטר, דוגמת בד, סריגה, טלאי רקמה וחפץ מודפס, או צובעים מחדש תמונה או SVG שלך"),
    ("palette-check", "check", "בדיקת פלטה",
     "האם טקסט קריא על כל רקע, איך הפלטה נראית לעיוורי צבעים, והאם יש מספיק הבדל בין בהיר לכהה (חשוב לחריטה ולשחור־לבן)"),
    ("palette-library", "library", "הפלטות שלי",
     "כל הפלטות ששמרת, עם שם. פותחים, משנים ושומרים שוב"),
]
WEAVE_MODES = [
    ("weave-calc", "calc", "מחשבון חוטים לנול",
     "מכניסים את גודל הבד ואת המסרק (DPI), ומקבלים כמה חוטי שתי, כמה מטר חוט וכמה פקעות לקנות. עם הסבר איך הנול עובד"),
    ("weave-plaid", "plaid", "מתכנן פסים ומשבצות",
     "בונים פסים או משבצות בצבעי הפלטה שלך ורואים את הבד לפני שאורגים. יוצא סדר החוטים לשתי ולערב וכמה חוט מכל צבע"),
    ("weave-picture", "picture", "מתמונה לדוגמת אריגה",
     "תמונה הופכת לרשת צבעים לפי המסרק והגודל, לשטיח קיר או לטפסטרי. עם מקרא, ספירה וכמה חוט מכל צבע"),
]
PALETTE_LIB_FILE = "palettes.json"
PALETTE_LIB_MAX = 200
SAND_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".svg"}
SIMPLIFY_LEVELS = [{"value": k, "label": v} for k, v in simplify.LEVEL_LABELS.items()]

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
            "can_simplify": slug not in NO_SVG_TOOLS,
        }
    # כלי עזר: פישוט קובץ SVG קיים (לא מנוע מ-app.py)
    tools[SIMPLIFY_SLUG] = {
        "slug": SIMPLIFY_SLUG, "category": "helpers", "title": "פישוט SVG",
        "desc": "מקטין קובץ וקטורי כבד כדי ש-LightBurn, Inkscape ו-Illustrator לא ייתקעו",
        "fn": None, "names": [], "fields": {},
        "file_field": {"name": "svg", "type": "file", "label": "קובץ SVG"},
        "image_optional": False, "basic": [], "advanced": [],
        "sample": f"samples/{SIMPLIFY_SLUG}.jpg", "can_simplify": True, "svg_only": True,
        "button": "פישוט", "handler": "simplify",
    }

    def rng(name, label, lo, hi, step, val):
        return {"name": name, "type": "range", "label": label, "min": lo, "max": hi, "step": step, "value": val}

    # ברירות מחדל ל-Bambu A1: משטח 256 מ"מ, פיה 0.4 (קו מינימלי = שני קווי הדפסה), שכבות של 0.2 מ"מ
    p3_mode = {"name": "mode", "type": "choice", "label": "איך לחלק לשכבות", "value": "lines",
               "choices": [{"value": "lines", "label": "קווים שחוצים זה את זה: שכבות בלי חיתוכים"},
                           {"value": "stack", "label": "שכבות צבע מוערמות: גובה לכל צבע לפי סדר הציור"}]}
    p3 = [p3_mode,
          rng("width_mm", "רוחב ההדפסה (מ\"מ)", 20, 256, 1, 150),
          rng("min_line_mm", "עובי קו מינימלי (מ\"מ)", 0.4, 3, 0.1, 0.8),
          rng("gap_mm", "רווח מינימלי בין צורות (מ\"מ)", 0.2, 3, 0.1, 0.4),
          rng("step_mm", "הפרש גובה בין שכבות (מ\"מ)", 0.2, 3, 0.1, 0.6),
          rng("base_mm", "עובי לוח בסיס (מ\"מ, 0 = בלי)", 0, 5, 0.2, 1.2)]
    tools[PRINT3D_SLUG] = {
        "slug": PRINT3D_SLUG, "category": "print3d", "title": "SVG להדפסת תלת־ממד",
        "desc": "מעבה קווים דקים, שומר רווח בין צורות ומחלק לשכבות בלי חיתוכים. מוציא STL לכל שכבה",
        "fn": None, "names": [], "fields": {f["name"]: f for f in p3},
        "file_field": {"name": "svg", "type": "file", "label": "קובץ SVG"},
        "image_optional": False, "basic": p3[:4], "advanced": p3[4:],
        "sample": f"samples/{PRINT3D_SLUG}.jpg", "can_simplify": False, "svg_only": True,
        "button": "הכנה להדפסה", "handler": "print3d",
    }

    # רקמה: קובצי תפרים ש-Embrilliance ומכונות הרקמה פותחות
    def choice(name, label, opts, val):
        return {"name": name, "type": "choice", "label": label, "value": val,
                "choices": [{"value": v, "label": l} for v, l in opts]}

    # SVG או תמונה ל-STL אחד
    ts = [choice("mode", "איזה גוף ליצור",
                 [("flat", "הצורה עצמה, בגובה אחיד"),
                  ("levels", "מדרגות: גובה אחר לכל צבע"),
                  ("relief", "תבליט לפי בהיר וכהה (לצילום)")], "flat"),
          rng("width_mm", "רוחב הציור (מ\"מ)", 10, 256, 1, 100),
          rng("height_mm", "גובה הצורה (מ\"מ)", 0.4, 40, 0.2, 3),
          choice("plate", "לוח בסיס",
                 [("none", "בלי לוח"), ("outline", "לפי צורת הציור, עם שוליים"), ("rect", "מלבן")], "none"),
          rng("plate_mm", "עובי לוח הבסיס (מ\"מ)", 0.4, 10, 0.2, 1.6),
          rng("margin_mm", "שוליים של לוח הבסיס (מ\"מ)", 0, 20, 0.5, 3),
          rng("n_colors", "מספר מדרגות מקסימלי (במצב מדרגות)", 2, 8, 1, 4),
          choice("pick", "מה בולט",
                 [("auto", "כל מה ששונה מהרקע, והכהה הכי גבוה"), ("dark", "רק החלקים הכהים"),
                  ("light", "רק החלקים הבהירים, והבהיר הכי גבוה")], "auto"),
          rng("grow_mm", "עיבוי קווים מכל צד (מ\"מ, 0 = בלי)", 0, 2, 0.1, 0),
          rng("sensitivity", "כמה שונה מהרקע צריך להיות כדי להיכלל (%)", 4, 60, 1, 15),
          {"name": "mirror", "type": "checkbox", "label": "תמונת מראה (לחותמת)", "value": False},
          choice("detail", "רמת פירוט בתבליט", [("normal", "רגילה (קובץ קטן)"), ("high", "גבוהה (קובץ גדול יותר)")], "normal")]
    tools[STL_SLUG] = {
        "slug": STL_SLUG, "category": "print3d", "title": "SVG או תמונה ל־STL",
        "desc": "מעלים SVG, PNG או JPG ומקבלים קובץ STL אחד, סגור ומוכן ל-Bambu Studio: צורה בגובה אחיד, מדרגה לכל צבע או תבליט",
        "fn": None, "names": [], "fields": {f["name"]: f for f in ts},
        "file_field": {"name": "design", "type": "file", "label": "ציור"},
        "image_optional": False, "basic": ts[:4], "advanced": ts[4:],
        "sample": f"samples/{STL_SLUG}.jpg", "can_simplify": False,
        "accept": ".svg,image/svg+xml,image/*", "pick": "בחירת SVG או תמונה",
        "hint": "SVG, PNG או JPG, עד 15MB · הכי טוב: ציור ברור על רקע חלק או שקוף",
        "button": "יצירת STL", "handler": "to_stl",
    }

    hoop = choice("hoop", "מכונה וחישוק (לבדיקה שהרקמה נכנסת)",
                  [("100x150", "המכונה של אבא (GRBL) · 10 × 15 ס\"מ"),
                   ("b70-L", "bernette b70 · חישוק L ‏26 × 16 ס\"מ"),
                   ("b70-M", "bernette b70 · חישוק M ‏18 × 12 ס\"מ"),
                   ("b70-S", "bernette b70 · חישוק S ‏7 × 5 ס\"מ"),
                   ("100x100", "אחר · 10 × 10 ס\"מ"), ("130x180", "אחר · 13 × 18 ס\"מ"),
                   ("200x300", "אחר · 20 × 30 ס\"מ")], "100x150")
    emb = [rng("width_mm", "רוחב הרקמה (מ\"מ)", 15, 300, 1, 80),
           rng("n_colors", "מספר צבעי חוט (לתמונה)", 2, 8, 1, 4),
           hoop,
           rng("angle", "זווית שורות המילוי (מעלות)", 0, 165, 15, 45),
           rng("density", "מרווח בין שורות המילוי (מ\"מ, קטן = צפוף)", 0.3, 0.8, 0.05, 0.4),
           rng("stitch_len", "אורך תפר במילוי (מ\"מ)", 2, 5, 0.5, 3),
           {"name": "outline", "type": "checkbox", "label": "קו מתאר בתפר ריצה מסביב לכל מילוי", "value": True},
           {"name": "skip_background", "type": "checkbox", "label": "לדלג על הרקע של התמונה", "value": True}]
    gfields = [rng("z_per_stitch", "G-code: תנועת Z לכל תפר (סיבוב מחט אחד)", 0.1, 50, 0.1, 10),
               {"name": "flip_x", "type": "checkbox", "label": "G-code: היפוך X", "value": False},
               {"name": "flip_y", "type": "checkbox", "label": "G-code: היפוך Y", "value": True}]
    emb += gfields
    tools[EMB_SLUG] = {
        "slug": EMB_SLUG, "category": "textile", "title": "קובץ רקמה מציור",
        "desc": "הופך SVG או תמונה לקובצי תפרים: DST, PES ועוד ל-Embrilliance, ו-G-code למכונה עם GRBL",
        "fn": None, "names": [], "fields": {f["name"]: f for f in emb},
        "file_field": {"name": "design", "type": "file", "label": "ציור"},
        "image_optional": False, "basic": emb[:3], "advanced": emb[3:],
        "sample": f"samples/{EMB_SLUG}.jpg", "can_simplify": False,
        "accept": ".svg,image/svg+xml,image/*", "pick": "בחירת SVG או תמונה",
        "hint": "SVG (הכי מדויק), PNG או JPG, עד 15MB",
        "button": "יצירת קובץ רקמה", "handler": "embroidery",
    }
    conv = [hoop] + gfields
    tools[EMB_CONVERT_SLUG] = {
        "slug": EMB_CONVERT_SLUG, "category": "textile", "title": "בדיקה והמרה של קובץ רקמה",
        "desc": "מעלים קובץ רקמה (למשל DST שנשמר ב-Embrilliance) ומקבלים תצוגה, נתונים, והמרה לכל הפורמטים כולל G-code",
        "fn": None, "names": [], "fields": {f["name"]: f for f in conv},
        "file_field": {"name": "stitches", "type": "file", "label": "קובץ רקמה"},
        "image_optional": False, "basic": conv[:1], "advanced": conv[1:],
        "sample": f"samples/{EMB_CONVERT_SLUG}.jpg", "can_simplify": False,
        "accept": ",".join(sorted(embroidery.READ_EXT)), "pick": "בחירת קובץ רקמה",
        "hint": "DST, PES, EXP, JEF, VP3, HUS, XXX ועוד, עד 15MB",
        "button": "בדיקה והמרה", "handler": "emb_convert",
    }

    # מכחול תבליט: ציור בדפדפן, ומשם תמונה וקובץ STL
    rb = [rng("width_mm", "רוחב ההדפסה (מ\"מ)", 20, 256, 1, 100),
          rng("relief_mm", "גובה התבליט מעל הבסיס (מ\"מ)", 0.4, 20, 0.2, 4),
          rng("base_mm", "עובי בסיס (מ\"מ)", 0.4, 5, 0.2, 1.2),
          choice("body", "צורת הגוף", [("shape", "נחתך לפי הציור"), ("plate", "לוח מלבני בגודל הקנבס")], "shape"),
          choice("detail", "רמת פירוט", [("normal", "רגילה (קובץ קטן)"), ("high", "גבוהה (קובץ גדול יותר)")], "normal")]
    tools[RELIEF_BRUSH_SLUG] = {
        "slug": RELIEF_BRUSH_SLUG, "category": "draw", "title": "מכחול תבליט",
        "desc": "מציירים קווים שמנים של פלסטלינה, פלסטיק או מתכת עם אור וצל. יוצא PNG וקובץ STL ל-Bambu",
        "fn": None, "names": [], "fields": {f["name"]: f for f in rb},
        "file_field": None, "image_optional": True, "basic": rb[:3], "advanced": rb[3:],
        "sample": f"samples/{RELIEF_BRUSH_SLUG}.jpg", "can_simplify": False,
        "handler": "relief_brush", "template": "relief_brush.html",
    }

    # פלטת צבעים: מתמונה או מקודים, עם חוטי DMC ופילמנט Bambu הקרובים
    pal = [{"name": "codes", "type": "text", "value": "",
            "label": "או קודי צבע / קישור Coolors (לא חובה, למשל ‎#B0173A #A1716E)"},
           rng("n_colors", "כמה צבעים להוציא מהתמונה", 2, 12, 1, 6),
           choice("filament", "סוג הפילמנט להתאמה", [(t, t) for t in palette.FILAMENT_TYPES] + [("all", "כל הסוגים")],
                  "PLA Basic")]
    tools[PALETTE_SLUG] = {
        "slug": PALETTE_SLUG, "category": "colors", "title": "חוטים, פילמנט וקבצים",
        "desc": "מוציאה פלטה מתמונה או מקודי צבע. קובצי ASE, GPL ו-Procreate, וחוט DMC ופילמנט Bambu קרובים לכל צבע",
        "fn": None, "names": [], "fields": {f["name"]: f for f in pal},
        "file_field": {"name": "image", "type": "file", "label": "תמונה"},
        "image_optional": True, "basic": pal, "advanced": [],
        "sample": f"samples/{PALETTE_SLUG}.jpg", "can_simplify": False,
        "accept": "image/*", "pick": "בחירת תמונה", "hint": "PNG או JPG, עד 15MB · או להקליד קודים למטה",
        "button": "יצירת פלטה", "handler": "palette",
    }

    # מצילום לשרטוט קווי (בהשראת croqi): קו מתאר וקווים פנימיים, בסיס לגזרות תפירה
    fs = [{"name": "width_cm", "type": "text", "value": "",
           "label": "הרוחב האמיתי של החפץ בס\"מ (לא חובה, אבל בלי זה הגודל לא אמיתי)"},
          choice("symmetry", "סימטריה ימין־שמאל",
                 [("none", "בלי: בדיוק כמו בצילום"), ("left", "לפי הצד השמאלי בתמונה"),
                  ("right", "לפי הצד הימני בתמונה")], "none"),
          choice("detail", "קווים פנימיים (תפרים, כיסים, צווארון)",
                 [("none", "בלי: רק קו מתאר"), ("few", "מעט: רק הבולטים"), ("normal", "רגיל"),
                  ("many", "הרבה")], "normal"),
          rng("seam_mm", "תוספת תפר מסביב (מ\"מ, 0 = בלי; בתפירה מקובל 10 עד 15)", 0, 30, 1, 0),
          {"name": "half", "type": "checkbox", "value": False,
           "label": "חצי גזרה על קפל (חצי אחד וקו קפל באמצע, בלי תוספת תפר על הקפל)"},
          choice("smooth", "החלקת הקו החיצוני",
                 [("low", "מעט: שומר פינות חדות"), ("normal", "רגילה"), ("high", "הרבה: קווים רכים")], "normal")]
    tools[FLAT_SLUG] = {
        "slug": FLAT_SLUG, "category": "textile", "title": "מצילום לשרטוט קווי",
        "desc": "מצלמים בגד או חפץ שמונח שטוח, ומקבלים שרטוט וקטורי נקי בגודל אמיתי: קו מתאר, תפרים ופרטים. "
                "עם תוספת תפר וחצי גזרה על קפל, כבסיס לגזרות תפירה. SVG ו-DXF",
        "fn": None, "names": [], "fields": {f["name"]: f for f in fs},
        "file_field": {"name": "image", "type": "file", "label": "צילום"},
        "image_optional": False, "basic": fs[:3], "advanced": fs[3:],
        "sample": f"samples/{FLAT_SLUG}.jpg", "can_simplify": False,
        "accept": "image/*", "pick": "בחירת צילום",
        "hint": "צילום מלמעלה, על רקע חלק בצבע שונה מהחפץ · PNG או JPG, עד 15MB",
        "button": "יצירת שרטוט", "handler": "flat_sketch",
    }

    _add_word_tools(tools)
    tw = [{"name": "palette", "type": "choice", "label": "פלטה", "value": typewriter.PALETTES[0]["key"],
           "choices": [{"value": p["key"], "label": p["label"]} for p in typewriter.PALETTES]},
          {"name": "direction", "type": "choice", "label": "כיוון הכתיבה", "value": "auto",
           "choices": [{"value": "auto", "label": "אוטומטי: כל שורה לפי השפה שלה"},
                       {"value": "rtl", "label": "הכול מימין לשמאל"}, {"value": "ltr", "label": "הכול משמאל לימין"}]},
          rng("size", "גודל אות (מ\"מ)", 2, 30, 0.5, 6),
          rng("width", "רוחב הדף (מ\"מ)", 40, 600, 5, 180),
          rng("spacing", "רווח בין אותיות (מ\"מ)", 0, 3, 0.1, 0),
          {"name": "flat", "type": "checkbox", "label": "צבע אחד לכל קבוצה (פחות צבעים: טוב לרקמה, ללייזר ולהדפסה בשכבות)", "value": False},
          {"name": "paper", "type": "checkbox", "label": "רקע לבן בקובץ ה-SVG", "value": False}]
    tools[TYPEWRITER_SLUG] = {
        "slug": TYPEWRITER_SLUG, "category": "graphics", "title": "מכונת כתיבה צבעונית",
        "desc": "כל אות שמקלידים הופכת למלבן צבעוני: תנועות, עברית, אנגלית, סימנים ומספרים, כל קבוצה בגוון משלה",
        "fn": None, "names": [], "fields": {f["name"]: f for f in tw},
        "file_field": None, "image_optional": True, "basic": tw[:2], "advanced": tw[2:],
        "sample": f"samples/{TYPEWRITER_SLUG}.jpg", "can_simplify": False,
        "button": "שמירה והורדה", "handler": "typewriter", "template": "typewriter.html",
    }
    _add_sand_tools(tools, rng, choice)
    for slug, mode, title, desc in STUDIO_MODES:
        tools[slug] = {
            "slug": slug, "category": "colors", "title": title, "desc": desc, "mode": mode,
            "fn": None, "names": [], "fields": {}, "file_field": None, "image_optional": True,
            "basic": [], "advanced": [], "sample": f"samples/{slug}.jpg", "can_simplify": False,
            "handler": "palette_studio", "template": "palette_studio.html"}
    for slug, mode, title, desc in WEAVE_MODES:
        tools[slug] = {
            "slug": slug, "category": "weave", "title": title, "desc": desc, "mode": mode,
            "fn": None, "names": [], "fields": {}, "file_field": None, "image_optional": True,
            "basic": [], "advanced": [], "sample": f"samples/{slug}.jpg", "can_simplify": False,
            "handler": "weaving", "template": "weaving.html"}
    tools[PALETTE_SLUG] = tools.pop(PALETTE_SLUG)   # בחדר הפלטות: אחרי ארבעת הכלים
    return {STL_SLUG: tools.pop(STL_SLUG), **tools}  # ראשון בחדר ההדפסה


def _add_sand_tools(tools, rng, choice):
    """חדר חול: נקודות וקווים, פיזור חול, סרטון."""
    chk = lambda name, label, v=False: {"name": name, "type": "checkbox", "label": label, "value": v}
    img = {"file_field": {"name": "image", "type": "file", "label": "תמונה"}, "image_optional": False,
           "accept": "image/*,.svg", "pick": "בחירת תמונה", "hint": "PNG, JPG או SVG, עד 15MB", "can_simplify": False,
           "fn": None, "names": []}
    dots = [rng("n_points", "כמה נקודות", 300, sand.MAX_POINTS, 100, 4000),
            rng("width_mm", "רוחב העבודה (מ\"מ)", 20, 400, 1, 150),
            choice("link_mode", "קווים בין הנקודות", list(sand.LINK_MODES.items()), "near"),
            chk("make_stl", "גם קובץ STL להדפסה (כל נקודה הופכת לעמוד, גבוה יותר באזור כהה)", True),
            choice("size_mode", "גודל הנקודות", list(sand.SIZE_MODES.items()), "dark"),
            rng("dot_min", "קוטר נקודה קטנה (מ\"מ)", 0.1, 3, 0.05, 0.3),
            rng("dot_max", "קוטר נקודה גדולה (מ\"מ)", 0.2, 6, 0.05, 1.2),
            rng("line_mm", "עובי הקווים (מ\"מ)", 0.05, 1, 0.05, 0.15),
            chk("invert", "הפוך: נקודות על הרקע במקום על הנושא (למשל לחריטה על חומר כהה)"),
            rng("contrast", "ניגודיות", 0.5, 3, 0.1, 1),
            rng("pin_max", "גובה עמוד מקסימלי מעל הלוח (מ\"מ)", 0.6, 10, 0.2, 3),
            rng("base_mm", "עובי הלוח (מ\"מ)", 0.6, 5, 0.2, 1.2),
            rng("seed", "גרסה (כל מספר נותן פיזור קצת אחר)", 1, 99, 1, 1)]
    tools[SAND_DOTS_SLUG] = dict(img, **{
        "slug": SAND_DOTS_SLUG, "category": "sand", "title": "נקודות וקווים",
        "desc": "התמונה הופכת לענן נקודות, צפוף באזורים הכהים, עם קווים שמחברים שכנות. SVG ללייזר (נקודות וקווים בשכבות נפרדות) ו-STL להדפסה",
        "fields": {f["name"]: f for f in dots}, "basic": dots[:4], "advanced": dots[4:],
        "sample": f"samples/{SAND_DOTS_SLUG}.jpg", "button": "יצירת נקודות", "handler": "sand_dots"})

    dirs = [("0", "← שמאלה"), ("180", "→ ימינה"), ("90", "↑ למעלה"), ("270", "↓ למטה"),
            ("45", "↖ למעלה ושמאלה"), ("135", "↗ למעלה וימינה"), ("225", "↘ למטה וימינה"), ("315", "↙ למטה ושמאלה")]
    dr = [choice("paper", "נייר", [("white", "לבן (נקודות כהות)"), ("black", "שחור (נקודות בהירות)")], "black"),
          choice("color_mode", "צבע החול", list(sand.COLOR_MODES.items()), "image"),
          choice("direction", "לאן החול עף", dirs, "0"),
          rng("position", "איפה הקו (מהצד שנשאר שלם עד הצד שעף)", -0.9, 0.9, 0.05, 0),
          rng("strength", "כמה רחוק החול עף", 0.1, 1.5, 0.05, 0.6),
          rng("scatter", "כמה הוא מתפזר לצדדים", 0, 1.5, 0.05, 0.5),
          rng("fade", "כמה ממנו נעלם בדרך", 0, 1, 0.05, 0.6),
          rng("n_points", "כמה גרגרים", 1000, sand.MAX_POINTS, 100, 9000),
          rng("dot_mm", "גודל גרגר (מ\"מ)", 0.1, 3, 0.05, 0.7),
          rng("width_mm", "רוחב העבודה (מ\"מ)", 20, 600, 1, 200),
          rng("seed", "גרסה (כל מספר נותן פיזור קצת אחר)", 1, 99, 1, 1)]
    tools[SAND_DRIFT_SLUG] = dict(img, **{
        "slug": SAND_DRIFT_SLUG, "category": "sand", "title": "פיזור חול",
        "desc": "צד אחד של התמונה נושב ומתפרק לחול, כמו רגע קפוא. SVG ו-PNG לחריטה, להדפסה או לפוסט",
        "fields": {f["name"]: f for f in dr}, "basic": dr[:5], "advanced": dr[5:],
        "sample": f"samples/{SAND_DRIFT_SLUG}.jpg", "button": "פיזור", "handler": "sand_drift"})

    tools[SAND_VIDEO_SLUG] = {
        "slug": SAND_VIDEO_SLUG, "category": "sand", "title": "סרטון חול",
        "desc": "עד 4 תמונות שמתפרקות לחול ומתאספות לתמונה הבאה. מקליטים סרטון קצר לרילס, הכול בתוך הדפדפן",
        "fn": None, "names": [], "fields": {}, "file_field": None, "image_optional": True,
        "basic": [], "advanced": [], "sample": f"samples/{SAND_VIDEO_SLUG}.jpg", "can_simplify": False,
        "handler": "sand_video", "template": "sand_video.html"}

def _word_fields(kind):
    """שדות הכלים בחדר סכמות מילים. הגופן והרווחים משותפים לכולם."""
    ch = lambda name, label, value, opts: {"name": name, "type": "choice", "label": label, "value": value,
                                           "choices": [{"value": str(v), "label": l} for v, l in opts]}
    rng = lambda name, label, lo, hi, step, v: {"name": name, "type": "range", "label": label,
                                                "min": lo, "max": hi, "step": step, "value": v}
    chk = lambda name, label, v=False: {"name": name, "type": "checkbox", "label": label, "value": v}
    font = ch("font", "גופן", "pixel", [(f["key"], f["label"]) for f in wordgrid.FONTS])
    size = rng("size", "גובה האות במשבצות (לא בגופן הפיקסלים, שהוא תמיד 7)", 8, 40, 1, 14)
    gaps = [rng("letter_gap", "רווח בין אותיות (משבצות)", 0, 4, 1, 1),
            rng("line_gap", "רווח בין שורות (משבצות)", 0, 8, 1, 2), chk("bold", "אותיות עבות")]
    direction = ch("direction", "כיוון", "auto", [("auto", "אוטומטי: כל שורה לפי השפה שלה"),
                                                ("rtl", "הכול מימין לשמאל"), ("ltr", "הכול משמאל לימין")])
    palette = ch("palette", "פלטה", "studio", [(p["key"], p["label"]) for p in wordgrid.PALETTES])
    color_by = ch("color_by", "איך לצבוע", "letter", [(c["value"], c["label"]) for c in wordgrid.COLOR_BY])
    invert = chk("invert", "הפוך: רקע מלא והמילים ריקות")
    if kind == "colors":
        basic = [palette, color_by, ch("shape", "צורה לכל משבצת", "square", [(c["value"], c["label"]) for c in wordgrid.SHAPES])]
        adv = [font, size, {"name": "one_color", "type": "color", "label": "הצבע (כשבוחרים צבע אחד)", "value": "#B0173A"},
               *gaps, invert, chk("background", "רקע לבן בקובץ"), direction]
    elif kind == "ascii":
        basic = [ch("fill", "התו למשבצת מלאה", "hash", [(c["value"], c["label"]) for c in wordgrid.ASCII_FILLS]),
                 ch("empty", "התו למשבצת ריקה", "space", [(c["value"], c["label"]) for c in wordgrid.ASCII_EMPTY]), font]
        adv = [size, chk("double", "שני תווים לכל משבצת (שלא ייראה מתוח)", True), color_by, *gaps, invert, direction]
    elif kind == "cross":
        basic = [palette, color_by, ch("fabric", "בד איידה (משבצות לאינץ')", "14", [(c, f"{c}") for c in wordgrid.FABRIC_COUNTS])]
        adv = [font, size, ch("one_dmc", "החוט (כשבוחרים צבע אחד)", "817", [(c, f"DMC {c} · {n}") for c, n, _h in wordgrid.DMC]),
               *gaps, direction]
    else:
        basic = [ch("orientation", "כיוון המילה על הבד", "along",
                    [("along", "לאורך הבד (מסובבת, כל אורך שרוצים)"), ("across", "לרוחב (עד 24 עיניים, בערך 4 אותיות)")]),
                 font, chk("mirror", "היפוך מראה בכרטיס (ברירת המחדל של כלי הסריגה, עוד לא נבדק)", True)]
        adv = [size, *gaps, invert, direction,
               {"name": "yarn_a", "type": "color", "label": "חוט א' (רקע) בתצוגה", "value": "#EADAD1"},
               {"name": "yarn_b", "type": "color", "label": "חוט ב' (המילה) בתצוגה", "value": "#B0173A"}]
    return basic, adv


_WORD_TOOLS = {
    "colors": ("צבעים וצורות", "כל אות הופכת למשבצות של 0.5 מ\"מ, בצבע ובצורה שבוחרים. SVG שכבה לכל צבע"),
    "ascii": ("ASCII", "המילה כטקסט מתווים כמו # או @, להעתקה ולהדבקה בכל מקום"),
    "cross": ("רקמת צלב", "סכמה עם סמלים, מקרא חוטי DMC, מספר תפרים וגודל על הבד, להדפסה כ-PDF"),
    "knit": ("כרטיס סריגה", "המילה ככרטיס ניקוב של 24 עמודות ל-KH-840, כקובץ לייזר ורשת טקסט"),
}


def _word_image_fields(kind):
    """הגדרות שמופיעות רק כשמעלים תמונה."""
    rng = lambda name, label, lo, hi, step, v: {"name": name, "type": "range", "label": label,
                                                "min": lo, "max": hi, "step": step, "value": v}
    if kind == "knit":
        f = [rng("img_cols", "רוחב בעיניים (עד 24, אם פחות הוא חוזר)", 4, 24, 1, 24)]
    else:
        f = [rng("img_cols", "רוחב התמונה במשבצות" + (" (כל משבצת 0.5 מ\"מ)" if kind == "colors" else ""),
                 10, wordgrid.MAX_IMAGE_COLS, 1, 60 if kind != "ascii" else 50),
             rng("img_colors", "כמה צבעים לקחת מהתמונה", 2, 8, 1, 4)]
    f.append({"name": "remove_bg", "type": "checkbox", "label": "הסרת רקע (הצבע של השוליים נשאר ריק)", "value": True})
    return f


def _add_word_tools(tools):
    for kind, slug in WORD_SLUGS.items():
        basic, adv = _word_fields(kind)
        img = _word_image_fields(kind)
        title, desc = _WORD_TOOLS[kind]
        tools[slug] = {
            "slug": slug, "category": "words", "title": title, "desc": desc, "kind": kind, "image_fields": img,
            "fn": None, "names": [], "fields": {f["name"]: f for f in basic + adv + img},
            "file_field": None, "image_optional": True, "basic": basic, "advanced": adv,
            "sample": f"samples/{slug}.jpg", "can_simplify": False,
            "button": "שמירה והורדה", "handler": "wordgrid", "template": "wordgrid.html",
        }



CATALOG = build_catalog()

# ------------------------------------------------------------------
# כניסה: המנהלת ומשתמשים שאושרו, עוגייה חתומה
# ------------------------------------------------------------------
SETTINGS_FILE = os.path.join(engines.DATA_DIR, "settings.json")
SIGNUP_MODES = {
    "approval": "באישור שלי: חשבון חדש מחכה עד שאאשר אותו",
    "open": "פתוחה: כל מי שנרשם/ת נכנס/ת מיד",
    "closed": "סגורה: אי אפשר להירשם",
}
MAX_PENDING = 50                 # לא יותר מזה חשבונות שמחכים לאישור, נגד הצפה
SIGNUPS_PER_IP_PER_HOUR = 5
_signups_by_ip = {}


def _users():
    return engines.load_json(engines.USERS_FILE, {})


def signup_mode():
    mode = engines.load_json(SETTINGS_FILE, {}).get("signup", "approval")
    return mode if mode in SIGNUP_MODES else "approval"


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
    # בכל בקשה בודקים שוב: חשבון שנחסם או נמחק יוצא מיד
    if engines.user_status(_users().get(user)) != "active":
        return None
    return user


def is_admin(user):
    return bool(user) and _users().get(user, {}).get("role") == "admin"


def csrf_token(user):
    return _sign(f"csrf|{user}")[:32]


# ------------------------------------------------------------------
# האפליקציה
# ------------------------------------------------------------------
api = FastAPI(title="DigiCraft Studio", docs_url=None, redoc_url=None, openapi_url=None)
api.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")
api.mount("/fonts", StaticFiles(directory=os.path.join(ROOT, "fonts")), name="fonts")


@api.middleware("http")
async def _release_after_work(request, call_next):
    response = await call_next(request)
    if request.method == "POST":
        photo.release_memory()
    return response


_WORK_LOCK = threading.Lock()         # יצירה אחת בכל פעם, כדי ששתיים יחד לא יחרגו מהזיכרון של השרת


def _in_background(handler):
    """מריץ יצירה כבדה בתהליכון נפרד. בלי זה כל האתר לא עונה עד שהיא נגמרת, ו-Render עלול לחשוב שהוא קרס."""
    @functools.wraps(handler)
    async def wrapper(request: Request, **kwargs):
        await request.form()          # את הטופס קוראים כאן, כי החיבור לדפדפן שייך ללולאה הראשית

        def work():
            with _WORK_LOCK:
                return asyncio.run(handler(request, **kwargs))
        return await run_in_threadpool(work)
    return wrapper


templates = Jinja2Templates(directory=os.path.join(ROOT, "templates"))
templates.env.globals.update(categories=CATEGORIES, simplify_levels=SIMPLIFY_LEVELS)


def _page(request, name, **ctx):
    ctx.setdefault("user", current_user(request))
    ctx["admin"] = is_admin(ctx["user"])
    if ctx["user"]:
        ctx.setdefault("csrf", csrf_token(ctx["user"]))
        ctx["mail_ready"] = mailer.configured()
        ctx["my_email"] = _users().get(ctx["user"], {}).get("email", "")
    if ctx["admin"]:
        ctx["pending_count"] = sum(1 for u in _users().values() if engines.user_status(u) == "pending")
    if name == "wordgrid.html":
        ctx.setdefault("word_tools", _tools_in("words"))
        ctx.setdefault("max_chars", wordgrid.MAX_CHARS)
    return templates.TemplateResponse(request, name, ctx)


def _need_login(request):
    if current_user(request) is None:
        return RedirectResponse(f"/login?next={request.url.path}", status_code=303)
    return None


def _password_missing():
    """אם בשרת לא הוגדרה ADMIN_PASSWORD, הסיסמה היא זמנית ומופיעה רק ביומן של Render."""
    return not os.environ.get("ADMIN_PASSWORD", "").strip()


def _login_page(request, next="/", error=None, info=None):
    return _page(request, "login.html", next=next, error=error, info=info,
                 no_password=_password_missing(), signup=signup_mode() != "closed")


@api.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/"):
    return _login_page(request, next)


@api.post("/login")
def login_submit(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/")):
    name = (username or "").strip().lower()
    if not engines._login_locked(name):
        ud = _users().get(name)
        status = engines.user_status(ud)
        if status in ("pending", "blocked") and engines.verify_password((password or "").strip(), ud.get("password")):
            msg = ("החשבון נוצר ומחכה לאישור. אפשר יהיה להיכנס אחרי שיאושר." if status == "pending"
                   else "החשבון הזה לא פעיל. לשאלות אפשר לפנות למנהלת האתר.")
            return _login_page(request, next, info=msg)
    user, _badge, _msg = engines.handle_login(username, password)
    if user == "guest" or engines.user_status(_users().get(user)) != "active":
        locked = engines._login_locked(name)
        error = "יותר מדי ניסיונות. נסו שוב בעוד 15 דקות." if locked else "שם משתמש או סיסמה שגויים."
        return _login_page(request, next, error=error)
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


def _client_ip(request):
    return request.client.host if request.client else "?"


def _signup_allowed_from(ip):
    now = time.time()
    recent = [t for t in _signups_by_ip.get(ip, []) if now - t < 3600]
    _signups_by_ip[ip] = recent
    return len(recent) < SIGNUPS_PER_IP_PER_HOUR


@api.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    if current_user(request):
        return RedirectResponse("/", status_code=303)
    return _page(request, "register.html", mode=signup_mode(), error=None, done=None, form={})


@api.post("/register", response_class=HTMLResponse)
def register_submit(request: Request, username: str = Form(""), email: str = Form(""),
                    password: str = Form(""), password2: str = Form(""), website: str = Form("")):
    mode = signup_mode()
    form = {"username": username[:30], "email": email[:120]}

    def fail(msg):
        return _page(request, "register.html", mode=mode, error=msg, done=None, form=form)

    if mode == "closed":
        return fail("ההרשמה סגורה כרגע.")
    if website:  # שדה נסתר שרק רובוטים ממלאים
        return _page(request, "register.html", mode=mode, error=None, done="pending", form={})
    if password != password2:
        return fail("שתי הסיסמאות לא זהות.")
    ip = _client_ip(request)
    if not _signup_allowed_from(ip):
        return fail("יותר מדי הרשמות מהחיבור הזה. נסו שוב בעוד שעה.")
    status = "active" if mode == "open" else "pending"
    if status == "pending" and sum(1 for u in _users().values() if engines.user_status(u) == "pending") >= MAX_PENDING:
        return fail("יש כרגע יותר מדי בקשות שממתינות לאישור. נסו שוב מאוחר יותר.")
    user, err = engines.register_user(username, email, password, status=status)
    if err:
        return fail(err)
    _signups_by_ip.setdefault(ip, []).append(time.time())
    if status == "active":
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(SESSION_COOKIE, make_session(user), max_age=SESSION_TTL, httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
        return resp
    return _page(request, "register.html", mode=mode, error=None, done="pending", form={})


def _need_admin(request):
    user = current_user(request)
    if user is None:
        return None, RedirectResponse("/login?next=/admin", status_code=303)
    if not is_admin(user):
        return None, _page(request, "404.html")
    return user, None


@api.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, msg: str = ""):
    admin, r = _need_admin(request)
    if r:
        return r
    users = _users()
    stats = engines.load_json(engines.STATS_FILE, {})
    rows = []
    for name, ud in users.items():
        rows.append({"name": name, "email": ud.get("email", ""), "admin": ud.get("role") == "admin",
                     "status": engines.user_status(ud), "created": ud.get("created_at", ""),
                     "last_login": ud.get("last_login", ""), "creations": ud.get("creations_count", 0),
                     "downloads": ud.get("downloads", 0), "emails": ud.get("emails", 0)})
    order = {"pending": 0, "active": 1, "blocked": 2}
    rows.sort(key=lambda r: (not r["admin"], order.get(r["status"], 3), r["name"]))
    totals = {"users": sum(1 for r in rows if r["status"] == "active"),
              "pending": sum(1 for r in rows if r["status"] == "pending"),
              "logins": stats.get("total_logins", 0), "generations": stats.get("total_generations", 0),
              "downloads": stats.get("total_downloads", 0), "emails": stats.get("total_emails", 0)}
    events = [e for e in stats.get("recent_events", []) if isinstance(e, dict)][:15]
    return _page(request, "admin.html", rows=rows, totals=totals, events=events, mode=signup_mode(),
                 modes=SIGNUP_MODES, msg=msg)


ADMIN_ACTIONS = {"approve": "אושר/ה", "block": "נחסם/ה", "unblock": "הוחזר/ה לפעילות", "delete": "נמחק/ה"}


@api.post("/admin/user")
def admin_user_action(request: Request, name: str = Form(""), action: str = Form(""), csrf: str = Form("")):
    admin, r = _need_admin(request)
    if r:
        return r
    if not hmac.compare_digest(csrf, csrf_token(admin)) or action not in ADMIN_ACTIONS:
        return RedirectResponse("/admin", status_code=303)
    users = _users()
    ud = users.get(name)
    if not ud or ud.get("role") == "admin":
        return RedirectResponse("/admin", status_code=303)
    if action == "delete":
        users.pop(name)
    else:
        ud["status"] = "blocked" if action == "block" else "active"
    engines.save_json(engines.USERS_FILE, users)
    engines.log_event(f"מנהלת: {name} {ADMIN_ACTIONS[action]}")
    return RedirectResponse("/admin?msg=" + quote(f"{name} {ADMIN_ACTIONS[action]}"), status_code=303)


@api.post("/admin/signup")
def admin_signup_mode(request: Request, mode: str = Form(""), csrf: str = Form("")):
    admin, r = _need_admin(request)
    if r:
        return r
    if hmac.compare_digest(csrf, csrf_token(admin)) and mode in SIGNUP_MODES:
        settings = engines.load_json(SETTINGS_FILE, {})
        settings["signup"] = mode
        engines.save_json(SETTINGS_FILE, settings)
        engines.log_event(f"מנהלת: מצב הרשמה שונה ל-{mode}")
        return RedirectResponse("/admin?msg=" + quote("מצב ההרשמה נשמר"), status_code=303)
    return RedirectResponse("/admin", status_code=303)


def _tools_in(cat):
    return [t for t in CATALOG.values() if t["category"] == cat]


@api.get("/", response_class=HTMLResponse)
def home(request: Request):
    if (r := _need_login(request)):
        return r
    counts = {c["slug"]: len(_tools_in(c["slug"])) for c in CATEGORIES}
    return _page(request, "home.html", counts=counts)


@api.get("/room/{cat}", response_class=HTMLResponse)
def room(request: Request, cat: str):
    if (r := _need_login(request)):
        return r
    c = CATEGORY_BY_SLUG.get(cat)
    if not c:
        return _page(request, "404.html")
    return _page(request, "room.html", room=c, tools=_tools_in(cat))


@api.get("/tool/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    if (r := _need_login(request)):
        return r
    tool = CATALOG.get(slug)
    if not tool:
        return _page(request, "404.html")
    values = {}
    if tool.get("handler") == "palette":
        # מגיעים מחדר הפלטות עם ?codes=: הקודים כבר בשדה
        codes = palette.parse_codes(request.query_params.get("codes", ""))[:palette.MAX_COLORS]
        if codes:
            values["codes"] = " ".join(codes)
    return _page(request, tool.get("template", "tool.html"), tool=tool, values=values, result=None, error=None,
                 **_extra_ctx(tool))


def _extra_ctx(tool):
    if tool.get("handler") == "typewriter":
        return {"tw": typewriter.client_config()}
    if tool.get("handler") == "palette_studio":
        return {"studio_tools": [t for t in _tools_in("colors") if t.get("handler") == "palette_studio"]}
    if tool.get("handler") == "weaving":
        return {"weave_tools": _tools_in("weave")}
    return {}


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


def _level(raw):
    return raw if raw in simplify.LEVELS else "none"


def _simplify_outputs(files, level):
    """יוצר גרסה מפושטת לכל SVG שנוצר. מחזיר הורדות נוספות ומספרים של לפני/אחרי."""
    extra, report = [], []
    if level == "none":
        return extra, report
    for f in files:
        if not f.endswith(".svg") or f.endswith("_simple.svg"):
            continue
        dst = f[:-4] + "_simple.svg"
        try:
            before, after = simplify.simplify_file(f, dst, level)
        except Exception as ex:
            print(f"[DigiCraft] simplify failed for {f}: {ex!r}")
            continue
        extra.append({"name": os.path.basename(dst), "kind": "SVG מפושט"})
        report.append({"before": before, "after": after})
    return extra, report


async def _read_svg_upload(upload):
    """מחזיר (טקסט, None) או (None, הודעת שגיאה)."""
    if upload is None or not upload.filename:
        return None, "צריך להעלות קובץ SVG."
    if os.path.splitext(upload.filename)[1].lower() != ".svg":
        return None, "הכלי הזה מקבל רק קובצי SVG."
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return None, "הקובץ גדול מדי (עד 15MB)."
    try:
        text = svg_read.decode(data)
    except UnicodeDecodeError:
        return None, "לא הצלחתי לקרוא את הקובץ. ודאי שזה SVG רגיל."
    if not re.search(r"<(\w+:)?svg\b", text):
        return None, "זה לא נראה כמו קובץ SVG."
    return text, None


def _preview_svg(svg_text, png):
    """PNG על רקע לבן. resvg לא מקבל גדלים במ"מ, אז מורידים אותם לתצוגה בלבד."""
    svg_text = re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*mm"', r"\1", svg_text, count=1)
    svg_text = re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*mm"', r"\1", svg_text, count=1)
    try:
        engines.render_svg_to_png(svg_text, png, target_max_dim=1400, background="#ffffff")
        return png if os.path.isfile(png) else None
    except Exception as ex:
        print(f"[DigiCraft] preview failed: {ex!r}")
        return None


# עבודות "SVG להדפסת תלת־ממד" רצות ברקע: קובץ גדול יכול לקחת כמה דקות בשרת קטן,
# ובלי זה הדפדפן נשאר תקוע על "יוצר…" בלי לדעת מה קורה (והשרת כולו לא עונה בינתיים).
JOBS = {}
TO_STL_SLUG = "to-stl"            # הכלי שעובד גם עם תמונות (אם הוא קיים באתר)
_JOB_LOCK = threading.Lock()          # עבודה כבדה אחת בכל פעם, כדי לא לחרוג מהזיכרון של השרת
JOB_LIMIT_SECONDS = int(os.environ.get("JOB_LIMIT_SECONDS", 20 * 60))


def _clean_jobs():
    now = time.time()
    for jid in [j for j, v in JOBS.items() if now - v["started"] > 3 * 3600]:
        JOBS.pop(jid, None)


def _print3d_job(job, tool, values, text, user):
    def progress(msg):
        job["stage"] = msg
        if time.time() - job["started"] > JOB_LIMIT_SECONDS:
            raise TimeoutError("too slow")

    job["stage"] = "ממתינה שהעבודה הקודמת תסתיים"
    with _JOB_LOCK:
        try:
            job["started"] = time.time()
            mode = values.get("mode") if values.get("mode") in ("lines", "stack") else "lines"
            nums = {k: float(v) for k, v in values.items() if k != "mode"}
            out = print3d_prep.prepare(text, progress=progress, mode=mode, **nums)
            job["stage"] = "שומרת את הקבצים"
            os.makedirs(engines.HISTORY_DIR, exist_ok=True)
            stem = os.path.join(engines.HISTORY_DIR, f"print3d_layers_{int(time.time() * 1000)}")
            svg_path, stl_path, zip_path = stem + ".svg", stem + ".stl", stem + "_stl.zip"
            with open(svg_path, "w", encoding="utf-8") as fh:
                fh.write(out["svg"])
            with open(stl_path, "wb") as fh:
                fh.write(out["stl"])
            with open(zip_path, "wb") as fh:
                fh.write(out["stl_zip"])
            job["stage"] = "מכינה תצוגה מקדימה"
            png = _preview_svg(out["svg"], stem + ".png")
            engines.save_to_history(user, "SVG להדפסת תלת־ממד", svg_path=svg_path, png_path=png, stl_path=stl_path)
            first = (f"{out['layers']} שכבות, אחת לכל צבע לפי סדר הציור: מה שצויר מאוחר יותר גבוה יותר, וצורות לבנות הן חורים."
                     if mode == "stack" else
                     f"{out['shapes']} צורות חולקו ל-{out['layers']} שכבות. בתוך כל שכבה אין חיתוכים, והרווח בין צורות הוא לפחות {values['gap_mm']} מ\"מ.")
            notes = [
                first,
                f"גודל: {out['width']} × {out['height']} מ\"מ, גובה מקסימלי {out['max_height']} מ\"מ.",
                "ב-ZIP יש STL נפרד לכל שכבה ולבסיס, באותן קואורדינטות. ב-Bambu Studio: לייבא את כולם יחד ולענות Yes לשאלה אם לטעון כאובייקט אחד עם כמה חלקים, וכך כל שכבה נשארת חלק נפרד שאפשר לערוך.",
            ]
            if out["thickened"]:
                notes.append(f"{out['thickened']} צורות היו דקות מ-{values['min_line_mm']} מ\"מ ועובו.")
            if mode == "lines" and out["layers"] > 8 and out.get("fill_colors", 0) >= 4:
                notes.append("הרבה שכבות. אם הציור בנוי משכבות צבע אחת מעל השנייה (כמו צל או עומק), נסי את האפשרות 'שכבות צבע מוערמות'.")
            if out["skipped"]:
                notes.append(f"{out['skipped']} צורות פגומות בקובץ דולגו.")
            job["result"] = {
                "png": os.path.basename(png) if png else None,
                "downloads": [{"name": os.path.basename(zip_path), "kind": "STL לכל שכבה (ZIP)"},
                              {"name": os.path.basename(stl_path), "kind": "STL אחד של הכול"},
                              {"name": os.path.basename(svg_path), "kind": "SVG בשכבות"}],
                "simplified": [], "notes": notes,
                "seconds": round(time.time() - job["started"], 1),
            }
            job["status"] = "done"
        except ValueError:
            job["error"] = svg_read.why_empty(text)
            if TO_STL_SLUG in CATALOG and svg_read.elements(text)[1]["image"]:
                job["error"] += f" או להעלות את אותו קובץ לכלי '{CATALOG[TO_STL_SLUG]['title']}', שיודע לעבוד גם עם תמונות."
            job["status"] = "error"
        except TimeoutError:
            job["error"] = (f"הקובץ כבד מדי לשרת (עבר יותר מ-{JOB_LIMIT_SECONDS // 60} דקות). "
                            "נסי קודם 'פישוט SVG' בחדר כלי העזר, או רוחב קטן יותר, ואז שוב.")
            job["status"] = "error"
        except Exception as ex:
            import traceback
            traceback.print_exc()
            # פרט טכני קצר, כדי שצילום מסך של השגיאה יספיק לאבחון
            job["error"] = f"משהו השתבש בהכנה. נסי קובץ אחר או הגדרות אחרות. (פרט טכני: {type(ex).__name__}: {str(ex)[:120]})"
            job["status"] = "error"
        finally:
            job.pop("text", None)
            text = out = None
            photo.release_memory()


async def _run_print3d(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    text, err = await _read_svg_upload(upload)
    if err:
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=err)
    _clean_jobs()
    jid = secrets.token_urlsafe(12)
    user = current_user(request)
    job = {"status": "running", "stage": "מתחילה", "started": time.time(), "slug": tool["slug"],
           "values": values, "user": user, "file": os.path.basename(upload.filename or "")[:80]}
    JOBS[jid] = job
    threading.Thread(target=_print3d_job, args=(job, tool, values, text, user), daemon=True).start()
    return RedirectResponse(f"/job/{jid}?tool={tool['slug']}", status_code=303)


def _stl_notes(out, values):
    mode, notes = values["mode"], []
    notes.append(f"גודל: \u2066{out['width']} × {out['depth']} × {out['height']}\u2069 מ\"מ (רוחב, עומק, גובה). הגוף סגור ומוכן להדפסה.")
    if max(out["width"], out["depth"]) > 256:
        notes.append("זה גדול ממשטח ההדפסה של ה-A1 (256 × 256 מ\"מ). הקטיני את הרוחב.")
    if len(out["levels"]) > 1:
        notes.append("גובה המדרגות, מהנמוכה לגבוהה: " + ", ".join(f"\u2066{c}\u2069 עד {z:.1f} מ\"מ" for z, c in out["levels"]) +
                     ". להדפסה בכמה צבעים: ב-Bambu Studio מוסיפים החלפת פילמנט בגבהים האלה.")
    elif mode == "levels":
        notes.append("מצאתי בציור רק צבע אחד, אז יצאה מדרגה אחת.")
    if out["pieces"] and out["pieces"] > 1:
        notes.append(f"הגוף מורכב מ-{out['pieces']} חלקים נפרדים שלא מחוברים זה לזה. "
                     "כדי שיצא חלק אחד, בחרי לוח בסיס מלבני.")
    if out["thin"] > 0.03:
        notes.append(f"כ-{max(1, round(out['thin'] * 100))}% מהשטח הוא קווים דקים מ-0.4 מ\"מ, שהפיה כנראה תדלג עליהם. "
                     "אפשר להגדיל את הרוחב, או להוסיף עיבוי קווים בהגדרות המתקדמות.")
    if mode == "relief" and values["plate"] == "none":
        notes.append(f"מתחת לתבליט יש שכבה של {values['plate_mm']} מ\"מ בצורת הציור, כדי שהוא לא יהיה דק מדי.")
    return notes


def _to_stl_job(job, tool, values, tmpdir, path, user):
    def progress(msg):
        job["stage"] = msg
        if time.time() - job["started"] > JOB_LIMIT_SECONDS:
            raise TimeoutError("too slow")

    job["stage"] = "ממתינה שהעבודה הקודמת תסתיים"
    with _JOB_LOCK:
        try:
            job["started"] = time.time()
            progress("קוראת את הקובץ")
            os.makedirs(engines.HISTORY_DIR, exist_ok=True)
            stem = os.path.join(engines.HISTORY_DIR, f"to_stl_{int(time.time() * 1000)}")
            opts = dict(values, sensitivity=values["sensitivity"] / 100)
            out = stl_maker.make(stl_maker.open_input(path), preview_path=stem + ".png", progress=progress, **opts)
            with open(stem + ".stl", "wb") as fh:
                fh.write(out.pop("stl"))
            engines.save_to_history(user, tool["title"], png_path=stem + ".png", stl_path=stem + ".stl")
            job["result"] = {
                "png": os.path.basename(stem + ".png"),
                "downloads": [{"name": os.path.basename(stem + ".stl"), "kind": "STL"}],
                "simplified": [], "notes": _stl_notes(out, values),
                "seconds": round(time.time() - job["started"], 1),
            }
            job["status"] = "done"
        except TimeoutError:
            job["error"] = "הקובץ כבד מדי לשרת. נסי ציור פשוט יותר."
            job["status"] = "error"
        except ValueError as ex:
            known = (stl_maker.EMPTY, stl_maker.BAD_SVG, stl_maker.TOO_BUSY, photo.TOO_BIG)
            if str(ex) not in known:
                print(f"[DigiCraft] to-stl failed: {ex!r}")
            job["error"] = str(ex) if str(ex) in known else "משהו השתבש ביצירה. נסי קובץ אחר או הגדרות אחרות."
            job["status"] = "error"
        except Exception as ex:
            import traceback
            traceback.print_exc()
            job["error"] = ("לא הצלחתי ליצור STL מהקובץ. נסי קובץ אחר או הגדרות אחרות. "
                            f"(פרט טכני: {type(ex).__name__}: {str(ex)[:120]})")
            job["status"] = "error"
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
            out = None
            photo.release_memory()


async def _run_to_stl(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    tmpdir = tempfile.mkdtemp(prefix="dc_stl_")
    path, err = await _save_upload(upload, SAND_IMAGE_EXT, tmpdir)
    if err:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=err)
    _clean_jobs()
    jid = secrets.token_urlsafe(12)
    user = current_user(request)
    job = {"status": "running", "stage": "מתחילה", "started": time.time(), "slug": tool["slug"],
           "values": values, "user": user, "file": os.path.basename(upload.filename or "")[:80]}
    JOBS[jid] = job
    threading.Thread(target=_to_stl_job, args=(job, tool, values, tmpdir, path, user), daemon=True).start()
    return RedirectResponse(f"/job/{jid}?tool={tool['slug']}", status_code=303)


@api.get("/job/{jid}", response_class=HTMLResponse)
def job_status(request: Request, jid: str, tool: str = ""):
    if (r := _need_login(request)):
        return r
    job = JOBS.get(jid)
    if not job or job["user"] != current_user(request):
        lost = CATALOG.get(tool)
        if not lost or lost.get("template"):
            lost = CATALOG[PRINT3D_SLUG]
        return _page(request, "tool.html", tool=lost, values={}, result=None,
                     error="לא מצאתי את העבודה הזאת. אולי השרת הופעל מחדש באמצע. נסי להעלות שוב.")
    tool = CATALOG[job["slug"]]
    if job["status"] == "done":
        return _page(request, "tool.html", tool=tool, values=job["values"], result=job["result"], error=None)
    if job["status"] == "error":
        return _page(request, "tool.html", tool=tool, values=job["values"], result=None, error=job["error"])
    elapsed = int(time.time() - job["started"])
    return _page(request, "tool.html", tool=tool, values=job["values"], result=None, error=None,
                 job={"stage": job["stage"], "elapsed": f"{elapsed // 60}:{elapsed % 60:02d}", "file": job["file"]})


async def _run_svg_simplify(request, tool, upload, form):
    level = _level(form.get("simplify"))
    if level == "none":
        level = "medium"
    values = {"simplify": level}

    def fail(msg):
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=msg)

    text, err = await _read_svg_upload(upload)
    if err:
        return fail(err)

    started = time.time()
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"svg_simplify_{int(time.time() * 1000)}")
    src, png = stem + ".svg", stem + ".png"
    with open(src, "w", encoding="utf-8") as fh:
        fh.write(text)
    extra, report = _simplify_outputs([src], level)
    if not extra:
        return fail("משהו השתבש בפישוט. נסי רמה אחרת.")
    simple = os.path.join(engines.HISTORY_DIR, extra[0]["name"])
    # רקע לבן: בקובץ שהגיע מבחוץ הקווים לרוב שחורים
    png = _preview_svg(open(simple, encoding="utf-8").read(), png)
    engines.save_to_history(current_user(request), "פישוט SVG", svg_path=src,
                            png_path=png if png and os.path.isfile(png) else None)
    result = {
        "png": os.path.basename(png) if png and os.path.isfile(png) else None,
        "downloads": extra + [{"name": os.path.basename(src), "kind": "SVG מקורי"}],
        "simplified": report,
        "seconds": round(time.time() - started, 1),
    }
    return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)


async def _save_upload(upload, allowed, tmpdir):
    """שומר קובץ שהועלה. מחזיר (נתיב, None) או (None, הודעת שגיאה)."""
    if upload is None or not upload.filename:
        return None, "צריך להעלות קובץ."
    ext = os.path.splitext(upload.filename)[1].lower()
    if ext not in allowed:
        return None, "סוג הקובץ הזה לא נתמך כאן."
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return None, "הקובץ גדול מדי (עד 15MB)."
    path = os.path.join(tmpdir, "upload" + ext)
    with open(path, "wb") as fh:
        fh.write(data)
    if photo.too_big(path):
        return None, photo.TOO_BIG
    return path, None


def _emb_result(request, tool, values, pat, title, started, notes):
    """שומר את כל הפורמטים ותצוגה, ובונה את דף התוצאה."""
    st = embroidery.pattern_stats(pat)
    if st["stitches"] == 0:
        return _page(request, "tool.html", tool=tool, values=values, result=None,
                     error="לא נוצרו תפרים. נסי ציור עם צורות גדולות יותר או רוחב גדול יותר.")
    if st["stitches"] > embroidery.MAX_STITCHES:
        return _page(request, "tool.html", tool=tool, values=values, result=None,
                     error=f"יצאו {st['stitches']:,} תפרים, יותר מדי לרקמה אחת. הקטיני את הרוחב או הגדילי את המרווח בין השורות.")
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"embroidery_{int(time.time() * 1000)}")
    png = embroidery.render_preview(pat, stem + ".png")
    files, zpath = embroidery.export_all(pat, stem, gcode={
        "z_per_stitch": float(values.get("z_per_stitch", 10)),
        "flip_x": bool(values.get("flip_x")), "flip_y": bool(values.get("flip_y"))})
    engines.save_to_history(current_user(request), title, png_path=png)
    hw, hh = embroidery.HOOPS.get(values.get("hoop"), (100, 150))
    fits = (st["width"] <= hw and st["height"] <= hh) or (st["width"] <= hh and st["height"] <= hw)
    head = [
        f"גודל: {st['width']} × {st['height']} מ\"מ · {st['stitches']:,} תפרים · {st['colors']} צבעי חוט · כ-{st['minutes']} דקות תפירה.",
        (f"נכנס בחישוק {hw} × {hh} מ\"מ." + (" ל-bernette b70: בקובץ ה-ZIP הקובץ נקרא design.exp, שם קצר למקרה שהמכונה לא קוראת שמות ארוכים." if str(values.get("hoop", "")).startswith("b70") else "") if fits else
         f"לא נכנס בחישוק {hw} × {hh} מ\"מ. הקטיני את הרוחב או בחרי חישוק גדול יותר."),
    ]
    if st["longest"] > 7:
        head.append(f"התפר הארוך ביותר {st['longest']} מ\"מ. תפרים ארוכים מ-7 מ\"מ רופפים ונתפסים.")
    labels = dict(embroidery.FORMATS)
    downloads = [{"name": os.path.basename(files["gcode"]), "kind": "G-code (GRBL)"},
                 {"name": os.path.basename(zpath), "kind": "כל הפורמטים (ZIP)"}]
    downloads += [{"name": os.path.basename(p), "kind": labels[ext].split(" ")[0]} for ext, p in files.items()
                  if ext != "gcode"]
    result = {
        "png": os.path.basename(png) if png else None, "downloads": downloads, "simplified": [],
        "notes": head + notes, "seconds": round(time.time() - started, 1), "warn": not fits,
    }
    return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)


EMB_TIPS = [
    "G-code (למכונה עם GRBL): לפני ההתחלה, המחט למעלה ומעל מרכז החישוק. בכל החלפת צבע המכונה עוצרת (M0) עד שלוחצים המשך. את תנועת ה-Z לכל תפר ואת ההיפוכים משנים בהגדרות המתקדמות.",
    "ב-Embrilliance: File ← Open ולבחור את הקובץ (PES או DST הכי נפוצים). משם אפשר לשנות צבעים, להוסיף אותיות ולשמור בפורמט של המכונה.",
    "DST לא שומר צבעים, רק החלפות חוט. אם הצבעים חשובים, לפתוח PES, EXP, JEF או VP3.",
    "הערכים הם נקודות התחלה מקובלות. תמיד לתפור דוגמה על שארית מאותו בד, עם מייצב (סטביליזר).",
]


async def _run_embroidery(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}

    def fail(msg):
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=msg)

    tmpdir = tempfile.mkdtemp(prefix="dc_emb_")
    try:
        path, err = await _save_upload(upload, {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}, tmpdir)
        if err:
            return fail(err)
        started = time.time()
        common = dict(width_mm=float(values["width_mm"]), angle=float(values["angle"]),
                      density=float(values["density"]), stitch_len=float(values["stitch_len"]),
                      outline=bool(values["outline"]))
        notes = []
        try:
            if path.endswith(".svg"):
                with open(path, "rb") as fh:
                    text = svg_read.decode(fh.read())
                if not re.search(r"<(\w+:)?svg\b", text):
                    return fail("זה לא נראה כמו קובץ SVG.")
                pat, info = embroidery.from_svg(text, **common)
                notes.append("כל צבע בציור הוא חוט נפרד. צורה ממולאת ← מילוי, קו דק ← תפר ריצה, קו עבה ← סאטן.")
                if info["skipped"]:
                    notes.append(f"{info['skipped']} צורות פגומות בקובץ דולגו.")
            else:
                pat, info = embroidery.from_image(path, n_colors=int(values["n_colors"]),
                                                  skip_background=bool(values["skip_background"]), **common)
                notes.append("התמונה צומצמה למעט צבעים, וכל צבע ממולא. לתוצאה נקייה יותר, עדיף SVG.")
        except ValueError:
            return fail(svg_read.why_empty(text) if path.endswith(".svg") else "לא מצאתי בתמונה צורות לרקמה.")
        except Exception as ex:
            import traceback
            traceback.print_exc()
            return fail(f"משהו השתבש ביצירה. נסי קובץ אחר או הגדרות אחרות. (פרט טכני: {type(ex).__name__}: {str(ex)[:120]})")
        return _emb_result(request, tool, values, pat, "קובץ רקמה", started, notes + EMB_TIPS)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


async def _run_emb_convert(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    tmpdir = tempfile.mkdtemp(prefix="dc_embc_")
    try:
        path, err = await _save_upload(upload, embroidery.READ_EXT, tmpdir)
        if err:
            if upload is not None and (upload.filename or "").lower().endswith(".be"):
                err = "קובץ BE הוא הפורמט הפנימי של Embrilliance. ב-Embrilliance: File ← Save Stitch File as… ולשמור כ-PES או DST, ואז להעלות."
            return _page(request, "tool.html", tool=tool, values=values, result=None, error=err)
        started = time.time()
        try:
            pat = embroidery.read_file(path)
        except Exception:
            return _page(request, "tool.html", tool=tool, values=values, result=None,
                         error="לא הצלחתי לקרוא את הקובץ. ודאי שזה קובץ רקמה תקין.")
        return _emb_result(request, tool, values, pat, "בדיקת קובץ רקמה", started, EMB_TIPS[:3])
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


FLAT_TIPS = [
    "צילום טוב: מלמעלה בדיוק (לא בזווית), הבגד מיושר ושטוח, כל החפץ בתוך התמונה, ורקע חלק בצבע שונה ממנו (בגד כהה על סדין לבן, בגד בהיר על רצפה כהה).",
    "צבעי הקבצים: שחור = קו מתאר (חיתוך), כחול = קווים פנימיים (חריטה או סימון), אדום = תוספת תפר, אפור מקווקו = קו אמצע או קפל. כל אחד בשכבה נפרדת ב-SVG וב-DXF.",
    "להדפסה בגודל אמיתי: לפתוח את ה-SVG ב-Inkscape או Illustrator ולהדפיס ב-100% (לא \"התאמה לדף\"). ב-LightBurn: ייבוא של SVG או DXF שומר את המידות.",
    "לרקמה: את ה-SVG אפשר להעלות לכלי \"קובץ רקמה מציור\" בחדר הזה, והקווים יהפכו לתפר ריצה.",
]


async def _run_flat_sketch(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}

    def fail(msg):
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=msg)

    raw = str(values.get("width_cm") or "").strip().replace(",", ".")
    width_cm = 0.0
    if raw:
        try:
            width_cm = float(re.sub(r"[^0-9.]", "", raw) or "x")
        except ValueError:
            return fail("את הרוחב צריך לכתוב כמספר בס\"מ, למשל 52 או 48.5.")
        if not 1 <= width_cm <= 300:
            return fail("הרוחב צריך להיות בין 1 ל-300 ס\"מ.")
    tmpdir = tempfile.mkdtemp(prefix="dc_flat_")
    try:
        path, err = await _save_upload(upload, {".png", ".jpg", ".jpeg", ".webp", ".bmp"}, tmpdir)
        if err:
            return fail(err)
        started = time.time()
        try:
            out = flat_sketch.build(path, width_mm=width_cm * 10, symmetry=values["symmetry"],
                                    detail=values["detail"], smooth=values["smooth"],
                                    seam_mm=float(values["seam_mm"]), half=bool(values["half"]))
        except ValueError:
            return fail("לא הצלחתי להפריד את החפץ מהרקע. נסי צילום על רקע חלק בצבע שונה מהחפץ, מלמעלה, שהחפץ כולו בתוך התמונה.")
        except Exception as ex:
            import traceback
            traceback.print_exc()
            return fail(f"משהו השתבש. נסי צילום אחר. (פרט טכני: {type(ex).__name__}: {str(ex)[:120]})")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"flat_sketch_{int(time.time() * 1000)}")
    svg_path, dxf_path = stem + ".svg", stem + ".dxf"
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(out["svg"])
    with open(dxf_path, "w", encoding="ascii") as fh:
        fh.write(out["dxf"])
    png = _preview_svg(out["svg"], stem + ".png")
    engines.save_to_history(current_user(request), "מצילום לשרטוט קווי", svg_path=svg_path, png_path=png)
    downloads = [{"name": os.path.basename(svg_path), "kind": "SVG בשכבות"},
                 {"name": os.path.basename(dxf_path), "kind": "DXF"}]
    if png:
        downloads.append({"name": os.path.basename(png), "kind": "PNG"})
    if out["real_size"]:
        size = f"גודל החפץ: {round(out['width'] / 10, 1):g} × {round(out['height'] / 10, 1):g} ס\"מ (הגובה חושב מהרוחב שכתבת)."
    else:
        size = (f"לא כתבת רוחב אמיתי, אז השרטוט יצא ברוחב {round(out['width'] / 10, 1):g} ס\"מ סתם. "
                "לגזרה או לחיתוך: למדוד את החפץ בסרגל, לכתוב את הרוחב ולהריץ שוב.")
    notes = [size, f"{out['lines']} קווים פנימיים."]
    if out["half"]:
        notes.append(f"חצי גזרה: רוחב החלק {round(out['piece_width'] / 10, 1):g} ס\"מ. מניחים את הקו המקווקו (FOLD) על קפל הבד וגוזרים את שתי השכבות יחד.")
    elif out["symmetry"] != "none":
        notes.append("השרטוט סימטרי: הצד שבחרת שוקף לצד השני סביב קו האמצע.")
    if out["seam_mm"]:
        notes.append(f"הקו האדום הוא קו הגזירה עם {out['seam_mm']:g} מ\"מ תוספת תפר, והקו השחור הוא קו התפירה.")
    if not out["real_size"] and (out["seam_mm"] or out["half"]):
        notes.append("שימי לב: תוספת התפר נמדדה לפי הגודל המשוער, ולא תהיה נכונה עד שתכתבי רוחב אמיתי.")
    result = {"png": os.path.basename(png) if png else None, "downloads": downloads, "simplified": [],
              "notes": notes + FLAT_TIPS, "seconds": round(time.time() - started, 1)}
    return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)


async def _run_palette(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}

    def fail(msg):
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=msg)

    started = time.time()
    codes = palette.parse_codes(values["codes"])
    if upload is not None and upload.filename:
        tmpdir = tempfile.mkdtemp(prefix="dc_pal_")
        try:
            path, err = await _save_upload(upload, {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}, tmpdir)
            if err:
                return fail(err)
            try:
                colors = palette.from_image(path, int(values["n_colors"]))
            except Exception:
                return fail("לא הצלחתי לקרוא את התמונה. נסי PNG או JPG אחר.")
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        source = "תמונה"
        # קודים שהוקלדו בנוסף לתמונה מצטרפים בסוף
        colors += [(h, None) for h in codes if h not in [c[0] for c in colors]]
    elif codes:
        colors, source = [(h, None) for h in codes], "קודים"
    else:
        return fail("צריך להעלות תמונה או להקליד לפחות קוד צבע אחד (למשל #B0173A).")

    rows = palette.match(colors[:palette.MAX_COLORS], values["filament"])
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"palette_{int(time.time() * 1000)}")
    files = palette.export(rows, stem, title="DigiCraft palette")
    engines.save_to_history(current_user(request), "פלטת צבעים", png_path=files["png"])
    kinds = [("ase", "ASE (Illustrator, Photoshop, Affinity)"), ("gpl", "GPL (Inkscape, GIMP, Krita)"),
             ("swatches", "Procreate"), ("png", "דף דוגמיות PNG"), ("json", "JSON")]
    downloads = [{"name": os.path.basename(files[k]), "kind": label} for k, label in kinds]
    notes = []
    for i, r in enumerate(rows, 1):
        d, b = r["dmc"], r["bambu"]
        share = f" ({r['share']:g}% מהתמונה)" if r["share"] is not None else ""
        # \u2066…\u2069: קטע באנגלית בתוך שורה בעברית, כדי שהסימנים לא יקפצו לצד הלא נכון
        notes.append(f"{i}. \u2066{r['hex']}\u2069{share} · חוט DMC \u2066{d['code']} {d['name']}\u2069 ({d['how']}) · "
                     f"פילמנט \u2066{b['type']} {b['name']}\u2069 ({b['how']})")
    if source == "תמונה" and len(rows) < int(values["n_colors"]):
        notes.append("יצאו פחות צבעים ממה שביקשת, כי כמה גוונים היו כמעט זהים ואוחדו.")
    notes += ["\"כמעט זהה\" ו\"קרוב\" אומרים שבעין כמעט לא רואים הבדל. \"רחוק\" אומר שאין חוט או פילמנט באמת דומה, וכדאי לבחור ידנית.",
              "הצבעים על המסך הם קירוב. לפני עבודה חשובה, להשוות לכרטיס חוטים או לגליל אמיתי."]
    codes = "-".join(r["hex"].lstrip("#") for r in rows)
    links = [{"href": f"/tool/{m[0]}?codes={codes}", "label": m[2]} for m in STUDIO_MODES[:3]]
    result = {"png": os.path.basename(files["png"]), "downloads": downloads, "simplified": [], "links": links,
              "notes": notes, "seconds": round(time.time() - started, 1)}
    return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)


async def _sand_image(upload):
    """מחזיר (PIL.Image, None) או (None, הודעת שגיאה)."""
    from PIL import Image
    tmpdir = tempfile.mkdtemp(prefix="dc_sand_")
    try:
        path, err = await _save_upload(upload, SAND_IMAGE_EXT, tmpdir)
        if err:
            return None, err
        try:
            if path.endswith(".svg"):
                with open(path, encoding="utf-8-sig", errors="replace") as fh:
                    img = _svg_to_pil(fh.read())
                if img is None:
                    raise ValueError("svg")
            else:
                img = photo.open_photo(path)
            return img, None
        except Exception:
            return None, "לא הצלחתי לקרוא את התמונה. נסי PNG או JPG אחר."
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


async def _run_sand(request, tool, upload, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}

    def fail(msg):
        return _page(request, "tool.html", tool=tool, values=values, result=None, error=msg)

    started = time.time()
    img, err = await _sand_image(upload)
    if err:
        return fail(err)
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"{tool['slug'].replace('-', '_')}_{int(time.time() * 1000)}")
    downloads, notes = [], []
    try:
        if tool["handler"] == "sand_dots":
            r = sand.dots(img, n_points=values["n_points"], width_mm=values["width_mm"],
                          dot_min_mm=values["dot_min"], dot_max_mm=values["dot_max"], size_mode=values["size_mode"],
                          link_mode=values["link_mode"], invert=values["invert"], contrast=values["contrast"],
                          seed=values["seed"])
            both, only_dots, only_links = sand.dots_svgs(r, line_mm=values["line_mm"])
            svg = both
            files = [(f"{stem}.svg", both, "SVG (נקודות וקווים)"), (f"{stem}_dots.svg", only_dots, "SVG רק נקודות")]
            if only_links:
                files.append((f"{stem}_links.svg", only_links, "SVG רק קווים"))
            notes.append(f"{len(r['xy']):,} נקודות ו-{len(r['links']):,} קווים · "
                         f"\u2066{r['width']:.0f} × {r['height']:.0f}\u2069 מ\"מ")
            if r["capped"]:
                notes.append(f"הנקודות הגדולות הוקטנו ל-{r['capped']} מ\"מ כדי שלא ייגעו זו בזו. "
                             "לנקודות גדולות יותר: פחות נקודות או רוחב גדול יותר.")
            if only_links:
                notes.append("ב-LightBurn הנקודות והקווים נפתחים בשתי שכבות (שני צבעים): "
                             "נקודות במילוי (Fill) לחריטה, וקווים בקו (Line) לחריטה עדינה.")
        else:
            r = sand.drift(img, n_points=values["n_points"], width_mm=values["width_mm"],
                           angle=float(values["direction"]), position=values["position"],
                           strength=values["strength"], scatter=values["scatter"], fade=values["fade"],
                           paper=values["paper"], color_mode=values["color_mode"], dot_mm=values["dot_mm"],
                           seed=values["seed"])
            svg = sand.drift_svg(r)
            files = [(f"{stem}.svg", svg, "SVG")]
            notes.append(f"{r['count']:,} גרגרים · \u2066{r['width']:.0f} × {r['height']:.0f}\u2069 מ\"מ")
            if r["black"]:
                notes.append("ב-SVG יש מלבן שחור מאחור (השכבה paper). לחריטה בלייזר מוחקים אותו ומשאירים רק את הגרגרים.")
    except ValueError:
        return fail("לא מצאתי בתמונה אזורים לפזר עליהם נקודות. נסי תמונה עם יותר ניגוד, או סמני \"הפוך\".")
    for path, text, kind in files:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        downloads.append({"name": os.path.basename(path), "kind": kind})
    png = _preview_svg(svg, f"{stem}.png")
    if png:
        downloads.append({"name": os.path.basename(png), "kind": "PNG"})
    stl = None
    if tool["handler"] == "sand_dots" and values["make_stl"]:
        tris, st = sand.pins_mesh(r, base_mm=values["base_mm"], pin_max_mm=values["pin_max"],
                                  pin_min_mm=min(0.6, values["pin_max"]))
        stl = f"{stem}.stl"
        with open(stl, "wb") as fh:
            fh.write(sand.to_stl(tris))
        downloads.append({"name": os.path.basename(stl), "kind": "STL"})
        notes.append(f"STL: {st['pins']:,} עמודים על לוח \u2066{st['width']} × {st['depth']}\u2069 מ\"מ, "
                     f"גובה עד {st['height']} מ\"מ. עמודים דקים מ-0.8 מ\"מ הוגדלו ל-0.8, כדי שהפיה (0.4) תוכל להדפיס אותם.")
        if len(r["xy"]) > sand.MAX_STL_POINTS:
            notes.append(f"ב-STL נשארו {sand.MAX_STL_POINTS:,} הנקודות הכהות ביותר, כדי שהקובץ לא יהיה כבד מדי.")
    engines.save_to_history(current_user(request), tool["title"], svg_path=files[0][0], png_path=png, stl_path=stl)
    result = {"png": os.path.basename(png) if png else None, "downloads": downloads, "simplified": [],
              "notes": notes, "seconds": round(time.time() - started, 1)}
    return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)


# ------------------------------------------------------------------
# ספריית פלטות: כל משתמשת והפלטות השמורות שלה
# ------------------------------------------------------------------
_HEX6 = re.compile(r"#[0-9A-F]{6}")


def _lib_path():
    return os.path.join(engines.DATA_DIR, PALETTE_LIB_FILE)


def _lib_user(request, check_csrf=False):
    user = current_user(request)
    if user is None:
        return None
    if check_csrf and not hmac.compare_digest(request.headers.get("x-csrf", ""), csrf_token(user)):
        return None
    return user


def _clean_palette(data):
    name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:60] or "פלטה בלי שם"
    colors = []
    for c in data.get("colors") or []:
        c = str(c).strip().upper()
        if not c.startswith("#"):
            c = "#" + c
        if _HEX6.fullmatch(c) and c not in colors:
            colors.append(c)
    return name, colors[:palette.MAX_COLORS]


@api.get("/api/palettes")
def palettes_list(request: Request):
    user = _lib_user(request)
    if user is None:
        return JSONResponse({"error": "צריך להתחבר מחדש."}, status_code=401)
    return JSONResponse({"palettes": engines.load_json(_lib_path(), {}).get(user, [])})


@api.post("/api/palettes")
async def palettes_save(request: Request):
    """שומר פלטה. אם יש id של פלטה קיימת, היא מתעדכנת במקום להיווצר חדשה."""
    user = _lib_user(request, check_csrf=True)
    if user is None:
        return JSONResponse({"error": "צריך להתחבר מחדש (או לרענן את הדף)."}, status_code=401)
    try:
        data = await request.json()
    except Exception:
        data = None
    if not isinstance(data, dict):
        return JSONResponse({"error": "הבקשה לא תקינה."}, status_code=400)
    name, colors = _clean_palette(data)
    if not colors:
        return JSONResponse({"error": "אין בפלטה אף צבע."}, status_code=400)
    lib = engines.load_json(_lib_path(), {})
    mine = lib.get(user, [])
    pid = str(data.get("id") or "")
    item = next((p for p in mine if p["id"] == pid), None)
    if item is None:
        if len(mine) >= PALETTE_LIB_MAX:
            return JSONResponse({"error": f"אפשר לשמור עד {PALETTE_LIB_MAX} פלטות. מחקי כמה ישנות."}, status_code=400)
        item = {"id": secrets.token_hex(6)}
        mine.insert(0, item)
    item.update(name=name, colors=colors, saved=time.strftime("%d/%m/%Y"))
    lib[user] = mine
    os.makedirs(engines.DATA_DIR, exist_ok=True)
    engines.save_json(_lib_path(), lib)
    return JSONResponse({"palette": item, "palettes": mine})


@api.post("/api/palettes/delete")
async def palettes_delete(request: Request):
    user = _lib_user(request, check_csrf=True)
    if user is None:
        return JSONResponse({"error": "צריך להתחבר מחדש (או לרענן את הדף)."}, status_code=401)
    try:
        pid = str((await request.json()).get("id") or "")
    except Exception:
        pid = ""
    lib = engines.load_json(_lib_path(), {})
    mine = [p for p in lib.get(user, []) if p["id"] != pid]
    lib[user] = mine
    engines.save_json(_lib_path(), lib)
    return JSONResponse({"palettes": mine})


@api.post("/tool/relief-brush/export")
@_in_background
async def relief_brush_export(request: Request, heights: UploadFile = File(...), png: UploadFile = File(...)):
    """מקבל מהדפדפן מפת גבהים ותמונה, ומחזיר קישורים ל-STL ול-PNG (ושומר בגלריה)."""
    if current_user(request) is None:
        return JSONResponse({"error": "צריך להתחבר מחדש."}, status_code=401)
    tool = CATALOG[RELIEF_BRUSH_SLUG]
    form = await request.form()
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    try:
        w, h = int(form.get("w", 0)), int(form.get("h", 0))
    except ValueError:
        w = h = 0
    raw = await heights.read(relief_brush.MAX_SIDE ** 2 * 2 + 1)
    pic = await png.read(MAX_UPLOAD_BYTES + 1)
    if len(pic) > MAX_UPLOAD_BYTES or not pic.startswith(b"\x89PNG"):
        return JSONResponse({"error": "התמונה לא הגיעה כמו שצריך. נסי שוב."}, status_code=400)
    started = time.time()
    try:
        hmap = relief_brush.decode(raw, w, h)
        tris, st = relief_brush.build_mesh(hmap, width_mm=float(values["width_mm"]),
                                           relief_mm=float(values["relief_mm"]), base_mm=float(values["base_mm"]),
                                           shape_only=values["body"] == "shape", detail=values["detail"])
    except ValueError:
        return JSONResponse({"error": "הקנבס ריק. קודם מציירים משהו."}, status_code=400)
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"relief_brush_{int(time.time() * 1000)}")
    with open(stem + ".stl", "wb") as fh:
        fh.write(relief_brush.to_stl(tris))
    with open(stem + ".png", "wb") as fh:
        fh.write(pic)
    engines.save_to_history(current_user(request), "מכחול תבליט", png_path=stem + ".png", stl_path=stem + ".stl")
    mb = os.path.getsize(stem + ".stl") / 1e6
    notes = [f"גודל: {st['width']} × {st['height']} מ\"מ, הנקודה הגבוהה {st['top']} מ\"מ · {st['triangles']:,} משולשים ({mb:.1f}MB).",
             "ב-Bambu Studio: לגרור את ה-STL, להשאיר אותו שוכב על הבסיס השטוח. אין צורך בתמיכות.",
             "פרטים דקים מ-0.8 מ\"מ לא ייצאו טוב בפיה 0.4. אם קו נעלם, הגדילי את הרוחב או את עובי המכחול."]
    return JSONResponse({"stl": os.path.basename(stem + ".stl"), "png": os.path.basename(stem + ".png"),
                         "notes": notes, "seconds": round(time.time() - started, 1)})


def _word_values(tool, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    values["text"] = str(form.get("text") or "")[:wordgrid.MAX_CHARS]
    values["source"] = "image" if form.get("source") == "image" else "text"
    if values["source"] == "image" and "remove_bg" not in form and "img_cols" not in form:
        values["remove_bg"] = True      # טופס בלי הגדרות התמונה: ברירת המחדל
    return values


def _svg_to_pil(svg_text):
    from PIL import Image
    with tempfile.TemporaryDirectory() as tmp:
        p = _render_png(svg_text, os.path.join(tmp, "u.png"), 1200)
        if not p:
            return None
        img = Image.open(p)
        img.load()
        return img


async def _word_image(form):
    """מחזיר (תמונה או None, הודעת שגיאה או None)."""
    up = form.get("image")
    if up is None or not getattr(up, "filename", ""):
        return None, "צריך לבחור קובץ תמונה (JPG, PNG או SVG)."
    data = await up.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return None, "הקובץ גדול מדי (עד 15MB)."
    try:
        return wordgrid.open_upload(data, up.filename, render_svg=_svg_to_pil), None
    except ValueError as ex:
        return None, str(ex)


def _pdf_render(svg, png, dpi):
    """דף A4 לרוחב (297 מ"מ) ב-dpi הנתון."""
    return _render_png(svg, png, round(297 / 25.4 * dpi))


def _render_png(svg, png, max_dim=1400):
    svg = re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*mm"', r"\1", svg, count=1)
    svg = re.sub(r'(<svg\b[^>]*?)\s(?:width|height)="[^"]*mm"', r"\1", svg, count=1)
    try:
        engines.render_svg_to_png(svg, png, target_max_dim=max_dim, background="#ffffff")
        return png if os.path.isfile(png) else None
    except Exception as ex:
        print(f"[DigiCraft] word grid render failed: {ex!r}")
        return None


@api.post("/tool/{slug}/preview")
@_in_background
async def word_preview(request: Request, slug: str):
    """תצוגה חיה בזמן ההקלדה: מחזיר SVG (וטקסט ל-ASCII) בלי לשמור כלום."""
    from fastapi.responses import JSONResponse
    if current_user(request) is None:
        return JSONResponse({"error": "צריך להתחבר מחדש."}, status_code=401)
    tool = CATALOG.get(slug)
    if not tool or tool.get("handler") != "wordgrid":
        return JSONResponse({"error": "כלי לא מוכר"}, status_code=404)
    form = await request.form()
    values = _word_values(tool, form)
    image = None
    if values["source"] == "image":
        image, err = await _word_image(form)
        if err:
            return JSONResponse({"svg": "", "ascii": "", "notes": [], "error": err})
    elif not values["text"].strip():
        return JSONResponse({"svg": "", "ascii": "", "notes": []})
    try:
        out = wordgrid.make(tool["kind"], values["text"], values, image=image)
    except ValueError as ex:
        return JSONResponse({"error": str(ex)})
    return JSONResponse({"svg": out["preview"], "ascii": out["ascii"], "notes": out["notes"]})


async def _run_wordgrid(request, tool, form):
    values = _word_values(tool, form)

    def fail(msg):
        return _page(request, "wordgrid.html", tool=tool, values=values, result=None, error=msg)

    image = None
    if values["source"] == "image":
        image, err = await _word_image(form)
        if err:
            return fail(err)
    elif not values["text"].strip():
        return fail("צריך להקליד משהו קודם.")
    started = time.time()
    try:
        out = wordgrid.make(tool["kind"], values["text"], values, render=_pdf_render, full=True, image=image)
    except ValueError as ex:
        return fail(str(ex))
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"{tool['slug']}_{int(time.time() * 1000)}")
    downloads, svg_path = [], None
    kinds = {"svg": "SVG", "txt": "טקסט (TXT)", "pdf": "PDF להדפסה"}
    if tool["kind"] == "knit":
        kinds = {"svg": "SVG ללייזר (הכרטיס)", "txt": "רשת טקסט"}
    for ext, data in out["files"]:
        path = f"{stem}.{ext}"
        if isinstance(data, bytes):
            with open(path, "wb") as fh:
                fh.write(data)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(data)
        if ext == "svg" and svg_path is None:
            svg_path = path
        downloads.append({"name": os.path.basename(path), "kind": kinds.get(ext, ext.upper())})
    png = _render_png(out["preview"], stem + ".png")
    if png:
        downloads.append({"name": os.path.basename(png), "kind": "PNG"})
    engines.save_to_history(current_user(request), "סכמות מילים · " + tool["title"], svg_path=svg_path, png_path=png)
    result = {"png": os.path.basename(png) if png else None, "downloads": downloads, "simplified": [],
              "notes": out["notes"], "ascii": out["ascii"], "seconds": round(time.time() - started, 1)}
    return _page(request, "wordgrid.html", tool=tool, values=values, result=result, error=None)


def _run_typewriter(request, tool, form):
    values = {name: _coerce(f, form.get(name)) for name, f in tool["fields"].items()}
    text = str(form.get("text") or "")[:typewriter.MAX_CHARS]
    values["text"] = text
    ctx = _extra_ctx(tool)

    def fail(msg):
        return _page(request, "typewriter.html", tool=tool, values=values, result=None, error=msg, **ctx)

    if not text.strip():
        return fail("צריך להקליד משהו קודם.")
    started = time.time()
    svg, info = typewriter.to_svg(text, palette=values["palette"], size=float(values["size"]),
                                  width=float(values["width"]), spacing=float(values["spacing"]),
                                  rtl={"rtl": True, "ltr": False}.get(values["direction"], "auto"), flat=bool(values["flat"]),
                                  background="#ffffff" if values["paper"] else None)
    os.makedirs(engines.HISTORY_DIR, exist_ok=True)
    stem = os.path.join(engines.HISTORY_DIR, f"typewriter_{int(time.time() * 1000)}")
    svg_path = stem + ".svg"
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    png = _preview_svg(svg, stem + ".png")
    engines.save_to_history(current_user(request), "מכונת כתיבה צבעונית", svg_path=svg_path, png_path=png)
    downloads = [{"name": os.path.basename(svg_path), "kind": "SVG"}]
    if png:
        downloads.append({"name": os.path.basename(png), "kind": "PNG"})
    notes = [f"{info['blocks']:,} מלבנים ב-{info['colors']} צבעים · דף {values['width']} × {info['height']} מ\"מ.",
             "ב-SVG כל צבע הוא שכבה נפרדת, אז LightBurn, Inkscape והכלי 'SVG להדפסת תלת־ממד' מפרידים לפי צבע."]
    if info["colors"] > 8:
        notes.append("הרבה צבעים. לרקמה או להדפסה בשכבות, סמני 'צבע אחד לכל קבוצה' ותקבלי עד 6 צבעים.")
    result = {"png": os.path.basename(png) if png else None, "downloads": downloads, "simplified": [],
              "notes": notes, "seconds": round(time.time() - started, 1)}
    return _page(request, "typewriter.html", tool=tool, values=values, result=result, error=None, **ctx)


@api.post("/tool/{slug}", response_class=HTMLResponse)
@_in_background
async def tool_run(request: Request, slug: str, image: UploadFile | None = File(None)):
    if (r := _need_login(request)):
        return r
    tool = CATALOG.get(slug)
    if not tool:
        return _page(request, "404.html")
    form = await request.form()
    if tool.get("handler") == "simplify":
        return await _run_svg_simplify(request, tool, image, form)
    if tool.get("handler") == "print3d":
        return await _run_print3d(request, tool, image, form)
    if tool.get("handler") == "to_stl":
        return await _run_to_stl(request, tool, image, form)
    if tool.get("handler") == "embroidery":
        return await _run_embroidery(request, tool, image, form)
    if tool.get("handler") == "emb_convert":
        return await _run_emb_convert(request, tool, image, form)
    if tool.get("handler") == "palette":
        return await _run_palette(request, tool, image, form)
    if tool.get("handler") == "flat_sketch":
        return await _run_flat_sketch(request, tool, image, form)
    if tool.get("handler") in ("relief_brush", "sand_video", "palette_studio", "weaving"):
        return RedirectResponse(f"/tool/{slug}", status_code=303)
    if tool.get("handler") in ("sand_dots", "sand_drift"):
        return await _run_sand(request, tool, image, form)
    if tool.get("handler") == "wordgrid":
        return await _run_wordgrid(request, tool, form)
    if tool.get("handler") == "typewriter":
        return _run_typewriter(request, tool, form)
    user = current_user(request)
    level = _level(form.get("simplify"))
    values = {"simplify": level}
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
                    del data
                    if photo.too_big(path):
                        return _page(request, "tool.html", tool=tool, values=values, result=None, error=photo.TOO_BIG)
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
        extra, report = _simplify_outputs(files, level)
        result = {
            "png": next((os.path.basename(f) for f in files if f.endswith(".png")), None),
            "downloads": [{"name": os.path.basename(f), "kind": os.path.splitext(f)[1][1:].upper()} for f in files] + extra,
            "simplified": report,
            "seconds": round(time.time() - started, 1),
        }
        return _page(request, "tool.html", tool=tool, values=values, result=result, error=None)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _owns_file(user, name):
    """קובץ שייך למשתמש אם הוא נוצר באחת היצירות שלו (כולל קבצים נלווים כמו _simple.svg או .pes)."""
    for it in engines.load_json(engines.HISTORY_META, []):
        if it.get("user") != user:
            continue
        for key in ("svg_path", "png_path", "stl_path"):
            p = it.get(key)
            if not p:
                continue
            base = os.path.basename(p)
            stem = os.path.splitext(base)[0]
            if name == base or (name.startswith(stem) and name[len(stem):len(stem) + 1] in (".", "_")):
                return True
    return False


def _may_open(user, name):
    return is_admin(user) or _owns_file(user, name)


def _count_download(user):
    users = _users()
    if user in users:
        users[user]["downloads"] = users[user].get("downloads", 0) + 1
        engines.save_json(engines.USERS_FILE, users)
    stats = engines.load_json(engines.STATS_FILE, {})
    stats["total_downloads"] = stats.get("total_downloads", 0) + 1
    engines.save_json(engines.STATS_FILE, stats)


@api.get("/files/{name}")
def get_file(request: Request, name: str, download: int = 0):
    if current_user(request) is None:
        return RedirectResponse("/login", status_code=303)
    user = current_user(request)
    safe = os.path.basename(name)
    path = os.path.join(engines.HISTORY_DIR, safe)
    if safe != name or not os.path.isfile(path) or not _may_open(user, safe):
        return HTMLResponse("לא נמצא", status_code=404)
    if download:
        _count_download(user)
    resp = FileResponse(path, filename=safe if download else None)
    if safe.endswith(".svg"):
        # קובץ SVG יכול להכיל סקריפט; מגישים אותו "בארגז חול" כדי שלא ירוץ באתר
        resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    return resp


# ------------------------------------------------------------------
# שליחת תוצרים במייל
# ------------------------------------------------------------------
MAIL_DAILY_LIMIT = 20          # מיילים למשתמש/ת ביום
MAIL_MAX_FILES = 20
MAIL_MAX_BYTES = 14 * 1024 * 1024   # Brevo מגביל ל-20MB כולל קידוד; משאירים מרווח
MAIL_LOCK = threading.Lock()


def _mail_body(user, title, names):
    esc = engines.esc
    items = "".join(f"<li>{esc(n)}</li>" for n in names)
    html = (f'<div dir="rtl" style="font-family:Arial,sans-serif;color:#321E2A;font-size:15px;line-height:1.6">'
            f'<p>שלום {esc(user)},</p><p>מצורפים הקבצים של <b>{esc(title)}</b> מ-DigiCraft Studio, '
            f'בתוך קובץ ZIP אחד:</p><ul>{items}</ul>'
            f'<p style="color:#A1716E;font-size:13px">המייל נשלח כי ביקשת אותו באתר. אפשר פשוט להתעלם ממנו אם לא.</p></div>')
    text = f"שלום {user},\nמצורפים הקבצים של {title} מ-DigiCraft Studio, בתוך קובץ ZIP אחד:\n" + "\n".join(f"- {n}" for n in names)
    return text, html


def _zip_name(title):
    clean = re.sub(r"[^\w\u0590-\u05FF-]+", "-", title or "").strip("-")[:40]
    return f"digicraft-{clean or 'files'}-{time.strftime('%Y%m%d-%H%M')}.zip"


@api.post("/email")
def email_files(request: Request, f: list[str] = Form([]), title: str = Form(""),
                email: str = Form(""), csrf: str = Form("")):
    """שולח את קבצי התוצאה אל כתובת המייל של המשתמש/ת המחובר/ת (ולא לכתובת אחרת)."""
    user = current_user(request)
    if user is None:
        return JSONResponse({"error": "צריך להתחבר מחדש."}, status_code=401)
    if not hmac.compare_digest(csrf, csrf_token(user)):
        return JSONResponse({"error": "הדף ישן. רענני אותו ונסי שוב."}, status_code=400)
    if not mailer.configured():
        return JSONResponse({"error": "שליחה במייל עוד לא הוגדרה בשרת."}, status_code=503)
    names = []
    for n in f[:MAIL_MAX_FILES]:
        safe = os.path.basename(n)
        if safe != n or safe in names:
            continue
        if not os.path.isfile(os.path.join(engines.HISTORY_DIR, safe)) or not _may_open(user, safe):
            return JSONResponse({"error": "אחד הקבצים כבר לא קיים. אולי הוא נמחק מהגלריה."}, status_code=404)
        names.append(safe)
    if not names:
        return JSONResponse({"error": "אין קבצים לשלוח."}, status_code=400)
    title = (title or "").strip()[:60] or "יצירה"
    email = (email or "").strip().lower()
    with MAIL_LOCK:
        users = _users()
        ud = users.get(user, {})
        if email and email != ud.get("email", "").lower():
            # עדכון כתובת המייל של החשבון (רק לעצמך)
            if not engines.EMAIL_RE.fullmatch(email) or len(email) > 120:
                return JSONResponse({"error": "כתובת המייל לא תקינה."}, status_code=400)
            if any(n != user and u.get("email", "").lower() == email for n, u in users.items()):
                return JSONResponse({"error": "הכתובת הזאת כבר רשומה בחשבון אחר."}, status_code=400)
            ud["email"] = email
            engines.log_event(f"{user} עדכן/ה כתובת מייל")
        to = ud.get("email", "").strip()
        if not engines.EMAIL_RE.fullmatch(to or ""):
            return JSONResponse({"error": "חסרה כתובת מייל בחשבון. כתבי אותה ונסי שוב.", "need_email": True}, status_code=400)
        today = time.strftime("%Y-%m-%d")
        if ud.get("mail_day") != today:
            ud["mail_day"], ud["mail_today"] = today, 0
        if ud["mail_today"] >= MAIL_DAILY_LIMIT and not is_admin(user):
            return JSONResponse({"error": f"אפשר לשלוח עד {MAIL_DAILY_LIMIT} מיילים ביום. אפשר עדיין להוריד את הקבצים."}, status_code=429)
        engines.save_json(engines.USERS_FILE, users)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.write(os.path.join(engines.HISTORY_DIR, n), n)
    data = buf.getvalue()
    if len(data) > MAIL_MAX_BYTES:
        return JSONResponse({"error": f"הקבצים גדולים מדי למייל ({len(data) / 1e6:.0f}MB, אפשר עד {MAIL_MAX_BYTES // 1_000_000}MB). אפשר להוריד אותם ישירות."}, status_code=413)
    text, html = _mail_body(user, title, names)
    try:
        mailer.send(to, f"DigiCraft Studio · {title}", text, html, [(_zip_name(title), data, "application/zip")])
    except mailer.MailError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    with MAIL_LOCK:
        users = _users()
        if user in users:
            u = users[user]
            if u.get("mail_day") != time.strftime("%Y-%m-%d"):
                u["mail_day"], u["mail_today"] = time.strftime("%Y-%m-%d"), 0
            u["mail_today"] = u.get("mail_today", 0) + 1
            u["emails"] = u.get("emails", 0) + 1
            engines.save_json(engines.USERS_FILE, users)
        stats = engines.load_json(engines.STATS_FILE, {})
        stats["total_emails"] = stats.get("total_emails", 0) + 1
        engines.save_json(engines.STATS_FILE, stats)
    return JSONResponse({"ok": True, "to": to})


@api.get("/gallery", response_class=HTMLResponse)
def gallery(request: Request):
    if (r := _need_login(request)):
        return r
    user = current_user(request)
    admin = is_admin(user)
    items = []
    for it in engines.clean_and_load_history():
        if not admin and it.get("user") != user:
            continue
        files = []
        for key in ("png_path", "svg_path", "stl_path"):
            p = it.get(key)
            if p and os.path.isfile(p):
                files.append({"name": os.path.basename(p), "kind": key.split("_")[0].upper()})
                if key == "svg_path" and os.path.isfile(p[:-4] + "_simple.svg"):
                    files.append({"name": os.path.basename(p[:-4] + "_simple.svg"), "kind": "SVG מפושט"})
                if key == "svg_path" and os.path.isfile(p[:-4] + "_stl.zip"):
                    files.append({"name": os.path.basename(p[:-4] + "_stl.zip"), "kind": "ZIP"})
                if key == "png_path":
                    for ext in (".gcode", "_all.zip", ".pes", ".dst"):
                        if os.path.isfile(p[:-4] + ext):
                            files.append({"name": os.path.basename(p[:-4] + ext),
                                          "kind": "רקמה ZIP" if ext.endswith("zip") else ("G-code" if ext == ".gcode" else ext[1:].upper())})
        if files:
            png = next((f["name"] for f in files if f["kind"] == "PNG"), None)
            owner = it.get("user", "")
            items.append({"title": hebrew_label(it.get("room", "")), "date": it.get("date", ""), "png": png, "files": files,
                          "owner": owner if admin and owner != user else ""})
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
