"""
קובצי רקמה: מציור (SVG או תמונה) לקובצי תפרים ש-Embrilliance ומכונות רקמה פותחות.

Embrilliance Essentials פותחת ושומרת קובצי מכונה (DST, PES, EXP, JEF, VP3 ועוד), אבל
לא הופכת SVG או תמונה לתפרים (לזה צריך את התוסף StitchArtist). הכלי הזה עושה את השלב הזה:

* צורה ממולאת  -> מילוי "טטאמי" (שורות תפרים צפופות בזווית שבחרת), ואפשר גם קו מתאר מסביב.
* קו (stroke) דק  -> תפר ריצה.
* קו עבה          -> תפר סאטן (זיגזג צפוף לרוחב הקו). קו עבה מ-7 מ"מ ממולא כמו צורה.
* תמונה           -> מצמצמים למעט צבעים, הרקע מושמט, וכל צבע ממולא.

כל צבע בציור הוא חוט נפרד (החלפת צבע במכונה). בין צורות רחוקות יש חיתוך חוט וקפיצה.

הערכים הם נקודות התחלה מקובלות, לא נבדקו על המכונה של אבא. תמיד לתפור דוגמה על שארית בד.
"""
import io
import math
import re
import zipfile

import numpy as np
import pyembroidery as pe
from PIL import Image, ImageDraw
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

import photo
import print3d_prep
import svg_read

# פורמטים שיוצאים מהכלי. כולם נפתחים ב-Embrilliance.
FORMATS = [
    ("dst", "DST (Tajima, כמעט כל מכונה)"),
    ("pes", "PES (Brother, Babylock, bernette)"),
    ("exp", "EXP (Melco, bernette, Bernina)"),
    ("jef", "JEF (Janome)"),
    ("vp3", "VP3 (Pfaff, Husqvarna Viking)"),
    ("gcode", "G-code (מכונה ביתית עם GRBL)"),
]
# פורמטים שאפשר להעלות לבדיקה והמרה
READ_EXT = {".dst", ".pes", ".exp", ".jef", ".vp3", ".hus", ".vip", ".pec", ".xxx", ".sew", ".u01",
            ".10o", ".100", ".bro", ".dat", ".dsb", ".dsz", ".emd", ".exy", ".fxy", ".gt", ".inb",
            ".jpx", ".ksm", ".max", ".mit", ".new", ".pcd", ".pcm", ".pcq", ".pcs", ".phb", ".phc",
            ".shv", ".stc", ".stx", ".tap", ".tbf", ".zhs", ".zxy", ".gcode"}

# חישוקים: המכונה של אבא (GRBL, לפי מאי), ו-bernette b70 DECO לפי אתר היצרן (L/M/S, לא נבדק מול הקופסה)
HOOPS = {"100x150": (100, 150), "b70-L": (260, 160), "b70-M": (180, 120), "b70-S": (70, 50),
         "100x100": (100, 100), "130x180": (130, 180), "200x300": (200, 300)}

MAX_SATIN = 7.0       # מ"מ: סאטן רחב מזה רופף ונתפס; ממלאים במקום
TRIM_JUMP = 3.0       # מ"מ: קפיצה ארוכה מזה מקבלת חיתוך חוט
SPM = 600             # תפרים לדקה בממוצע, להערכת זמן
MAX_STITCHES = 250_000

_NAMED = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "blue": "#0000ff",
          "yellow": "#ffff00", "orange": "#ffa500", "purple": "#800080", "pink": "#ffc0cb", "gray": "#808080",
          "grey": "#808080", "brown": "#a52a2a", "navy": "#000080", "teal": "#008080", "maroon": "#800000",
          "gold": "#ffd700", "silver": "#c0c0c0", "cyan": "#00ffff", "magenta": "#ff00ff", "lime": "#00ff00"}


def parse_color(v):
    v = (v or "").strip().lower()
    if v in _NAMED:
        return _NAMED[v]
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1))
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        return v
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m:
        return "#" + "".join(f"{min(int(x), 255):02x}" for x in m.groups())
    return "#000000"


# ------------------------------------------------------------------
# קריאת הציור
# ------------------------------------------------------------------

def read_svg(svg):
    """מחזיר רשימת פריטים: {color, kind: 'fill'|'line', geom, width} ביחידות הקובץ, ומספר שדולגו."""
    items, skipped = [], 0
    for tag, a, st, matrix in svg_read.elements(svg)[0]:
        first = len(items)
        fill = st.get("fill", "#000")
        stroke = st.get("stroke", "none")
        sw = print3d_prep._num(st.get("stroke-width"), 1.0)
        rings = print3d_prep._rings(tag, a)
        if not rings and tag == "path" and a.get("d", "").strip():
            skipped += 1          # נתיב פגום
        if fill not in ("none", "transparent") and tag != "line":
            g = None
            for pts, _closed in rings:
                if len(pts) < 3:
                    continue
                p = make_valid(Polygon(pts))
                if not p.is_empty:
                    g = p if g is None else g.symmetric_difference(p)
            if g is not None and not g.is_empty and g.area > 0:
                items.append({"color": parse_color(fill), "kind": "fill", "geom": make_valid(g).buffer(0)})
        if stroke not in ("none", "transparent") and sw > 0:
            for pts, closed in rings:
                if len(pts) >= 2:
                    line = LineString(pts + ([pts[0]] if closed else []))
                    if line.length > 0:
                        items.append({"color": parse_color(stroke), "kind": "line", "geom": line, "width": sw})
        if matrix != svg_read.IDENTITY:
            scale = math.sqrt(abs(matrix[0] * matrix[3] - matrix[1] * matrix[2]))
            for it in items[first:]:
                it["geom"] = affinity.affine_transform(it["geom"], svg_read.for_shapely(matrix))
                if it["kind"] == "line":
                    it["width"] *= scale
    return items, skipped


def scale_items(items, width_mm):
    """מקטין/מגדיל לרוחב במ"מ ומזיז לראשית. רקע שמכסה את רוב הציור מושמט."""
    if not items:
        raise ValueError("no shapes")
    bounds = [it["geom"].bounds for it in items]
    x0, y0 = min(b[0] for b in bounds), min(b[1] for b in bounds)
    x1, y1 = max(b[2] for b in bounds), max(b[3] for b in bounds)
    full = (x1 - x0) * (y1 - y0)
    kept = [it for it in items if not (it["kind"] == "fill" and full > 0 and it["geom"].area > 0.6 * full)]
    if kept and len(kept) < len(items):
        items = kept
        bounds = [it["geom"].bounds for it in items]
        x0, y0 = min(b[0] for b in bounds), min(b[1] for b in bounds)
        x1, y1 = max(b[2] for b in bounds), max(b[3] for b in bounds)
    k = width_mm / max(x1 - x0, 1e-9)
    out = []
    for it in items:
        g = affinity.affine_transform(it["geom"], [k, 0, 0, k, -x0 * k, -y0 * k])
        n = dict(it, geom=g)
        if it["kind"] == "line":
            n["width"] = it["width"] * k
        out.append(n)
    return out, (width_mm, (y1 - y0) * k)


# ------------------------------------------------------------------
# יצירת תפרים (הכול במ"מ)
# ------------------------------------------------------------------

def _resample(coords, step):
    """נקודות לאורך קו, כל step מ"מ, כולל קצוות."""
    line = LineString(coords)
    n = max(1, math.ceil(line.length / step))
    return [line.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)]


def _row_segments_polygon(poly, angle, spacing):
    """שורות מילוי: חיתוך הצורה בקווים מקבילים. מחזיר רשימת שורות, בכל שורה מקטעים (x_start, x_end, y) בציר המסובב."""
    rot = affinity.rotate(poly, -angle, origin=(0, 0), use_radians=False)
    x0, y0, x1, y1 = rot.bounds
    rows = []
    y = y0 + spacing / 2
    while y < y1:
        cut = rot.intersection(LineString([(x0 - 1, y), (x1 + 1, y)]))
        segs = []
        for part in getattr(cut, "geoms", [cut]):
            if part.geom_type == "LineString" and part.length > 0.3:
                xs = [c[0] for c in part.coords]
                segs.append((min(xs), max(xs), y))
        rows.append(sorted(segs))
        y += spacing
    return rows


def _row_segments_mask(mask, px_mm, angle, spacing):
    """אותו דבר לתמונה: דוגמים את המסכה לאורך קווים מקבילים."""
    h, w = mask.shape
    W, H = w * px_mm, h * px_mm
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    corners = [(0, 0), (W, 0), (0, H), (W, H)]
    rc = [(x * ca + y * sa, -x * sa + y * ca) for x, y in corners]  # סיבוב ב-(-angle)
    rx0, rx1 = min(c[0] for c in rc), max(c[0] for c in rc)
    ry0, ry1 = min(c[1] for c in rc), max(c[1] for c in rc)
    step = min(px_mm, 0.25)
    xs = np.arange(rx0, rx1, step)
    rows = []
    y = ry0 + spacing / 2
    while y < ry1:
        # חזרה לקואורדינטות התמונה
        X = xs * ca - y * sa
        Y = xs * sa + y * ca
        ix, iy = (X / px_mm).astype(int), (Y / px_mm).astype(int)
        inside = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
        on = np.zeros(len(xs), bool)
        on[inside] = mask[iy[inside], ix[inside]]
        segs = []
        if on.any():
            d = np.diff(np.concatenate([[0], on.astype(int), [0]]))
            for s, e in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
                if (e - s) * step >= 0.6:
                    segs.append((xs[s], xs[e - 1], y))
        rows.append(segs)
        y += spacing
    return rows


def _sequence_rows(rows, spacing):
    """מסדר את מקטעי השורות לרצפים "הלוך-חזור". רצף חדש מתחיל כשאין מקטע חופף בשורה הבאה."""
    left = {(i, j) for i, r in enumerate(rows) for j in range(len(r))}
    runs = []
    while left:
        i, j = min(left)
        run, forward = [], True
        while True:
            left.discard((i, j))
            a, b, y = rows[i][j]
            run.append((a, b, y, forward))
            forward = not forward
            nxt = [(jj, s) for jj, s in enumerate(rows[i + 1])
                   if (i + 1, jj) in left and s[0] < b and s[1] > a] if i + 1 < len(rows) else []
            end_x = b if run[-1][3] else a
            # השורה הבאה מתחילה בקצה הקרוב; אם הוא רחוק (למשל מעבר לחור) מתחילים רצף חדש
            cand = [(abs((s[0] if forward else s[1]) - end_x), jj) for jj, s in nxt]
            if not cand or min(cand)[0] > max(2.0, 4 * spacing):
                break
            j = min(cand)[1]
            i += 1
        runs.append(run)
    return runs


def _fill_paths(rows, angle, spacing, stitch_len):
    """הופך רצפי שורות לנתיבי תפר (רשימות נקודות במ"מ, אחרי סיבוב חזרה)."""
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    paths = []
    for run in _sequence_rows(rows, spacing):
        pts = []
        for n, (x0, x1, y, forward) in enumerate(run):
            # היסט מדורג בין שורות, כדי שנקודות הדקירה לא ייצרו קו
            off = (round(y / spacing) % 3) * stitch_len / 3
            xs = [x0]
            x = math.floor((x0 - off) / stitch_len + 1) * stitch_len + off
            while x < x1 - 0.5:
                if x > x0 + 0.5:
                    xs.append(x)
                x += stitch_len
            xs.append(x1)
            if not forward:
                xs.reverse()
            pts.extend((x, y) for x in xs)
        paths.append([(x * ca - y * sa, x * sa + y * ca) for x, y in pts])
    return paths


def _satin(line, width, spacing):
    """זיגזג סאטן לאורך קו, עם קו ריצה באמצע כבסיס (underlay)."""
    base = _resample(list(line.coords), 2.0)
    n = max(2, math.ceil(line.length / spacing))
    pts, half = [], width / 2
    for i in range(n + 1):
        d = line.length * i / n
        p = line.interpolate(d)
        q = line.interpolate(min(d + 0.2, line.length)) if d + 0.2 <= line.length else line.interpolate(d)
        r = line.interpolate(max(d - 0.2, 0))
        dx, dy = q.x - r.x, q.y - r.y
        L = math.hypot(dx, dy) or 1
        nx, ny = -dy / L, dx / L
        s = half if i % 2 == 0 else -half
        pts.append((p.x + nx * s, p.y + ny * s))
    # הבסיס הולך קדימה והסאטן חוזר אחורה, בלי תפר ארוך באמצע
    return base + pts[::-1]


def _outline_paths(geom, run_len):
    rings = []
    for p in getattr(geom, "geoms", [geom]):
        if p.geom_type == "Polygon":
            rings += [p.exterior, *p.interiors]
    return [_resample(list(r.coords), run_len) for r in rings if r.length > 1.0]


def item_paths(it, angle, density, stitch_len, run_len, outline):
    """נתיבי תפר לפריט אחד."""
    g = it["geom"]
    if it["kind"] == "line":
        w = it.get("width", 0)
        if w >= MAX_SATIN:
            it = {"kind": "fill", "geom": g.buffer(w / 2)}
            return item_paths(it, angle, density, stitch_len, run_len, outline)
        if w >= 1.2:
            return [_satin(g, w, density)]
        return [_resample(list(g.coords), run_len)]
    paths = []
    for p in getattr(g, "geoms", [g]):
        if p.geom_type != "Polygon" or p.area < 0.3:
            continue
        paths += _fill_paths(_row_segments_polygon(p, angle, density), angle, density, stitch_len)
        if outline:
            paths += _outline_paths(p, run_len)
    return paths


def _order(paths, start=(0, 0)):
    """סדר נתיבים לפי הקרוב ביותר, כדי לקצר קפיצות. אפשר להפוך נתיב."""
    left = [p for p in paths if len(p) >= 2]
    out, cur = [], start
    while left:
        best, rev, bd = 0, False, float("inf")
        for i, p in enumerate(left):
            for r, q in ((False, p[0]), (True, p[-1])):
                d = (q[0] - cur[0]) ** 2 + (q[1] - cur[1]) ** 2
                if d < bd:
                    best, rev, bd = i, r, d
        p = left.pop(best)
        p = p[::-1] if rev else p
        out.append(p)
        cur = p[-1]
    return out


# ------------------------------------------------------------------
# בניית קובץ התפרים
# ------------------------------------------------------------------

def build_pattern(blocks, size):
    """blocks: [(color_hex, [paths])]. מחזיר EmbPattern ממורכז, ביחידות של 0.1 מ"מ."""
    W, H = size
    cx, cy = W / 2, H / 2
    pat = pe.EmbPattern()
    cur, prev, first = None, None, True

    def P(pt):
        return (pt[0] - cx) * 10, (pt[1] - cy) * 10

    def lock(pt, nxt):
        # שלושה תפרים זעירים הלוך-חזור, כדי שהחוט לא ייפרם
        dx, dy = nxt[0] - pt[0], nxt[1] - pt[1]
        L = math.hypot(dx, dy) or 1
        ux, uy = dx / L * 0.4, dy / L * 0.4
        for k in (1, 0, 1, 0):
            pat.add_stitch_absolute(pe.STITCH, *P((pt[0] + ux * k, pt[1] + uy * k)))

    for bi, (color, paths) in enumerate(blocks):
        if not paths:
            continue
        pat.add_thread({"color": color, "description": color})
        if not first:
            pat.add_command(pe.COLOR_CHANGE)
        first = False
        for path in _order(paths, cur or (cx, cy)):
            jump = cur is None or math.dist(cur, path[0]) > TRIM_JUMP
            if jump:
                if cur is not None:
                    pat.add_command(pe.TRIM)
                pat.add_stitch_absolute(pe.JUMP, *P(path[0]))
                lock(path[0], path[1])
            else:
                pat.add_stitch_absolute(pe.STITCH, *P(path[0]))
            for pt in path[1:]:
                pat.add_stitch_absolute(pe.STITCH, *P(pt))
            cur, prev = path[-1], path[-2]
        if cur is not None:
            lock(cur, prev)
        pat.add_command(pe.TRIM)
    pat.add_command(pe.END)
    return pat


def pattern_stats(pat):
    stitches = jumps = trims = colors = 0
    longest = 0.0
    last = None
    for x, y, cmd in pat.stitches:
        c = cmd & pe.COMMAND_MASK
        if c == pe.STITCH:
            stitches += 1
            if last is not None:
                longest = max(longest, math.dist(last, (x, y)) / 10)
            last = (x, y)
        elif c == pe.JUMP:
            jumps += 1
            last = (x, y)
        elif c == pe.TRIM:
            trims += 1
        elif c == pe.COLOR_CHANGE:
            colors += 1
    x0, y0, x1, y1 = pat.extents() if pat.stitches else (0, 0, 0, 0)
    n_threads = max(len(pat.threadlist), colors + 1 if stitches else 0)
    return {
        "stitches": stitches, "colors": n_threads, "trims": trims, "jumps": jumps,
        "width": round(float(x1 - x0) / 10, 1), "height": round(float(y1 - y0) / 10, 1),
        "minutes": max(1, round(stitches / SPM)) if stitches else 0,
        "longest": round(longest, 1),
    }


def render_preview(pat, png_path, max_px=1400):
    """תמונת תצוגה: החוטים בצבעים שלהם על רקע בד בהיר."""
    if not pat.stitches:
        return None
    x0, y0, x1, y1 = pat.extents()
    W, H = max(x1 - x0, 1), max(y1 - y0, 1)
    pad = 40
    k = (max_px - 2 * pad) / max(W, H)
    img = Image.new("RGB", (int(W * k) + 2 * pad, int(H * k) + 2 * pad), "#ECE4DC")
    d = ImageDraw.Draw(img)
    width = max(1, round(4.5 * k))  # חוט ~0.45 מ"מ
    threads = pat.threadlist or []
    ti, last = 0, None
    pts = []

    def flush():
        if len(pts) >= 2:
            col = threads[ti].hex_color() if ti < len(threads) else "#321E2A"
            d.line(pts, fill=col, width=width, joint="curve")

    for x, y, cmd in pat.stitches:
        c = cmd & pe.COMMAND_MASK
        p = ((x - x0) * k + pad, (y - y0) * k + pad)
        if c == pe.STITCH:
            if not pts and last is not None:
                pts.append(last)
            pts.append(p)
            last = p
        else:
            flush()
            pts = []
            if c == pe.COLOR_CHANGE:
                ti += 1
                last = None
            elif c == pe.JUMP:
                last = p
            elif c == pe.TRIM:
                last = None
    flush()
    img.save(png_path)
    return png_path


def write_gcode(pat, path, z_per_stitch=10.0, flip_x=False, flip_y=True, set_origin=True):
    """G-code למכונת רקמה ביתית עם GRBL: X/Y מזיזים את החישוק, וציר Z מסובב את המחט.
    כל תפר: תנועה למקום ואז Z קדימה ב-z_per_stitch (סיבוב אחד של המחט). קפיצה: תנועה בלי Z.
    החלפת צבע: M0 (עצירה עד שלוחצים המשך). הציור ממורכז סביב 0,0."""
    sx, sy = (-1 if flip_x else 1), (-1 if flip_y else 1)
    st = pattern_stats(pat)
    threads = pat.threadlist or []
    out = ["(DigiCraft Studio embroidery G-code for GRBL)",
           f"(size {st['width']} x {st['height']} mm, {st['stitches']} stitches, {st['colors']} colors)",
           f"(Z per stitch {z_per_stitch}, flip X {flip_x}, flip Y {flip_y})",
           "(start with the needle up, over the centre of the hoop)",
           "G21", "G90"]
    if set_origin:
        out.append("G92 X0 Y0 Z0")
    if threads:
        out.append(f"(thread 1: {threads[0].hex_color()})")
    z, ti = 0.0, 0
    for x, y, cmd in pat.stitches:
        c = cmd & pe.COMMAND_MASK
        X, Y = sx * x / 10, sy * y / 10
        if c == pe.STITCH:
            z += z_per_stitch
            out.append(f"G0 X{X:.2f} Y{Y:.2f}")
            out.append(f"G0 Z{z:.2f}")
        elif c == pe.JUMP:
            out.append(f"G0 X{X:.2f} Y{Y:.2f}")
        elif c in (pe.COLOR_CHANGE, pe.STOP):
            ti += 1
            col = threads[ti].hex_color() if ti < len(threads) else "next"
            out.append(f"(change thread {ti + 1}: {col})")
            out.append("M0")
    out += ["G0 X0 Y0", "M2"]
    with open(path, "w", encoding="ascii") as fh:
        fh.write("\n".join(out) + "\n")
    return path


def export_all(pat, stem, gcode=None):
    """כותב את כל הפורמטים. מחזיר {ext: path} ונתיב ZIP של כולם. gcode: הגדרות ל-write_gcode."""
    paths = {}
    for ext, _label in FORMATS:
        p = f"{stem}.{ext}"
        if ext == "gcode":
            write_gcode(pat, p, **(gcode or {}))
        else:
            pe.write(pat, p)
        paths[ext] = p
    zpath = f"{stem}_all.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for ext, p in paths.items():
            z.write(p, f"design.{ext}")
    return paths, zpath


# ------------------------------------------------------------------
# נקודות כניסה
# ------------------------------------------------------------------

def knockout(items):
    """צורה ממולאת שמכוסה בצורה ממולאת מאוחרת יותר נחתכת, כדי שלא ייתפרו שתי שכבות חוט זו על זו."""
    cover, out = None, []
    for it in reversed(items):
        if it["kind"] == "fill":
            g = it["geom"]
            if cover is not None:
                g = g.difference(cover).buffer(0)
            cover = it["geom"] if cover is None else unary_union([cover, it["geom"]])
            if g.is_empty or g.area < 0.3:
                continue
            it = dict(it, geom=g)
        out.append(it)
    return out[::-1]


def from_svg(svg, width_mm=90.0, angle=45.0, density=0.4, stitch_len=3.0, run_len=2.5, outline=True):
    items, skipped = read_svg(svg)
    items, size = scale_items(items, width_mm)
    items = knockout(items)
    order, blocks = [], {}
    for it in items:
        if it["color"] not in blocks:
            order.append(it["color"])
            blocks[it["color"]] = []
        blocks[it["color"]] += item_paths(it, angle, density, stitch_len, run_len, outline)
    pat = build_pattern([(c, blocks[c]) for c in order], size)
    return pat, {"skipped": skipped, "shapes": len(items)}


def _quantize(img, n_colors):
    """מצמצם לצבעים מעטים. צבעים כמעט זהים מאוחדים, והשוליים המטושטשים בין צבעים מנוקים."""
    from PIL import ImageFilter
    q = img.convert("RGB").quantize(colors=n_colors, method=Image.Quantize.FASTOCTREE, kmeans=3)
    q = q.filter(ImageFilter.ModeFilter(5))
    pal = q.getpalette()[: 3 * n_colors]
    rgb = [tuple(pal[3 * i:3 * i + 3]) for i in range(len(pal) // 3)]
    labels = np.array(q)
    # איחוד צבעים קרובים
    remap = list(range(len(rgb)))
    for i in range(len(rgb)):
        for j in range(i):
            if remap[j] == j and math.dist(rgb[i], rgb[j]) < 40:
                remap[i] = j
                break
    labels = np.array(remap)[labels]
    colors = ["#%02x%02x%02x" % c for c in rgb]
    return labels, colors


def from_image(path, width_mm=90.0, angle=45.0, density=0.4, stitch_len=3.0, run_len=2.5, outline=True,
               n_colors=4, skip_background=True):
    from skimage import measure
    img = photo.open_photo(path)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img)
    img = img.convert("RGB")
    # רזולוציה: כ-0.25 מ"מ לפיקסל, וזה מספיק לרקמה. מצמצמים צבעים לפני ההגדלה/הקטנה הסופית
    if max(img.size) > 1600:
        img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    labels, colors = _quantize(img, n_colors)
    border = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    bg_label = int(np.bincount(border).argmax()) if skip_background else -1
    if bg_label >= 0:
        cnt = np.bincount(labels.ravel(), minlength=len(colors))
        for lab in np.nonzero(cnt < 0.004 * labels.size)[0]:
            labels[labels == lab] = bg_label  # צבעים זניחים (רעש, שוליים) נחשבים רקע
        # חותכים לגבולות הציור, כדי שהרוחב שנבחר יהיה רוחב הרקמה עצמה
        ys, xs = np.nonzero(labels != bg_label)
        if len(xs):
            labels = labels[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    target_w = int(min(1200, max(80, width_mm / 0.25)))
    h = max(1, round(labels.shape[0] * target_w / labels.shape[1]))
    labels = np.array(Image.fromarray(labels.astype(np.uint8)).resize((target_w, h), Image.Resampling.NEAREST))
    px = width_mm / target_w
    # מהשטח הגדול לקטן, כך שפרטים קטנים נתפרים מעל
    counts = np.bincount(labels.ravel(), minlength=len(colors))
    blocks = []
    for lab in sorted(range(len(colors)), key=lambda i: -counts[i]):
        if lab == bg_label or counts[lab] < 0.004 * labels.size or counts[lab] * px * px < 2.0:
            continue
        mask = labels == lab
        paths = _fill_paths(_row_segments_mask(mask, px, angle, density), angle, density, stitch_len)
        if outline:
            for c in measure.find_contours(np.pad(mask, 1).astype(float), 0.5):
                pts = [((x - 1 + 0.5) * px, (y - 1 + 0.5) * px) for y, x in c]
                if LineString(pts).length > 3.0:
                    line = LineString(pts).simplify(px * 0.7)
                    paths.append(_resample(list(line.coords), run_len))
        if paths:
            blocks.append((colors[lab], paths))
    if not blocks:
        raise ValueError("no shapes")
    pat = build_pattern(blocks, (width_mm, h * px))
    return pat, {"skipped": 0, "shapes": len(blocks)}


def read_file(path):
    pat = pe.read(path)
    if pat is None or not pat.stitches:
        raise ValueError("unreadable")
    return pat
