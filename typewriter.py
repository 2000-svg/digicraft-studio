"""
מכונת כתיבה צבעונית: כל אות שמקלידים הופכת למלבן צבעוני.

רוחב כל מלבן הוא רוחב האות בגופן Heebo, וצבעו נקבע לפי קבוצת האות
(תנועות, אותיות בעברית, אותיות באנגלית, סימנים, מספרים) ולפי הפלטה.

אותו חישוב פריסה רץ גם בדפדפן (templates/typewriter.html) לתצוגה חיה,
ולכן הטבלאות כאן נשלחות לדף כ-JSON, וכל שינוי בכללי הפריסה צריך להיעשות בשני המקומות.
"""
import os
from functools import lru_cache
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_CHARS = 5000

# ------------------------------------------------------------------
# קבוצות האותיות (הסדר בכל קבוצה קובע את המעבר בין שני הצבעים)
# ------------------------------------------------------------------
GROUPS = [
    {"key": "vowels", "label": "תנועות", "members": list("aeiou") + list("אהויע")},
    {"key": "he", "label": "עברית", "members": list("בגדזחטכלמנספצקרשת")},
    {"key": "en", "label": "אנגלית", "members": list("bcdfghjklmnpqrstvwxyz")},
    {"key": "punct", "label": "סימנים",
     "members": ["`~", "!@#$", "%^&", "*()_", "-+=", "{[}", "]\\|:", ";'\"", "<,>.", "?/"]},
    {"key": "num", "label": "מספרים", "members": list("0123456789")},
]
# אותיות סופיות וסימנים עבריים מקבלים את הצבע של האות הרגילה
ALIASES = {"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ", "״": '"', "׳": "'", "־": "-", "–": "-", "—": "-",
           "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "…": "."}
OTHER_COLOR = "#B5ADB0"

PALETTES = [
    {"key": "cloud", "label": "ענן", "colors": {
        "vowels": ["#4F6E96", "#A7B5DA"], "he": ["#1E9BD7", "#2A2FB8"], "en": ["#28A8E0", "#6A6FE6"],
        "punct": ["#D63AC9", "#E0506A"], "num": ["#E2502A", "#F2C46B"]}},
    {"key": "lipstick", "label": "שפתון (צבעי האתר)", "colors": {
        "vowels": ["#A1716E", "#D9B3A6"], "he": ["#B0173A", "#321E2A"], "en": ["#D23B5A", "#6B2A44"],
        "punct": ["#321E2A", "#7A5A68"], "num": ["#B0173A", "#E58A8A"]}},
    {"key": "bold-feminine", "label": "נשית וחצופה", "colors": {
        "vowels": ["#FF8FC7", "#FFC2DF"], "he": ["#E6007E", "#3D0C3B"], "en": ["#D7263D", "#E6007E"],
        "punct": ["#3D0C3B", "#8A3A80"], "num": ["#FF5F1F", "#FFB000"]}},
    {"key": "calm-neutral", "label": "סולידית ונעימה", "colors": {
        "vowels": ["#D8C8B4", "#B9A38A"], "he": ["#8C7A6B", "#4E4239"], "en": ["#B9A38A", "#6E5E50"],
        "punct": ["#4E4239", "#2E2620"], "num": ["#C9B28F", "#8C7A6B"]}},
    {"key": "wild-jungle", "label": "ג'ונגל", "colors": {
        "vowels": ["#7FB800", "#C5E06A"], "he": ["#1F6E43", "#0F3B2E"], "en": ["#2E8B57", "#5A3E2B"],
        "punct": ["#E4572E", "#F28A5E"], "num": ["#F2A900", "#FFD45E"]}},
    {"key": "autumn-desert", "label": "סתיו במדבר", "colors": {
        "vowels": ["#D9A066", "#E8C08A"], "he": ["#C1683C", "#8C3B1F"], "en": ["#8A9A7B", "#4A3B4F"],
        "punct": ["#4A3B4F", "#7A6680"], "num": ["#8C3B1F", "#D9A066"]}},
]
PALETTE_BY_KEY = {p["key"]: p for p in PALETTES}

# גובה המלבן ביחס לגודל האות, וגובה השורה ביחס לגודל האות
BLOCK_H = 0.72
LINE_H = 1.0


def _mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _member_index():
    """תו -> (קבוצה, מיקום בקבוצה, גודל הקבוצה)."""
    idx = {}
    for g in GROUPS:
        n = len(g["members"])
        for i, m in enumerate(g["members"]):
            for ch in m:
                idx[ch] = (g["key"], i, n)
    return idx


MEMBERS = _member_index()


def char_key(ch):
    ch = ALIASES.get(ch, ch)
    return ch.lower() if ch.isascii() else ch


def color_map(palette_key, flat=False):
    """תו -> צבע, לכל התווים שיש להם קבוצה. flat: צבע אחד לכל קבוצה."""
    pal = PALETTE_BY_KEY.get(palette_key, PALETTES[0])["colors"]
    out = {}
    for ch, (g, i, n) in MEMBERS.items():
        c1, c2 = pal[g]
        out[ch] = c1 if flat else _mix(c1, c2, i / (n - 1) if n > 1 else 0)
    return out


def char_color(ch, cmap):
    return cmap.get(char_key(ch), OTHER_COLOR)


@lru_cache(maxsize=1)
def widths():
    """רוחב כל תו ביחידות em של Heebo (מחושב פעם אחת)."""
    from PIL import ImageFont
    font = ImageFont.truetype(os.path.join(ROOT, "fonts", "Heebo[wght].ttf"), 1000)
    chars = [chr(c) for c in range(32, 127)] + [chr(c) for c in range(0x05D0, 0x05EB)] + list("״׳־–—“”„‘’…")
    return {ch: round(font.getlength(ch) / 1000, 3) for ch in chars}


def char_width(ch, table):
    return table.get(ch, table.get(ALIASES.get(ch, ""), 0.55))


def para_rtl(para):
    """כיוון אוטומטי לפסקה: לפי האות הראשונה בעברית או באנגלית (בלי אותיות: מימין לשמאל)."""
    for ch in para:
        if "\u05d0" <= ch <= "\u05ea":
            return True
        if ch.isascii() and ch.isalpha():
            return False
    return True


def layout(text, size=6.0, width=180.0, margin=10.0, spacing=0.0, rtl="auto", table=None):
    """
    מחזיר (מלבנים, גובה הדף). כל מלבן: (x, y, רוחב, גובה, תו). כל המידות במ"מ.
    גלישת שורות לפי מילים; מילה ארוכה מהשורה נשברת באמצע.
    rtl: True, False או "auto" (כל פסקה לפי השפה שלה).
    """
    table = table or widths()
    text = (text or "")[:MAX_CHARS].replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    avail = max(width - 2 * margin, size)
    h, pitch = size * BLOCK_H, size * LINE_H

    def w(ch):
        return char_width(ch, table) * size + spacing

    lines = []
    for para in text.split("\n"):
        line_rtl = para_rtl(para) if rtl == "auto" else bool(rtl)
        cur, cur_w = [], 0.0
        for word in para.split(" "):
            ww = sum(w(c) for c in word)
            sp = w(" ") if cur else 0.0
            if cur and cur_w + sp + ww > avail:
                lines.append((cur, line_rtl))
                cur, cur_w, sp = [], 0.0, 0.0
            if sp:
                cur.append(" ")
                cur_w += sp
            for c in word:
                if cur and cur_w + w(c) > avail:
                    lines.append((cur, line_rtl))
                    cur, cur_w = [], 0.0
                cur.append(c)
                cur_w += w(c)
        lines.append((cur, line_rtl))

    rects = []
    y = margin
    for line, line_rtl in lines:
        x = 0.0
        for c in line:
            cw = w(c)
            if c != " ":
                bw = max(cw - spacing, 0.1)
                left = (width - margin - x - bw) if line_rtl else (margin + x)
                rects.append((round(left, 3), round(y, 3), round(bw, 3), round(h, 3), c))
            x += cw
        y += pitch
    height = round(max(y - pitch + h + margin, 2 * margin + h), 3)
    return rects, height


def to_svg(text, palette="cloud", size=6.0, width=180.0, margin=10.0, spacing=0.0, rtl="auto",
           flat=False, background=None):
    """SVG במ"מ: שכבה (קבוצה) לכל צבע, כך ש-LightBurn, הכלי להדפסת תלת־ממד והרקמה מפרידים לפי צבע."""
    rects, height = layout(text, size, width, margin, spacing, rtl)
    cmap = color_map(palette, flat)
    by_color = {}
    for x, y, bw, bh, c in rects:
        by_color.setdefault(char_color(c, cmap), []).append((x, y, bw, bh, c))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
             f'width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">',
             f'<title>{escape((text or "")[:80])}</title>']
    if background:
        parts.append(f'<rect width="{width}" height="{height}" fill="{background}"/>')
    for i, (color, rs) in enumerate(by_color.items(), 1):
        label = escape("".join(sorted({char_key(r[4]) for r in rs}))[:40], {'"': "&quot;"})
        parts.append(f'<g id="color-{i}" inkscape:groupmode="layer" inkscape:label="{color} {label}" fill="{color}">')
        parts += [f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}"/>' for x, y, bw, bh, _ in rs]
        parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts), {"blocks": len(rects), "colors": len(by_color), "height": height}


def client_config():
    """מה שהדף צריך כדי לצייר בדיוק כמו השרת."""
    return {
        "groups": [{"key": g["key"], "label": g["label"], "members": g["members"]} for g in GROUPS],
        "aliases": ALIASES, "other": OTHER_COLOR, "widths": widths(),
        "palettes": [{"key": p["key"], "label": p["label"], "colors": p["colors"],
                      "map": color_map(p["key"]), "flat": color_map(p["key"], True)} for p in PALETTES],
        "blockH": BLOCK_H, "lineH": LINE_H, "maxChars": MAX_CHARS,
    }
