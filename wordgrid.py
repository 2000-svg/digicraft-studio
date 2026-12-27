"""
חדר "סכמות מילים": טקסט הופך לרשת משבצות, ואותה רשת יוצאת בארבע צורות:

1. צבעים וצורות: SVG במ"מ, משבצת קבועה של 0.5 × 0.5 מ"מ, שכבה לכל צבע.
2. ASCII: טקסט להעתקה (כל משבצת מלאה הופכת לתו).
3. רקמת צלב: סכמה עם סמלים, מקרא חוטי DMC ומספר תפרים, כ-SVG ו-PDF.
4. כרטיס סריגה: כרטיס ניקוב של 24 עמודות ל-KH-840, כקובץ לייזר.

כל הצורות נבנות מאותה פונקציה, build_grid, כך שאין שני מקומות לתחזק.
"""
import io
import math
import os
from collections import Counter
from xml.sax.saxutils import escape

import photo
import wordgrid_font as F

MAX_CHARS = 160
MAX_CELLS = 60_000
CELL_MM = 0.5            # גודל משבצת קבוע בסכמת הצבעים (בקשה של מאי, 2026-12-14)
ROOT = os.path.dirname(os.path.abspath(__file__))
FONTS_DIR = os.path.join(ROOT, "fonts")

FONTS = [
    {"key": "pixel", "label": "פיקסלים 5×7 (חד וברור)", "file": None},
    {"key": "heebo", "label": "Heebo (מעוגל)", "file": "Heebo[wght].ttf"},
    {"key": "rubik", "label": "Rubik (רך)", "file": "Rubik[wght].ttf"},
    {"key": "frank", "label": "Frank Ruhl (עם עקבים)", "file": "FrankRuhlLibre[wght].ttf"},
]
FONT_BY_KEY = {f["key"]: f for f in FONTS}

PALETTES = [
    {"key": "studio", "label": "הסטודיו (שפתון ושזיף)",
     "colors": ["#B0173A", "#321E2A", "#A1716E", "#D9849A", "#6E3B4E", "#C9A28F", "#E25C6E", "#8C5A66"]},
    {"key": "bold", "label": "נשית וחצופה",
     "colors": ["#E6007E", "#D7263D", "#FF5F1F", "#FF8FC7", "#5B1A4A", "#B0173A", "#FFB000", "#2B0F2A"]},
    {"key": "rainbow", "label": "קשת",
     "colors": ["#E63946", "#F4A261", "#E9C46A", "#2A9D8F", "#277DA1", "#7B2CBF", "#F15BB5", "#3A86FF"]},
    {"key": "desert", "label": "סתיו ומדבר",
     "colors": ["#8C3B1F", "#C1683C", "#D9A066", "#7D8F69", "#4E3D5B", "#B5835A", "#5E2B1C", "#A7B08A"]},
    {"key": "jungle", "label": "ג'ונגל",
     "colors": ["#0F3B2E", "#1F6E43", "#7FB800", "#F2A900", "#D7263D", "#2E8B8B", "#5C3A21", "#E86A92"]},
    {"key": "ink", "label": "דיו שחור", "colors": ["#1E1A1C"]},
    {"key": "image", "label": "הצבעים של התמונה (כשמעלים תמונה)", "colors": ["#B0173A", "#321E2A", "#A1716E", "#D9849A"]},
]
PALETTE_BY_KEY = {p["key"]: p for p in PALETTES}

COLOR_BY = [
    {"value": "letter", "label": "כל אות בצבע משלה (אותה אות = אותו צבע)"},
    {"value": "position", "label": "צבע אחר לכל אות לפי הסדר"},
    {"value": "word", "label": "צבע לכל מילה"},
    {"value": "line", "label": "צבע לכל שורה"},
    {"value": "one", "label": "צבע אחד לכל הטקסט"},
]

SHAPES = [
    {"value": "square", "label": "ריבועים צמודים (מתאחדים לצורה אחת)"},
    {"value": "tile", "label": "ריבועים עם רווח"},
    {"value": "circle", "label": "עיגולים"},
    {"value": "diamond", "label": "יהלומים"},
    {"value": "heart", "label": "לבבות"},
    {"value": "cross", "label": "איקסים"},
]

ASCII_FILLS = [
    {"value": "block", "label": "█ בלוק מלא"},
    {"value": "hash", "label": "# סולמית"},
    {"value": "at", "label": "@ שטרודל"},
    {"value": "star", "label": "* כוכבית"},
    {"value": "letter", "label": "האות עצמה (ש מתוך ששש)"},
    {"value": "number", "label": "מספר הצבע (1-9, כמו צביעה לפי מספרים)"},
    {"value": "binary", "label": "1 ו-0"},
    {"value": "ramp", "label": "גוונים @%#*+=-:. (לתמונות: כהה = תו מלא)"},
]
ASCII_EMPTY = [
    {"value": "space", "label": "רווח"},
    {"value": "dot", "label": "· נקודה"},
    {"value": "dash", "label": "- מקף"},
]

# חוטי DMC (קוד, שם, צבע). אותה רשימה כמו בכלי מטריצת הטקסטיל.
DMC = [
    ("310", "Black", "#000000"), ("Blanc", "White", "#FFFFFF"), ("817", "Coral Red V Dk", "#BB051F"),
    ("666", "Bright Red", "#E31D42"), ("351", "Coral", "#E96A67"), ("741", "Tangerine Med", "#FFA32B"),
    ("444", "Lemon Dk", "#FFD600"), ("700", "Christmas Green", "#07731B"), ("991", "Aquamarine Dk", "#137566"),
    ("3846", "Turquoise Bright", "#06C3DA"), ("798", "Delft Blue Dk", "#466A8E"),
    ("820", "Royal Blue V Dk", "#0E365C"), ("550", "Violet V Dk", "#5C184E"), ("718", "Plum", "#9C2462"),
    ("434", "Brown Lt", "#985E33"), ("840", "Beige Brown Med", "#9A7C5C"), ("414", "Steel Grey Dk", "#8C8C8C"),
    ("3687", "Mauve", "#C9707D"), ("3350", "Dusty Rose Ult Dk", "#BC4365"), ("902", "Garnet V Dk", "#822637"),
    ("3865", "Winter White", "#F9F7F1"), ("3803", "Mauve Dk", "#882B43"), ("3772", "Desert Sand V Dk", "#A06C50"),
]
FABRIC_COUNTS = [11, 14, 16, 18]

REPEAT = 24
# גיאומטריית כרטיס הניקוב, מועתקת מכלי הסריגה (knit_card.py) כדי שהקבצים יהיו זהים.
# המקור: github.com/MajorCallisto/dme-puncher-card. לא נמדד עדיין על KH-840.
CARD = {"width": 140.9, "col_pitch": 4.5, "row_pitch": 5.0, "hole_d": 3.4, "feed_d": 2.9, "loop_d": 3.4,
        "edge_to_feed": 13.17, "feed_to_st1": 5.43, "end_to_row": 3.15, "loop_out": 7.26, "indent": 1.0,
        "indent_len": 20.25, "indent_step": 1.4, "corner_r": 2.5, "end_rows": 2}
CARD_MIN_ROWS = 36
CARD_MAX_ROWS = 70


# ------------------------------------------------------------------
# טקסט לרשת
# ------------------------------------------------------------------
def _is_heb(ch):
    return "֐" <= ch <= "׿"


def _is_ltr(ch):
    return ch.isascii() and ch.isalnum()


_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "<": ">", ">": "<", "{": "}", "}": "{"}


def visual_order(line, direction="auto"):
    """סדר התצוגה משמאל לימין. בשורה עברית: הכול הפוך, חוץ ממילים באנגלית ומספרים שנשארים קריאים."""
    chars = list(line)
    if direction == "ltr":
        return chars
    if direction == "auto":
        first = next((c for c in chars if _is_heb(c) or _is_ltr(c)), "")
        if not _is_heb(first):
            return chars
    out = [_MIRROR.get(c, c) for c in reversed(chars)]
    # מחזירים לסדר רגיל רצפים של אנגלית/מספרים (כולל רווח, נקודה או פסיק בתוכם)
    i, n = 0, len(out)
    while i < n:
        if _is_ltr(out[i]):
            j = i
            while j + 1 < n and (_is_ltr(out[j + 1]) or (out[j + 1] in " .,:-/" and j + 2 < n and _is_ltr(out[j + 2]))):
                j += 1
            out[i:j + 1] = [_MIRROR.get(c, c) for c in reversed(out[i:j + 1])]
            i = j + 1
        else:
            i += 1
    return out


class Grid:
    """רשת משבצות. cells[r][c] = 0 ריק, או מספר אות (1..) ב-letters. -1 = רקע מלא (במצב הפוך)."""

    def __init__(self, cells, letters, missing, colors=None):
        self.cells = cells
        self.colors = colors          # בתמונה: הצבע האמיתי של כל קבוצה (hex), אחרת None
        self.letters = letters        # [{"ch", "word", "line", "pos"}], מקום 0 שמור
        self.missing = missing        # תווים שאין להם צורה בגופן
        self.h = len(cells)
        self.w = len(cells[0]) if cells else 0

    def filled(self):
        return sum(1 for row in self.cells for v in row if v)


def _ttf(key, size, bold):
    from PIL import ImageFont
    f = ImageFont.truetype(os.path.join(FONTS_DIR, FONT_BY_KEY[key]["file"]), size)
    try:
        f.set_variation_by_axes([700 if bold else 400])
    except Exception:
        pass
    return f


def _glyph_ttf(font, ch, asc, desc):
    """מצייר אות אחת ומחזיר שורות '#'/'.' בגובה asc+desc."""
    from PIL import Image, ImageDraw
    adv = max(1, round(font.getlength(ch)))
    img = Image.new("L", (adv + 4, asc + desc), 0)
    ImageDraw.Draw(img).text((1, asc), ch, font=font, fill=255, anchor="ls")
    px = img.load()
    cols = [x for x in range(img.width) if any(px[x, y] > 110 for y in range(img.height))]
    if not cols:
        return None
    x0, x1 = min(cols), max(cols)
    return ["".join("#" if px[x, y] > 110 else "." for x in range(x0, x1 + 1)) for y in range(img.height)]


def build_grid(text, font="pixel", size=12, letter_gap=1, line_gap=2, margin=1, bold=False,
               invert=False, direction="auto", align="auto"):
    text = (text or "")[:MAX_CHARS].replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    font = font if font in FONT_BY_KEY else "pixel"
    letters = [None]
    missing = []
    ttf = None
    if font != "pixel":
        size = int(min(max(size, 8), 40))
        ttf = _ttf(font, size, bold)
        asc, desc = ttf.getmetrics()
    lines = []
    word_no = 0
    for line_no, raw in enumerate(text.split("\n")):
        vis = visual_order(raw, direction)
        rtl = direction == "rtl" or (direction == "auto" and vis != list(raw))
        glyphs = []           # (rows, letter_id) או None לרווח
        for ch in vis:
            if ch == " ":
                glyphs.append(None)
                continue
            if ttf is not None:
                g = _glyph_ttf(ttf, ch, asc, desc)
            else:
                g = F.glyph(ch)
                if g is not None and bold:
                    g = ["".join("#" if (r[i] == "#" or (i and r[i - 1] == "#")) else "." for i in range(len(r))) + r[-1]
                         for r in g]
            if g is None:
                if ch not in missing:
                    missing.append(ch)
                continue
            glyphs.append([g, ch])
        # מספר מילים לפי סדר הקריאה (בעברית מימין)
        order = list(range(len(glyphs)))[::-1] if rtl else list(range(len(glyphs)))
        prev_space = True
        for i in order:
            if glyphs[i] is None:
                prev_space = True
                continue
            if prev_space:
                word_no += 1
            prev_space = False
            letters.append({"ch": glyphs[i][1], "word": word_no, "line": line_no, "pos": 0})
            glyphs[i].append(len(letters) - 1)
        for pos, i in enumerate(order):
            if glyphs[i] is not None:
                letters[glyphs[i][2]]["pos"] = pos
        if ttf is not None:
            height = asc + desc
        else:
            height = F.HEIGHT + (F.DESCENT if any(g and len(g[0]) > F.HEIGHT for g in glyphs) else 0)
        space_w = F.SPACE_WIDTH if ttf is None else max(2, round(ttf.getlength(" ")))
        cols = []             # עמודות: רשימת ערכים בגובה height
        for k, g in enumerate(glyphs):
            if g is None:
                cols += [[0] * height for _ in range(space_w)]
                continue
            rows, _ch, lid = g
            for x in range(len(rows[0])):
                cols.append([lid if (y < len(rows) and rows[y][x] == "#") else 0 for y in range(height)])
            nxt = glyphs[k + 1] if k + 1 < len(glyphs) else "end"
            if nxt not in (None, "end"):
                cols += [[0] * height for _ in range(letter_gap)]
        band = [[cols[x][y] for x in range(len(cols))] for y in range(height)] if cols else [[] for _ in range(height)]
        if ttf is not None:   # מורידים שורות ריקות למעלה ולמטה
            while band and not any(band[0]):
                band.pop(0)
            while band and not any(band[-1]):
                band.pop()
        if not band:
            band = [[]]
        lines.append((band, rtl))
    width = max((len(b[0]) for b, _ in lines), default=0)
    cells = []
    for n, (band, rtl) in enumerate(lines):
        bw = len(band[0])
        pad = width - bw
        if align == "center":
            left = pad // 2
        elif align == "right" or (align == "auto" and rtl):
            left = pad
        else:
            left = 0
        for row in band:
            cells.append([0] * left + row + [0] * (pad - left))
        if n < len(lines) - 1:
            cells += [[0] * width for _ in range(line_gap)]
    # מורידים שורות ריקות לגמרי בהתחלה ובסוף (למשל שורה ריקה בטקסט)
    while cells and not any(cells[0]):
        cells.pop(0)
    while cells and not any(cells[-1]):
        cells.pop()
    if not cells or width == 0:
        return Grid([], letters, missing)
    width = len(cells[0])
    cells = ([[0] * (width + 2 * margin) for _ in range(margin)]
             + [[0] * margin + r + [0] * margin for r in cells]
             + [[0] * (width + 2 * margin) for _ in range(margin)])
    if invert:
        cells = [[0 if v else -1 for v in row] for row in cells]
    if len(cells) * len(cells[0]) > MAX_CELLS:
        raise ValueError("הטקסט גדול מדי לרשת. קצרי אותו או הקטיני את גובה האות.")
    return Grid(cells, letters, missing)


# ------------------------------------------------------------------
# תמונה לרשת
# ------------------------------------------------------------------
MAX_IMAGE_COLS = 200


def build_image_grid(img, cols=60, colors=4, remove_bg=True, invert=False, aspect=1.0, margin=0):
    """תמונה (PIL) -> רשת. כל משבצת מקבלת אחד מ-colors צבעים שנלקחים מהתמונה עצמה.
    remove_bg: הצבע שתופס את רוב השוליים נחשב רקע ונשאר ריק. שקוף תמיד ריק.
    aspect: גובה משבצת חלקי רוחבה (לסריגה העין רחבה מגובהה, אז צריך יותר שורות)."""
    from PIL import Image
    img = img.convert("RGBA")
    cols = int(min(max(cols, 4), MAX_IMAGE_COLS))
    colors = int(min(max(colors, 2), 8))
    rows = max(2, round(img.height / img.width * cols / aspect))
    if cols * rows > MAX_CELLS:
        rows = MAX_CELLS // cols
    # מכמתים את התמונה בגודל בינוני (בלי ערבוב צבעים בשוליים), ואז כל משבצת לוקחת את הצבע הנפוץ בה
    work = img.copy()
    work.thumbnail((min(img.width, cols * 8), min(img.height, rows * 8)), Image.NEAREST)
    alpha_big = work.getchannel("A")
    flat = Image.new("RGB", work.size, (255, 255, 255))
    flat.paste(work.convert("RGB"), mask=alpha_big)
    q = flat.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, kmeans=4, dither=Image.Dither.NONE)
    pal = q.getpalette()[:colors * 3]
    big, A = q.load(), alpha_big.load()
    bw, bh = work.size
    rgb = lambda i: pal[3 * i:3 * i + 3]
    # הרקע: הצבע הנפוץ בשולי התמונה
    bgset = set()
    if remove_bg:
        edge = Counter(big[x, y] for x in range(bw) for y in (0, bh - 1) if A[x, y] > 127)
        edge.update(big[x, y] for y in range(bh) for x in (0, bw - 1) if A[x, y] > 127)
        if edge:
            bg = edge.most_common(1)[0][0]
            d = lambda i: sum((u - v) ** 2 for u, v in zip(rgb(i), rgb(bg))) ** 0.5
            far = max(d(i) for i in range(colors))
            # גוון שקרוב לרקע הרבה יותר מאשר לצבע הכי שונה ממנו (צל, נייר) נחשב גם הוא רקע
            bgset = {i for i in range(colors) if d(i) < max(30, 0.35 * far)}
    idx, a = [], []
    for y in range(rows):
        y0, y1 = y * bh // rows, max((y + 1) * bh // rows, y * bh // rows + 1)
        for x in range(cols):
            x0, x1 = x * bw // cols, max((x + 1) * bw // cols, x * bw // cols + 1)
            cnt = Counter()
            for yy in range(y0, min(y1, bh)):
                for xx in range(x0, min(x1, bw)):
                    if A[xx, yy] > 127:
                        cnt[big[xx, yy]] += 1
            n = (min(y1, bh) - y0) * (min(x1, bw) - x0)
            fg = Counter({k: v for k, v in cnt.items() if k not in bgset})
            # בלי רקע: צבע שתופס 20% מהמשבצת מספיק, כדי שקווים דקים לא ייעלמו
            if fg and (sum(fg.values()) * 5 >= n if bgset else sum(cnt.values()) * 2 >= n):
                idx.append(fg.most_common(1)[0][0])
                a.append(255)
            else:
                idx.append(-1)
                a.append(0)
    # מספרים מחדש את הצבעים שבשימוש, מהכהה לבהיר
    used = sorted({i for i, al in zip(idx, a) if al > 127},
                  key=lambda i: 0.299 * pal[3 * i] + 0.587 * pal[3 * i + 1] + 0.114 * pal[3 * i + 2])
    if not used:
        raise ValueError("לא נשאר כלום אחרי הסרת הרקע. נסי לבטל את 'הסרת רקע' או להוסיף צבעים.")
    num = {c: n + 1 for n, c in enumerate(used)}
    hexes = ["#%02X%02X%02X" % tuple(pal[3 * c:3 * c + 3]) for c in used]
    cells = [[num.get(idx[y * cols + x], 0) if a[y * cols + x] > 127 else 0 for x in range(cols)] for y in range(rows)]
    # חותכים שורות ועמודות ריקות מסביב
    while cells and not any(cells[0]):
        cells.pop(0)
    while cells and not any(cells[-1]):
        cells.pop()
    keep = [x for x in range(cols) if any(r[x] for r in cells)]
    if keep:
        cells = [r[keep[0]:keep[-1] + 1] for r in cells]
        cols = len(cells[0])
    if margin:
        cells = ([[0] * (cols + 2 * margin) for _ in range(margin)]
                 + [[0] * margin + r + [0] * margin for r in cells]
                 + [[0] * (cols + 2 * margin) for _ in range(margin)])
    if invert:
        cells = [[0 if v else -1 for v in row] for row in cells]
    letters = [None] + [{"ch": f"צבע {n + 1}", "word": n + 1, "line": 0, "pos": n} for n in range(len(used))]
    return Grid(cells, letters, [], colors=hexes)


def open_upload(data, filename, render_svg=None):
    """בתים של קובץ שהועלה -> תמונת PIL. SVG עובר דרך render_svg(טקסט) -> PIL."""
    from PIL import Image
    ext = os.path.splitext(filename or "")[1].lower()
    if ext == ".svg":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("לא הצלחתי לקרוא את קובץ ה-SVG (צריך UTF-8).")
        if "<svg" not in text or render_svg is None:
            raise ValueError("זה לא נראה כמו קובץ SVG.")
        img = render_svg(text)
        if img is None:
            raise ValueError("לא הצלחתי לצייר את ה-SVG.")
        return img
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        raise ValueError("אפשר להעלות JPG, PNG או SVG.")
    try:
        return photo.open_photo(io.BytesIO(data))
    except Exception as ex:
        if str(ex) == photo.TOO_BIG or isinstance(ex, Image.DecompressionBombError):
            raise ValueError(photo.TOO_BIG)
        raise ValueError("לא הצלחתי לפתוח את התמונה.")


# ------------------------------------------------------------------
# צבעים
# ------------------------------------------------------------------
def color_groups(grid, color_by):
    """מחזיר מילון: מספר אות -> מספר קבוצת צבע (0..), לפי סדר הופעה."""
    keys = {}
    out = {}
    if grid.colors is not None:       # תמונה: כל צבע בתמונה הוא קבוצה משלו
        out = {lid: (0 if color_by == "one" else lid - 1) for lid in range(1, len(grid.letters))}
        out[-1] = 0
        return out
    for lid in range(1, len(grid.letters)):
        L = grid.letters[lid]
        k = {"letter": L["ch"], "position": lid, "word": L["word"], "line": L["line"], "one": 0}.get(color_by, 0)
        if k not in keys:
            keys[k] = len(keys)
        out[lid] = keys[k]
    out[-1] = 0
    return out


def _used_groups(grid, groups):
    seen = []
    for row in grid.cells:
        for v in row:
            if v and groups[v] not in seen:
                seen.append(groups[v])
    return sorted(seen)


def _rect_runs(grid, match):
    """ריבועים צמודים: רצפים אופקיים, כדי שהקובץ יהיה קטן."""
    for y, row in enumerate(grid.cells):
        x = 0
        while x < grid.w:
            if match(row[x]):
                s = x
                while x < grid.w and match(row[x]):
                    x += 1
                yield s, y, x - s
            else:
                x += 1


def _merged_path(grid, match, cell):
    """כל הריבועים הצמודים בצבע אחד הופכים לקו מתאר אחד (טוב ללייזר ולתלת־ממד)."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    shapes = [box(x * cell, y * cell, (x + n) * cell, (y + 1) * cell) for x, y, n in _rect_runs(grid, match)]
    if not shapes:
        return ""
    geom = unary_union(shapes)
    polys = getattr(geom, "geoms", [geom])
    parts = []
    for p in polys:
        for ring in [p.exterior, *p.interiors]:
            pts = list(ring.coords)[:-1]
            parts.append("M" + " L".join(f"{x:g} {y:g}" for x, y in pts) + " Z")
    return " ".join(parts)


def _shape(shape, x, y, c):
    """צורה אחת במשבצת (x, y) בגודל c."""
    cx, cy, h = x + c / 2, y + c / 2, c / 2
    if shape == "tile":
        g = c * 0.12
        return f'<rect x="{x + g:g}" y="{y + g:g}" width="{c - 2 * g:g}" height="{c - 2 * g:g}"/>'
    if shape == "circle":
        return f'<circle cx="{cx:g}" cy="{cy:g}" r="{h * 0.92:g}"/>'
    if shape == "diamond":
        return f'<path d="M{cx:g} {y:g} L{x + c:g} {cy:g} L{cx:g} {y + c:g} L{x:g} {cy:g} Z"/>'
    if shape == "heart":
        s = c / 24
        return (f'<path transform="translate({x:g} {y:g}) scale({s:g})" '
                'd="M12 21 C5 15.5 1.5 12 1.5 7.8 1.5 4.6 4 2.5 6.8 2.5 9 2.5 10.9 3.7 12 5.6 '
                '13.1 3.7 15 2.5 17.2 2.5 20 2.5 22.5 4.6 22.5 7.8 22.5 12 19 15.5 12 21Z"/>')
    if shape == "cross":
        g = c * 0.12
        return (f'<path d="M{x + g:g} {y + g:g} L{x + c - g:g} {y + c - g:g} M{x + c - g:g} {y + g:g} '
                f'L{x + g:g} {y + c - g:g}" fill="none" stroke-width="{c * 0.2:g}" stroke-linecap="round"/>')
    return f'<rect x="{x:g}" y="{y:g}" width="{c:g}" height="{c:g}"/>'


def colors_svg(grid, palette="studio", color_by="letter", shape="square", one_color="#B0173A",
               background=False, cell=CELL_MM):
    """סכמת צבעים וצורות במ"מ. כל צבע בשכבה משלו (LightBurn, Inkscape ו-'SVG להדפסת תלת־ממד' מפרידים לפי צבע)."""
    pal = PALETTE_BY_KEY.get(palette, PALETTES[0])["colors"]
    groups = color_groups(grid, color_by)
    used = _used_groups(grid, groups)
    if color_by == "one":
        color_of = lambda g: one_color
    elif grid.colors is not None and palette == "image":
        color_of = lambda g: grid.colors[g]
    else:
        color_of = lambda g: pal[g % len(pal)]
    W, H = grid.w * cell, grid.h * cell
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'width="{W:g}mm" height="{H:g}mm" viewBox="0 0 {W:g} {H:g}">']
    if background:
        out.append(f'<rect width="{W:g}" height="{H:g}" fill="#FFFFFF"/>')
    # כמה קבוצות יכולות לקבל אותו צבע (פלטה קצרה): מאחדים לפי צבע
    by_color = {}
    for g in used:
        by_color.setdefault(color_of(g).upper(), []).append(g)
    for n, (col, gs) in enumerate(by_color.items(), 1):
        gs = set(gs)
        match = lambda v, gs=gs: v != 0 and groups[v] in gs
        attr = f'stroke="{col}"' if shape == "cross" else f'fill="{col}"'
        out.append(f'<g id="color-{n}" inkscape:groupmode="layer" inkscape:label="{n} {col}" {attr}>')
        if shape == "square":
            d = _merged_path(grid, match, cell)
            if d:
                out.append(f'<path fill-rule="evenodd" d="{d}"/>')
        else:
            for y, row in enumerate(grid.cells):
                for x, v in enumerate(row):
                    if match(v):
                        out.append(_shape(shape, x * cell, y * cell, cell))
        out.append("</g>")
    out.append("</svg>")
    info = {"cols": grid.w, "rows": grid.h, "cells": grid.filled(), "colors": len(by_color),
            "width_mm": round(W, 2), "height_mm": round(H, 2),
            "legend": [{"color": c, "letters": _letters_of(grid, groups, set(gs))} for c, gs in by_color.items()]}
    return "\n".join(out) + "\n", info


def _letters_of(grid, groups, gs):
    seen = []
    for lid in range(1, len(grid.letters)):
        if groups[lid] in gs and grid.letters[lid]["ch"] not in seen:
            seen.append(grid.letters[lid]["ch"])
    return "".join(seen[:12])


# ------------------------------------------------------------------
# ASCII
# ------------------------------------------------------------------
_RAMP = "@%#*+=-:."


def _ramp_level(grid, groups, v):
    """בתמונה: כמה כהה הצבע (0 = הכי כהה). בטקסט: תמיד תו מלא."""
    if v < 0 or grid.colors is None:
        return 0
    n = len(grid.colors)              # הצבעים כבר ממוינים מהכהה לבהיר
    return 0 if n < 2 else round(groups[v] / (n - 1) * (len(_RAMP) - 3))


_FILL = {"block": "█", "hash": "#", "at": "@", "star": "*", "binary": "1"}
_EMPTY = {"space": " ", "dot": "·", "dash": "-"}


def ascii_text(grid, fill="hash", empty="space", double=True, color_by="letter", lro=False):
    """כל משבצת מלאה הופכת לתו. double = שני תווים לכל משבצת, כדי שהצורה לא תיראה מתוחה לגובה."""
    groups = color_groups(grid, color_by)
    e = "0" if fill == "binary" else _EMPTY.get(empty, " ")
    lines = []
    for row in grid.cells:
        s = []
        for v in row:
            if not v:
                ch = e
            elif fill == "letter":
                ch = grid.letters[v]["ch"] if v > 0 else "#"
            elif fill == "ramp":
                ch = _RAMP[_ramp_level(grid, groups, v)]
            elif fill == "number":
                ch = str(groups[v] % 9 + 1)
            else:
                ch = _FILL.get(fill, "#")
            s.append(ch * 2 if double else ch)
        line = "".join(s).rstrip() if e == " " else "".join(s)
        # אותיות עבריות בשורה: תו כיווניות בהתחלה, כדי שפנקס רשימות/וואטסאפ לא יהפכו את הציור
        if lro and any(_is_heb(c) for c in line):
            line = "\u202d" + line
        lines.append(line)
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------
# רקמת צלב
# ------------------------------------------------------------------
def _hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def nearest_dmc(hexcolor, exclude=()):
    r, g, b = _hex_rgb(hexcolor)
    best = None
    for code, name, hx in DMC:
        if code in exclude:
            continue
        rr, gg, bb = _hex_rgb(hx)
        d = (r - rr) ** 2 + (g - gg) ** 2 + (b - bb) ** 2
        if best is None or d < best[0]:
            best = (d, code, name, hx)
    return best[1:]


def _luma(hx):
    r, g, b = _hex_rgb(hx)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _symbol(k, x, y, c, ink):
    """סמל שחור/לבן בתוך משבצת, מצויר כצורה (לא תלוי בגופן)."""
    cx, cy, r = x + c / 2, y + c / 2, c * 0.3
    sw = f'stroke="{ink}" stroke-width="{c * 0.11:g}" fill="none" stroke-linecap="round"'
    fl = f'fill="{ink}"'
    k = k % 10
    if k == 0:
        return f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" {fl}/>'
    if k == 1:
        return f'<path d="M{cx - r:g} {cy - r:g} L{cx + r:g} {cy + r:g} M{cx + r:g} {cy - r:g} L{cx - r:g} {cy + r:g}" {sw}/>'
    if k == 2:
        return f'<path d="M{cx:g} {cy - r:g} L{cx + r:g} {cy + r * .8:g} L{cx - r:g} {cy + r * .8:g} Z" {fl}/>'
    if k == 3:
        return f'<rect x="{cx - r:g}" y="{cy - r:g}" width="{2 * r:g}" height="{2 * r:g}" {sw}/>'
    if k == 4:
        return f'<path d="M{cx:g} {cy - r:g} L{cx + r:g} {cy:g} L{cx:g} {cy + r:g} L{cx - r:g} {cy:g} Z" {fl}/>'
    if k == 5:
        return f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" {sw}/>'
    if k == 6:
        return f'<path d="M{cx:g} {cy - r:g} L{cx:g} {cy + r:g} M{cx - r:g} {cy:g} L{cx + r:g} {cy:g}" {sw}/>'
    if k == 7:
        return f'<rect x="{cx - r:g}" y="{cy - r:g}" width="{2 * r:g}" height="{2 * r:g}" {fl}/>'
    if k == 8:
        return f'<path d="M{cx:g} {cy - r:g} L{cx + r:g} {cy + r * .8:g} L{cx - r:g} {cy + r * .8:g} Z" {sw}/>'
    return f'<path d="M{cx - r:g} {cy:g} L{cx + r:g} {cy:g}" {sw}/>'


def cross_plan(grid, palette="studio", color_by="letter", fabric=14, one_dmc="817"):
    """מחזיר את החוטים (DMC) לכל קבוצת צבע, ומספר התפרים לכל חוט."""
    pal = PALETTE_BY_KEY.get(palette, PALETTES[0])["colors"]
    groups = color_groups(grid, color_by)
    used = _used_groups(grid, groups)
    threads = {}          # group -> thread index
    chosen = []           # [(code, name, hex)]
    for g in used:
        if color_by == "one":
            code = one_dmc if any(d[0] == one_dmc for d in DMC) else "817"
            t = next(d for d in DMC if d[0] == code)
        else:
            src = grid.colors[g] if (grid.colors is not None and palette == "image") else pal[g % len(pal)]
            t = nearest_dmc(src, exclude=[c[0] for c in chosen] if len(chosen) < len(DMC) - 3 else ())
        if t in chosen:
            threads[g] = chosen.index(t)
        else:
            chosen.append(t)
            threads[g] = len(chosen) - 1
    counts = Counter(threads[groups[v]] for row in grid.cells for v in row if v)
    fabric = fabric if fabric in FABRIC_COUNTS else 14
    legend = [{"symbol": i, "code": c, "name": n, "hex": h, "stitches": counts.get(i, 0),
               "letters": _letters_of(grid, groups, {g for g, t in threads.items() if t == i})}
              for i, (c, n, h) in enumerate(chosen)]
    return {"threads": threads, "groups": groups, "legend": legend, "fabric": fabric,
            "width_cm": round(grid.w / fabric * 2.54, 1), "height_cm": round(grid.h / fabric * 2.54, 1),
            "stitches": sum(counts.values())}


def cross_svg(grid, plan, col0=0, col1=None, cell=4.0, title="", page=None):
    """סכמת רקמת צלב (במ"מ): משבצות בצבע החוט עם סמל, קו עבה כל 10, חצים באמצע, ומקרא."""
    col1 = grid.w if col1 is None else col1
    cols = col1 - col0
    m = 12.0
    top = m + (8 if title else 0) + 4
    chart_w, chart_h = cols * cell, grid.h * cell
    legend_rows = len(plan["legend"])
    leg_h = 14 + legend_rows * 6.5 + 10
    W = max(chart_w + 2 * m, 200)
    H = top + chart_h + 8 + leg_h + m
    if page:
        W, H = max(W, page[0]), max(H, page[1])
    x0 = (W - chart_w) / 2
    o = ['<?xml version="1.0" encoding="UTF-8"?>',
         f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:g}mm" height="{H:g}mm" viewBox="0 0 {W:g} {H:g}" '
         'font-family="Heebo, Assistant, sans-serif">',
         f'<rect width="{W:g}" height="{H:g}" fill="#FFFFFF"/>']
    if title:
        o.append(f'<text x="{W - m:g}" y="{m + 4:g}" font-size="6" font-weight="700" fill="#321E2A" '
                 f'text-anchor="end" direction="rtl">{escape(title)}</text>')
    for y, row in enumerate(grid.cells):
        for x in range(col0, col1):
            v = row[x]
            if not v:
                continue
            t = plan["threads"][plan["groups"][v]]
            hx = plan["legend"][t]["hex"]
            px, py = x0 + (x - col0) * cell, top + y * cell
            o.append(f'<rect x="{px:g}" y="{py:g}" width="{cell:g}" height="{cell:g}" fill="{hx}"/>')
            o.append(_symbol(t, px, py, cell, "#000000" if _luma(hx) > 140 else "#FFFFFF"))
    # קווי רשת
    for x in range(cols + 1):
        thick = (x + col0) % 10 == 0 or x in (0, cols)
        X = x0 + x * cell
        o.append(f'<line x1="{X:g}" y1="{top:g}" x2="{X:g}" y2="{top + chart_h:g}" stroke="#321E2A" '
                 f'stroke-width="{0.35 if thick else 0.08}"/>')
        if (x + col0) % 10 == 0 and x + col0:
            o.append(f'<text x="{X:g}" y="{top - 1.2:g}" font-size="2.6" text-anchor="middle" fill="#7a6a70">{x + col0}</text>')
    for y in range(grid.h + 1):
        thick = y % 10 == 0 or y == grid.h
        Y = top + y * cell
        o.append(f'<line x1="{x0:g}" y1="{Y:g}" x2="{x0 + chart_w:g}" y2="{Y:g}" stroke="#321E2A" '
                 f'stroke-width="{0.35 if thick else 0.08}"/>')
        if y % 10 == 0 and y:
            o.append(f'<text x="{x0 - 1.2:g}" y="{Y + 0.9:g}" font-size="2.6" text-anchor="end" fill="#7a6a70">{y}</text>')
    # חצי אמצע
    mx, my = grid.w / 2, grid.h / 2
    if col0 <= mx <= col1:
        X = x0 + (mx - col0) * cell
        o.append(f'<path d="M{X - 1.6:g} {top - 5:g} L{X + 1.6:g} {top - 5:g} L{X:g} {top - 2.6:g} Z" fill="#B0173A"/>')
        o.append(f'<path d="M{X - 1.6:g} {top + chart_h + 5:g} L{X + 1.6:g} {top + chart_h + 5:g} '
                 f'L{X:g} {top + chart_h + 2.6:g} Z" fill="#B0173A"/>')
    Y = top + my * cell
    o.append(f'<path d="M{x0 - 5:g} {Y - 1.6:g} L{x0 - 5:g} {Y + 1.6:g} L{x0 - 2.6:g} {Y:g} Z" fill="#B0173A"/>')
    o.append(f'<path d="M{x0 + chart_w + 5:g} {Y - 1.6:g} L{x0 + chart_w + 5:g} {Y + 1.6:g} '
             f'L{x0 + chart_w + 2.6:g} {Y:g} Z" fill="#B0173A"/>')
    # מקרא: כל עמודה טקסט נפרד, כדי שעברית ואנגלית לא יתערבבו
    ly = top + chart_h + 12
    R = W - m
    head = (f'מקרא · בד איידה {plan["fabric"]} · רוחב {grid.w} תפרים ({plan["width_cm"]} ס"מ) · '
            f'גובה {grid.h} תפרים ({plan["height_cm"]} ס"מ)')
    o.append(f'<text x="{R:g}" y="{ly:g}" font-size="4" font-weight="700" fill="#321E2A" text-anchor="end" '
             f'direction="rtl">{escape(head)}</text>')
    cols_x = [("חוט DMC", R - 7), ("שם החוט", R - 27), ("תפרים", R - 72), ("אותיות", R - 90)]
    for label, x in cols_x:
        o.append(f'<text x="{x:g}" y="{ly + 6:g}" font-size="3" fill="#7a6a70" text-anchor="end" direction="rtl">{label}</text>')
    for i, L in enumerate(plan["legend"]):
        yy = ly + 8 + i * 6.5
        o.append(f'<rect x="{R - 5:g}" y="{yy:g}" width="5" height="5" fill="{L["hex"]}" stroke="#321E2A" stroke-width="0.15"/>')
        o.append(_symbol(L["symbol"], R - 5, yy, 5, "#000000" if _luma(L["hex"]) > 140 else "#FFFFFF"))
        for txt, (_l, x) in zip((L["code"], L["name"], str(L["stitches"]), L["letters"]), cols_x):
            o.append(f'<text x="{x:g}" y="{yy + 3.8:g}" font-size="3.4" fill="#321E2A" text-anchor="end">'
                     f'<tspan direction="ltr" unicode-bidi="embed">{escape(txt)}</tspan></text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def cross_pages(grid, plan, title=""):
    """מחלק סכמה רחבה לדפי A4 לרוחב (297×210). מחזיר רשימת SVG, דף לכל חלק."""
    usable_w, usable_h = 297 - 24, 210 - 24 - 20 - len(plan["legend"]) * 6.5
    cell = max(2.6, min(5.0, usable_w / max(grid.w, 1), usable_h / max(grid.h, 1)))
    per = max(10, int(usable_w // cell) // 10 * 10) if grid.w * cell > usable_w else grid.w
    pages = []
    for c0 in range(0, grid.w, per):
        c1 = min(grid.w, c0 + per)
        n = len(pages) + 1
        t = title + (f" · חלק {n}, עמודות {c0 + 1}-{c1}" if per < grid.w else "")
        pages.append(cross_svg(grid, plan, c0, c1, cell=cell, title=t, page=(297, 210)))
    return pages


def svgs_to_pdf(svgs, render, dpi=200):
    """render(svg_text, png_path) -> png_path. כל SVG הופך לדף PDF."""
    import tempfile
    from PIL import Image
    imgs = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, s in enumerate(svgs):
            p = render(s, os.path.join(tmp, f"p{i}.png"), dpi)
            if p:
                imgs.append(Image.open(p).convert("RGB"))
        if not imgs:
            return None
        buf = io.BytesIO()
        imgs[0].save(buf, "PDF", resolution=dpi, save_all=True, append_images=imgs[1:])
        return buf.getvalue()


# ------------------------------------------------------------------
# כרטיס סריגה (KH-840, 24 עמודות)
# ------------------------------------------------------------------
_DIVISORS = [1, 2, 3, 4, 6, 8, 12, 24]


def knit_pattern(grid, orientation="along", mirror=True):
    """רשת של 24 עמודות, משורה 1 (למטה) למעלה. 1 = חור (צבע ב'), 0 = צבע א'.
    along: המילה לאורך הבד (מסובבת), חוזרת לרוחב. across: המילה לרוחב, חייבת להיכנס ב-24."""
    cells = [[1 if v else 0 for v in row] for row in grid.cells]
    notes = []
    if orientation == "along":
        # סיבוב נגד כיוון השעון: קוראים את המילה מלמטה למעלה על הבד
        h, w = len(cells), len(cells[0])
        cells = [[cells[j][w - 1 - i] for j in range(h)] for i in range(w)]
    h, w = len(cells), len(cells[0])
    if w > REPEAT:
        raise ValueError(f"לרוחב המילה תופסת {w} עיניים, והכרטיס הוא רק {REPEAT}. "
                         "בחרי 'לאורך הבד', או קצרי את המילה (בערך 4 אותיות בגופן הפיקסלים).")
    p = next(d for d in _DIVISORS if d >= w)
    left = (p - w) // 2
    cells = [[0] * left + r + [0] * (p - w - left) for r in cells]
    if p < REPEAT:
        notes.append(f"המוטיב ברוחב {w} עיניים, ומוצג בתוך {p}, אז הוא חוזר {REPEAT // p} פעמים לרוחב הכרטיס.")
    rows = [r * (REPEAT // p) for r in reversed(cells)]     # שורה 1 = למטה
    reps = 1
    if len(rows) < CARD_MIN_ROWS:
        reps = math.ceil(CARD_MIN_ROWS / len(rows))
        rows = rows * reps
        notes.append(f"כרטיס סגור במעגל צריך לפחות {CARD_MIN_ROWS} שורות, אז הדוגמה חוזרת {reps} פעמים לאורך.")
    punch = [r[::-1] if mirror else list(r) for r in rows]
    return {"rows": rows, "punch": punch, "notes": notes, "motif_w": w, "repeat_w": p, "reps": reps}


def _card_shapes(punch_rows, first_row_no, C=CARD):
    """צורות כרטיס אחד במ"מ (y למטה, שורה 1 בתחתית). זהה ל-card_shapes בכלי הסריגה."""
    e = C["end_rows"]
    phys = [[1] * REPEAT] * e + punch_rows + [[1] * REPEAT] * e
    n = len(phys)
    W = C["width"]
    H = 2 * C["end_to_row"] + (n - 1) * C["row_pitch"]
    yrow = lambda j: H - C["end_to_row"] - j * C["row_pitch"]
    xf_l, xf_r = C["edge_to_feed"], W - C["edge_to_feed"]
    x1 = xf_l + C["feed_to_st1"]
    holes, marks = [], []
    for j, row in enumerate(phys):
        y = yrow(j)
        for c, v in enumerate(row):
            if v:
                holes.append((x1 + c * C["col_pitch"], y, C["hole_d"]))
        holes.append((xf_l, y, C["feed_d"]))
        holes.append((xf_r, y, C["feed_d"]))
    for off in (0.5, 2.5):
        for y in (yrow(0) - off * C["row_pitch"], yrow(n - 1) + off * C["row_pitch"]):
            holes.append((xf_l - C["loop_out"], y, C["loop_d"]))
            holes.append((xf_r + C["loop_out"], y, C["loop_d"]))
    xt = (xf_l + x1) / 2
    for k in range(len(punch_rows)):
        no = first_row_no + k
        if no == 1 or no % 10 == 0:
            y = yrow(e + k)
            ln = 1.6 if no == 1 else 0.8
            marks.append((xt - ln, y, xt + ln, y))
    xc = x1 + (REPEAT - 1) / 2 * C["col_pitch"]
    for y0, y1 in ((0.6, 2.2), (H - 2.2, H - 0.6)):
        marks.append((xc, y0, xc, y1))
    i, L, s, r = C["indent"], C["indent_len"], C["indent_step"], C["corner_r"]
    d = (f"M {i + r:.3f} 0 L {W - i - r:.3f} 0 A {r} {r} 0 0 1 {W - i:.3f} {r:.3f} "
         f"L {W - i:.3f} {L:.3f} L {W:.3f} {L + s:.3f} L {W:.3f} {H - L - s:.3f} L {W - i:.3f} {H - L:.3f} "
         f"L {W - i:.3f} {H - r:.3f} A {r} {r} 0 0 1 {W - i - r:.3f} {H:.3f} L {i + r:.3f} {H:.3f} "
         f"A {r} {r} 0 0 1 {i:.3f} {H - r:.3f} L {i:.3f} {H - L:.3f} L 0 {H - L - s:.3f} L 0 {L + s:.3f} "
         f"L {i:.3f} {L:.3f} L {i:.3f} {r:.3f} A {r} {r} 0 0 1 {i + r:.3f} 0 Z")
    return {"w": W, "h": H, "outline": d, "holes": holes, "marks": marks}


def knit_cards(punch):
    """כרטיס ארוך מ-70 שורות מתחלק לכמה כרטיסים שמחברים בלולאה."""
    n = math.ceil(len(punch) / CARD_MAX_ROWS)
    per = math.ceil(len(punch) / n)
    return [_card_shapes(punch[i:i + per], i + 1) for i in range(0, len(punch), per)]


def card_laser_svg(cards, gap=6.0):
    """קובץ לייזר: אדום = חיתוך (מתאר וכל החורים), כחול = סימון קל (שורות). בלי טקסט."""
    W = sum(c["w"] for c in cards) + gap * (len(cards) - 1)
    H = max(c["h"] for c in cards)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'width="{W:.3f}mm" height="{H:.3f}mm" viewBox="0 0 {W:.3f} {H:.3f}">']
    cut, mark = [], []
    x0 = 0.0
    for c in cards:
        t = f' transform="translate({x0:.3f} 0)"' if x0 else ""
        cut.append(f"<g{t}>")
        cut.append(f'<path d="{c["outline"]}" fill="none" stroke="#FF0000" stroke-width="0.1"/>')
        for x, y, d in c["holes"]:
            cut.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{d / 2:.3f}" fill="none" stroke="#FF0000" stroke-width="0.1"/>')
        cut.append("</g>")
        mark.append(f"<g{t}>")
        for a, b, cc, dd in c["marks"]:
            mark.append(f'<path d="M {a:.3f} {b:.3f} L {cc:.3f} {dd:.3f}" fill="none" stroke="#0000FF" stroke-width="0.1"/>')
        mark.append("</g>")
        x0 += c["w"] + gap
    out.append('<g inkscape:groupmode="layer" inkscape:label="mark" id="mark">')
    out += mark
    out.append("</g>")
    out.append('<g inkscape:groupmode="layer" inkscape:label="cut" id="cut">')
    out += cut
    out.append("</g></svg>")
    return "\n".join(out) + "\n"


def knit_preview_svg(pat, yarn_a="#EADAD1", yarn_b="#B0173A"):
    """תצוגה: הבד הסרוג (מימין) ליד הכרטיס כפי שהוא נראה (משמאל)."""
    rows = pat["rows"]
    n = len(rows)
    sw, sh = 3.6, 2.8                 # עין סרוגה רחבה מגובהה (בערך 28 עיניים, 36 שורות ב-10 ס"מ)
    fw, fh = REPEAT * 2 * sw, n * sh  # שתי חזרות לרוחב, כדי לראות איך זה חוזר
    cards = knit_cards(pat["punch"])
    card = cards[0]
    scale = fh / card["h"] if card["h"] else 1
    cw = card["w"] * scale
    gap = 10
    W, H = fw + gap + cw + 4, fh + 4
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:g} {H:g}" width="{W:g}mm" height="{H:g}mm">',
         f'<rect width="{W:g}" height="{H:g}" fill="#FFFFFF"/>',
         f'<g transform="translate({cw + gap + 2:g} 2)">']
    for i, r in enumerate(rows):
        y = fh - (i + 1) * sh
        for k in range(2):
            for c, v in enumerate(r):
                x = (k * REPEAT + c) * sw
                o.append(f'<path d="M{x:g} {y:g} L{x + sw / 2:g} {y + sh:g} L{x + sw:g} {y:g} '
                         f'L{x + sw / 2:g} {y + sh * .55:g} Z" fill="{yarn_b if v else yarn_a}"/>')
    o.append("</g>")
    o.append(f'<g transform="translate(2 2) scale({scale:g})">')
    o.append(f'<path d="{card["outline"]}" fill="#F3E6C8" stroke="#A1716E" stroke-width="{0.4 / scale:g}"/>')
    for x, y, d in card["holes"]:
        o.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{d / 2:.2f}" fill="#321E2A"/>')
    o.append("</g></svg>")
    return "\n".join(o) + "\n"


def knit_grid_txt(pat):
    lines = [f"כרטיס סריגה KH-840 · {REPEAT} עיניים · {len(pat['rows'])} שורות",
             "X = צבע ב' (חור בכרטיס), . = צבע א'. שורה 1 למטה. התצוגה כפי שהבד נראה מהצד הימני.", ""]
    for i in range(len(pat["rows"]) - 1, -1, -1):
        lines.append(f"{i + 1:>3} " + "".join("X" if v else "." for v in pat["rows"][i]))
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------
# תצוגה מקדימה קלה לדף (SVG של הרשת, בלי מ"מ)
# ------------------------------------------------------------------
def preview_grid_svg(grid, colors):
    """colors: פונקציה מ-ערך משבצת לצבע. משבצות בגודל 10, ריבוע לכל רצף."""
    c = 10
    W, H = max(grid.w, 1) * c, max(grid.h, 1) * c
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" shape-rendering="crispEdges">',
         f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>']
    for y, row in enumerate(grid.cells):
        x = 0
        while x < grid.w:
            v = row[x]
            if v:
                col = colors(v)
                s = x
                while x < grid.w and row[x] and colors(row[x]) == col:
                    x += 1
                o.append(f'<rect x="{s * c}" y="{y * c}" width="{(x - s) * c}" height="{c}" fill="{col}"/>')
            else:
                x += 1
    o.append("</svg>")
    return "\n".join(o)


# ------------------------------------------------------------------
# נקודת כניסה אחת לאתר
# ------------------------------------------------------------------
KINDS = ("colors", "ascii", "cross", "knit")


def make(kind, text, o, render=None, full=False, image=None):
    """kind: colors/ascii/cross/knit. o: מילון הגדרות (כבר מנוקה). render(svg, png, dpi) נדרש רק ל-PDF.
    מחזיר {"preview": svg, "ascii": טקסט או None, "notes": [...], "files": [(סיומת, תוכן)]}.
    full=False: רק תצוגה (מהיר, בלי PDF)."""
    if image is not None:
        cols = int(o.get("img_cols", 24 if kind == "knit" else 60))
        grid = build_image_grid(image, cols=min(cols, REPEAT) if kind == "knit" else cols,
                                colors=2 if kind == "knit" else int(o.get("img_colors", 4)),
                                remove_bg=bool(o.get("remove_bg", True)), invert=bool(o.get("invert")),
                                aspect=(2.8 / 3.6) if kind == "knit" else 1.0)
        if kind == "knit" and len(grid.colors) > 1:
            # כרטיס = שני צבעים: רק הצבע הכהה הופך לחוט ב'
            grid.cells = [[(v if v <= 1 else 0) for v in row] for row in grid.cells]
            grid.colors = grid.colors[:1]
            grid.letters = grid.letters[:2]
    else:
        grid = build_grid(text, font=o.get("font", "pixel"), size=int(o.get("size", 12)),
                          letter_gap=int(o.get("letter_gap", 1)), line_gap=int(o.get("line_gap", 2)),
                          margin=int(o.get("margin", {"colors": 1, "knit": 1}.get(kind, 0))), bold=bool(o.get("bold")),
                          invert=bool(o.get("invert")), direction=o.get("direction", "auto"), align=o.get("align", "auto"))
    if not grid.cells:
        raise ValueError("צריך להקליד משהו שיש לו צורה בגופן (עברית, אנגלית, מספרים או סימנים).")
    notes, files, ascii_out = [], [], None
    if grid.missing:
        notes.append("אין צורה בגופן לתווים: " + " ".join(grid.missing) + " (דילגתי עליהם).")
    color_by = o.get("color_by", "letter")
    if kind == "colors":
        svg, info = colors_svg(grid, palette=o.get("palette", "studio"), color_by=color_by,
                               shape=o.get("shape", "square"), one_color=o.get("one_color", "#B0173A"),
                               background=bool(o.get("background")))
        preview = svg
        notes.insert(0, f"{info['cols']} × {info['rows']} משבצות של {CELL_MM:g} מ\"מ = "
                        f"{info['width_mm']:g} × {info['height_mm']:g} מ\"מ · {info['cells']:,} משבצות ב-{info['colors']} צבעים.")
        notes.append("ב-SVG כל צבע הוא שכבה נפרדת, ובריבועים צמודים כל צבע הוא צורה אחת, "
                     "אז LightBurn, Inkscape והכלי 'SVG להדפסת תלת־ממד' מפרידים לפי צבע.")
        files.append(("svg", svg))
    elif kind == "ascii":
        args = dict(fill=o.get("fill", "hash"), empty=o.get("empty", "space"), double=bool(o.get("double", True)),
                    color_by=color_by)
        ascii_out = ascii_text(grid, **args)
        pal = PALETTE_BY_KEY["rainbow"]["colors"]
        groups = color_groups(grid, color_by)
        if grid.colors is not None and o.get("fill") != "number":
            preview = preview_grid_svg(grid, lambda v: grid.colors[groups[v]] if v > 0 else "#321E2A")
        else:
            preview = preview_grid_svg(grid, lambda v: "#321E2A" if o.get("fill") != "number" else pal[groups[v] % len(pal)])
        notes.insert(0, f"{grid.w} × {grid.h} משבצות · {grid.w * (2 if args['double'] else 1)} תווים בשורה.")
        notes.append("כדי שהציור לא יימתח לגובה, כל משבצת היא שני תווים. בגופן ברוחב קבוע (כמו Courier) זה נראה הכי טוב.")
        files.append(("txt", ascii_text(grid, lro=True, **args)))
    elif kind == "cross":
        fabric = int(o.get("fabric", 14))
        plan = cross_plan(grid, palette=o.get("palette", "studio"), color_by=color_by, fabric=fabric,
                          one_dmc=o.get("one_dmc", "817"))
        title = "" if image is not None else ((text or "").strip().splitlines()[0][:40] if (text or "").strip() else "")
        pages = cross_pages(grid, plan, title=title)
        preview = cross_svg(grid, plan, title=title, cell=max(3.0, min(8.0, 240 / max(grid.w, 1))))
        notes.insert(0, f"{plan['stitches']:,} תפרים ב-{len(plan['legend'])} צבעי חוט · על בד איידה {fabric}: "
                        f"{plan['width_cm']} × {plan['height_cm']} ס\"מ.")
        if len(pages) > 1:
            notes.append(f"הסכמה רחבה, אז היא מחולקת ל-{len(pages)} דפי A4 לרוחב.")
        if len(plan["legend"]) > 10:
            notes.append("יותר מ-10 חוטים: הסמלים חוזרים. כדאי לבחור 'צבע לכל מילה' או 'צבע אחד'.")
        files.append(("svg", cross_svg(grid, plan, title=title)))
        if full and render:
            pdf = svgs_to_pdf(pages, render)
            if pdf:
                files.append(("pdf", pdf))
    elif kind == "knit":
        pat = knit_pattern(grid, orientation="across" if image is not None else o.get("orientation", "along"),
                           mirror=bool(o.get("mirror", True)))
        preview = knit_preview_svg(pat, yarn_a=o.get("yarn_a", "#EADAD1"), yarn_b=o.get("yarn_b", "#B0173A"))
        cards = knit_cards(pat["punch"])
        notes.insert(0, f"{REPEAT} עיניים × {len(pat['rows'])} שורות" + (f" · {len(cards)} כרטיסים לחיבור" if len(cards) > 1 else "") + ".")
        notes += pat["notes"]
        notes.append("קובץ הלייזר: אדום = חיתוך, כחול = סימון שורות. מידות הכרטיס עדיין לא נמדדו על ה-KH-840 שלך, "
                     "וכיוון המראה לא נבדק. כדאי לחתוך קודם כרטיס ניסיון.")
        rows_bad = [i + 1 for i, r in enumerate(pat["rows"]) if 0 < sum(r) < len(r) and _longest(r) > 7]
        if rows_bad:
            notes.append(f"ב-{len(rows_bad)} שורות יש חוט צף ארוך מ-7 עיניים (מאחורי הבד). אפשר לתפוס אותו ביד, "
                         "או להקטין את הרווחים.")
        files.append(("svg", card_laser_svg(cards)))
        files.append(("txt", knit_grid_txt(pat)))
    else:
        raise ValueError("סוג לא מוכר")
    return {"preview": preview, "ascii": ascii_out, "notes": notes, "files": files,
            "size": [grid.w, grid.h]}


def _longest(row):
    """הרצף הארוך ביותר של אותו צבע בשורה (חוט צף), כולל המשך לחזרה הבאה."""
    r = row + row
    best = cur = 1
    for a, b in zip(r, r[1:]):
        cur = cur + 1 if a == b else 1
        best = max(best, cur)
    return min(best, len(row))
