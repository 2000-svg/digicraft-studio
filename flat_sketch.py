"""מצילום לשרטוט קווי (בהשראת croqi).

מצלמים חפץ או בגד שמונח שטוח על רקע חלק, ומקבלים שרטוט וקטורי נקי:
קו מתאר, קווים פנימיים (תפרים, כיסים, צווארון), ואפשרות לסימטריה ימין־שמאל.
כשנותנים את הרוחב האמיתי, הקובץ יוצא במילימטרים אמיתיים, ואז אפשר גם:
תוספת תפר מסביב, חצי גזרה על קפל, וקובץ DXF. אלה הבסיס לגזרות תפירה.

עובד בלי בינה מלאכותית: הפרדה מהרקע לפי צבע, וזיהוי קצוות בתוך החפץ.
"""
import math

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as ndi
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, box
from shapely.ops import unary_union
from skimage import color, feature, filters, measure, morphology

MAX_SIDE = 1100            # עיבוד בגודל קבוע: מהיר בשרת הקטן, ומספיק לשרטוט
DEFAULT_WIDTH_MM = 200     # כשלא יודעים את הגודל האמיתי

SYMMETRY = {"none": "בלי", "left": "לפי הצד השמאלי", "right": "לפי הצד הימני"}
DETAIL = {
    "none": None,
    "few": {"k": 14, "min_len": 0.06},     # k: כמה בולט הקו צריך להיות; אורך מינימלי כחלק מהרוחב
    "normal": {"k": 9, "min_len": 0.035},
    "many": {"k": 6, "min_len": 0.02},
}
SMOOTH = {"low": 1.0, "normal": 2.2, "high": 4.0}  # טשטוש המסכה לפני הקו (בפיקסלים)

COLORS = {"outline": "#000000", "inner": "#1F5FD6", "seam": "#B0173A", "center": "#8A8A8A"}
LAYER_NAMES = {"outline": "קו מתאר", "inner": "קווים פנימיים", "seam": "תוספת תפר", "center": "קו אמצע"}


# ---------------- קריאה והפרדה מהרקע ----------------

def load_image(path):
    """מחזיר (RGB float 0..1, מסכת שקיפות או None), אחרי סיבוב לפי EXIF והקטנה."""
    img = ImageOps.exif_transpose(Image.open(path))
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    alpha = None
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = np.asarray(img.convert("RGBA"))
        a = rgba[..., 3]
        if a.min() < 128 <= a.max():
            alpha = a >= 128
        # רקע שקוף נראה כלבן, כדי שהקצוות לא יתבלבלו
        rgb = rgba[..., :3].astype(float) / 255
        rgb = rgb * (a[..., None] / 255) + (1 - a[..., None] / 255)
        return rgb, alpha
    return np.asarray(img.convert("RGB")).astype(float) / 255, None


def object_mask(rgb, alpha=None):
    """מסכה של החפץ: מה ששונה בצבע מהרקע שבשולי התמונה. החלק הגדול ביותר בלבד."""
    if alpha is not None:
        mask = alpha
    else:
        lab = color.rgb2lab(rgb)
        h, w = lab.shape[:2]
        b = max(3, min(h, w) // 40)
        border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3),
                                 lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
        bg = np.median(border, axis=0)
        # רקע עם מעבר אור: משווים לרקע המקומי לפי שורה, לא רק לממוצע
        dist = np.linalg.norm(lab - bg, axis=2)
        spread = np.percentile(np.linalg.norm(border - bg, axis=1), 95)
        dist = filters.gaussian(dist, 1.5)
        try:
            t = filters.threshold_otsu(dist)
        except ValueError:
            t = 0
        t = max(t, spread * 1.6, 6.0)
        mask = dist > t
    mask = ndi.binary_closing(np.pad(mask, 6), morphology.disk(3))[6:-6, 6:-6]
    mask = ndi.binary_fill_holes(mask)
    mask = ndi.binary_opening(mask, morphology.disk(2))
    lab_img, n = ndi.label(mask)
    if n == 0:
        raise ValueError("no object")
    sizes = ndi.sum(mask, lab_img, range(1, n + 1))
    big = int(np.argmax(sizes)) + 1
    mask = lab_img == big
    if mask.sum() < 0.01 * mask.size:
        raise ValueError("object too small")
    # חפץ שממלא כמעט את כל התמונה: כנראה לא הצלחנו להפריד מהרקע
    if mask.sum() > 0.97 * mask.size:
        raise ValueError("no background")
    return mask


# ---------------- קווים ----------------

def _largest_polygon(geom):
    if isinstance(geom, MultiPolygon):
        geom = max(geom.geoms, key=lambda g: g.area)
    return geom if isinstance(geom, Polygon) and not geom.is_empty else None


def outline_polygon(mask, smooth_px):
    soft = filters.gaussian(mask.astype(float), smooth_px) if smooth_px > 0 else mask.astype(float)
    padded = np.pad(soft, 2)
    contours = measure.find_contours(padded, 0.5)
    if not contours:
        raise ValueError("no contour")
    best = max(contours, key=len)
    pts = [(c - 2, r - 2) for r, c in best]       # (x, y)
    poly = Polygon(pts).buffer(0)
    poly = _largest_polygon(poly)
    if poly is None:
        raise ValueError("bad contour")
    # חורים (למשל ידית של תיק) נשמרים, רק קטנטנים נזרקים
    holes = [h for h in poly.interiors if Polygon(h).area > 0.002 * poly.area]
    poly = Polygon(poly.exterior, holes)
    return poly.simplify(0.5 + smooth_px * 0.25, preserve_topology=True)


def _trace_edges(edges):
    """הופך פיקסלים של קצוות (קו ברוחב פיקסל) לרצפים של נקודות."""
    ys, xs = np.nonzero(edges)
    pts = set(zip(xs.tolist(), ys.tolist()))
    nb = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]

    def neigh(p):
        return [(p[0] + dx, p[1] + dy) for dx, dy in nb if (p[0] + dx, p[1] + dy) in pts]

    deg = {p: len(neigh(p)) for p in pts}
    seen = set()
    lines = []
    # קודם מתחילים מקצוות של קווים, ואחר כך מלולאות סגורות
    for start in sorted(pts, key=lambda p: deg[p] != 1):
        if start in seen:
            continue
        path = [start]
        seen.add(start)
        cur = start
        while True:
            nxt = [q for q in neigh(cur) if q not in seen]
            if not nxt:
                break
            # עדיפות לשכן ישר (לא באלכסון), כדי לא לדלג על פינות
            nxt.sort(key=lambda q: abs(q[0] - cur[0]) + abs(q[1] - cur[1]))
            cur = nxt[0]
            seen.add(cur)
            path.append(cur)
        if len(path) >= 2:
            lines.append(path)
    return lines


def inner_lines(rgb, mask, level, width_px):
    """קווים פנימיים: תפרים, כיסים, צווארון. מחפשים "רכסים" (קווים דקים כהים או בהירים)
    ולא כל שינוי צבע, כדי שהבד, הקמטים והרעש של המצלמה לא ייכנסו לשרטוט."""
    cfg = DETAIL.get(level)
    if not cfg:
        return []
    gray = color.rgb2gray(rgb)
    s = max(1.0, width_px / 500)
    # הרחק מהקו החיצוני: אחרת שפת החפץ עצמה נראית כמו "קו" ויוצא קו כפול
    edge_gap = max(6.0, width_px * 0.012 + 4 * s)
    inside = ndi.distance_transform_edt(mask) > edge_gap
    if inside.sum() < 50:
        return []
    sig = [s * 1.0, s * 1.8, s * 2.6]
    ridge = np.maximum(filters.sato(gray, sigmas=sig, black_ridges=True),
                       0.45 * filters.sato(gray, sigmas=sig, black_ridges=False))
    vals = ridge[inside]
    med = np.median(vals)
    mad = np.median(np.abs(vals - med)) + 1e-9
    hi = med + cfg["k"] * 1.4826 * mad
    lo = med + cfg["k"] * 0.55 * 1.4826 * mad
    lines_mask = filters.apply_hysteresis_threshold(np.where(inside, ridge, 0), lo, hi)
    # קו כהה ועבה יוצא כרצועה עם חורים; סוגרים וממלאים, כדי שהשלד יהיה קו אחד ולא לולאה
    lines_mask = ndi.binary_closing(lines_mask, morphology.disk(max(1, round(s))))
    lines_mask = morphology.remove_small_holes(lines_mask, max_size=int((6 * s) ** 2))
    lines_mask = morphology.remove_small_objects(lines_mask, max_size=int(cfg["min_len"] * width_px), connectivity=2)
    edges = morphology.skeletonize(lines_mask)
    min_len = cfg["min_len"] * width_px
    out = []
    for path in _trace_edges(edges):
        ls = LineString(path)
        if ls.length < min_len:
            continue
        ls = ls.simplify(1.2)
        if ls.length >= min_len:
            out.append(ls)
    # לא יותר מ-300 קווים, הארוכים קודם: שרטוט ולא רעש
    out.sort(key=lambda l: -l.length)
    return out[:300]


def _mirror_half(poly, lines, axis, side):
    """משאיר צד אחד ומשקף אותו לצד השני."""
    minx, miny, maxx, maxy = poly.bounds
    pad = (maxx - minx) + 10
    keep = box(minx - pad, miny - pad, axis, maxy + pad) if side == "left" else box(axis, miny - pad, maxx + pad, maxy + pad)
    half = poly.intersection(keep)
    mirrored = affinity.scale(half, xfact=-1, yfact=1, origin=(axis, 0))
    whole = _largest_polygon(unary_union([half, mirrored]).buffer(0.01).buffer(-0.01))
    new_lines = []
    for ln in lines:
        part = ln.intersection(keep)
        for g in getattr(part, "geoms", [part]):
            if isinstance(g, LineString) and g.length > 1:
                new_lines.append(g)
                new_lines.append(affinity.scale(g, xfact=-1, yfact=1, origin=(axis, 0)))
    return whole or poly, new_lines, half, keep


# ---------------- פלט ----------------

def _fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _ring_d(coords):
    pts = list(coords)
    return "M" + " L".join(f"{_fmt(x)},{_fmt(y)}" for x, y in pts) + " Z"


def _line_d(coords):
    return "M" + " L".join(f"{_fmt(x)},{_fmt(y)}" for x, y in coords)


def _poly_d(geom):
    parts = []
    for p in getattr(geom, "geoms", [geom]):
        if isinstance(p, Polygon) and not p.is_empty:
            parts.append(_ring_d(p.exterior.coords))
            parts += [_ring_d(r.coords) for r in p.interiors]
    return " ".join(parts)


def _open_paths(geom):
    """קווים פתוחים מתוך צורה (לחצי גזרה: בלי הקו שעל הקפל)."""
    if isinstance(geom, (LineString,)):
        return [list(geom.coords)]
    if isinstance(geom, MultiLineString):
        return [list(g.coords) for g in geom.geoms]
    return []


def build(path, width_mm=0, symmetry="none", detail="normal", smooth="normal",
          seam_mm=0, half=False, margin_mm=10):
    """הפונקציה הראשית. מחזירה מילון עם svg, dxf ונתונים."""
    rgb, alpha = load_image(path)
    mask = object_mask(rgb, alpha)
    poly = outline_polygon(mask, SMOOTH.get(smooth, SMOOTH["normal"]))
    minx, miny, maxx, maxy = poly.bounds
    w_px = maxx - minx
    lines = inner_lines(rgb, mask, detail, w_px)
    lines = [l.intersection(poly.buffer(-1)) for l in lines]
    lines = [g for l in lines for g in getattr(l, "geoms", [l]) if isinstance(g, LineString) and g.length > 2]

    # ציר הסימטריה: מרכז המסה של החפץ (יציב יותר ממרכז המלבן כששרוול אחד מקופל)
    axis = poly.centroid.x
    if half and symmetry == "none":
        symmetry = "left"
    half_poly = None
    if symmetry in ("left", "right"):
        poly, lines, half_poly, keep = _mirror_half(poly, lines, axis, symmetry)

    real = width_mm and width_mm > 0
    minx, miny, maxx, maxy = poly.bounds
    scale = (float(width_mm) if real else DEFAULT_WIDTH_MM) / (maxx - minx)

    def to_mm(g):
        return affinity.scale(affinity.translate(g, -minx, -miny), scale, scale, origin=(0, 0))

    poly_mm = to_mm(poly)
    lines_mm = [to_mm(l) for l in lines]
    axis_mm = (axis - minx) * scale
    height_mm = (maxy - miny) * scale
    full_w = (maxx - minx) * scale

    shape = poly_mm
    fold = None
    if half:
        side = symmetry
        cut = box(-1, -1, axis_mm, height_mm + 1) if side == "left" else box(axis_mm, -1, full_w + 1, height_mm + 1)
        shape = _largest_polygon(poly_mm.intersection(cut)) or poly_mm
        lines_mm = [g for l in lines_mm for g in getattr(l.intersection(cut), "geoms", [l.intersection(cut)])
                    if isinstance(g, LineString) and g.length > 0.5]
        fold = ((axis_mm, 0), (axis_mm, height_mm))

    seam = None
    if seam_mm and seam_mm > 0:
        seam = shape.buffer(float(seam_mm), join_style=2, mitre_limit=2.5)
        if half:
            # על הקפל אין תוספת תפר
            seam_cut = (box(-seam_mm - 5, -seam_mm - 5, axis_mm, height_mm + seam_mm + 5) if symmetry == "left"
                        else box(axis_mm, -seam_mm - 5, full_w + seam_mm + 5, height_mm + seam_mm + 5))
            seam = seam.intersection(seam_cut)

    # הזזה כך שהכול בתוך הדף עם שוליים
    everything = [shape] + ([seam] if seam is not None else [])
    bx0, by0, bx1, by1 = unary_union(everything).bounds
    dx, dy = margin_mm - bx0, margin_mm - by0
    mv = lambda g: affinity.translate(g, dx, dy)
    shape, lines_mm = mv(shape), [mv(l) for l in lines_mm]
    seam = mv(seam) if seam is not None else None
    ax = axis_mm + dx
    top, bottom = dy, height_mm + dy
    page_w = (bx1 - bx0) + 2 * margin_mm
    page_h = (by1 - by0) + 2 * margin_mm

    # הקו החיצוני: בחצי גזרה, הצד שעל הקפל לא נחתך, אז הוא יוצא כקו פתוח
    if half:
        boundary = shape.exterior.difference(LineString([(ax, top - 1), (ax, bottom + 1)]).buffer(0.05))
        outline_paths = [list(g.coords) for g in getattr(boundary, "geoms", [boundary]) if isinstance(g, LineString)]
        outline_closed = []
    else:
        outline_paths = []
        outline_closed = [shape]
    holes = [list(r.coords) for r in shape.interiors] if half else []

    seam_paths = []
    if seam is not None:
        if half:
            sb = seam.boundary.difference(LineString([(ax, -1e4), (ax, 1e4)]).buffer(0.05))
            seam_paths = [list(g.coords) for g in getattr(sb, "geoms", [sb]) if isinstance(g, LineString)]
        else:
            seam_paths = None   # סגור, נכתב כצורה

    # ---- SVG ----
    sw = 0.35
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'width="{_fmt(page_w)}mm" height="{_fmt(page_h)}mm" viewBox="0 0 {_fmt(page_w)} {_fmt(page_h)}">']

    def layer(key, body):
        out.append(f'<g id="{key}" inkscape:groupmode="layer" inkscape:label="{LAYER_NAMES[key]}" fill="none" '
                   f'stroke="{COLORS[key]}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">')
        out.extend(body)
        out.append("</g>")

    if seam is not None:
        if seam_paths is None:
            layer("seam", [f'<path d="{_poly_d(seam)}"/>'])
        else:
            layer("seam", [f'<path d="{_line_d(p)}"/>' for p in seam_paths])
    body = [f'<path d="{_poly_d(g)}"/>' for g in outline_closed]
    body += [f'<path d="{_line_d(p)}"/>' for p in outline_paths]
    body += [f'<path d="{_ring_d(h)}"/>' for h in holes]
    layer("outline", body)
    if lines_mm:
        layer("inner", [f'<path d="{_line_d(l.coords)}"/>' for l in lines_mm])
    center_body = [f'<path d="M{_fmt(ax)},{_fmt(top)} L{_fmt(ax)},{_fmt(bottom)}" stroke-dasharray="4 2"/>']
    fs = max(3.0, min(8.0, page_w / 40))
    label = "FOLD" if half else "CENTER"
    center_body.append(f'<text x="{_fmt(ax + (-1.5 if symmetry != "right" or not half else 1.5))}" y="{_fmt((top + bottom) / 2)}" '
                       f'font-family="sans-serif" font-size="{_fmt(fs)}" fill="{COLORS["center"]}" stroke="none" '
                       f'text-anchor="middle" transform="rotate(-90 {_fmt(ax - 1.5)} {_fmt((top + bottom) / 2)})">{label}</text>')
    if symmetry in ("left", "right") or half:
        layer("center", center_body)
    out.append("</svg>")
    svg = "\n".join(out)

    # ---- DXF ----
    dxf_layers = {"OUTLINE": [], "SEAM": [], "INNER": [], "CENTER": []}
    for g in outline_closed:
        dxf_layers["OUTLINE"].append((list(g.exterior.coords), True))
        dxf_layers["OUTLINE"] += [(list(r.coords), True) for r in g.interiors]
    dxf_layers["OUTLINE"] += [(p, False) for p in outline_paths] + [(h, True) for h in holes]
    if seam is not None:
        if seam_paths is None:
            for p in getattr(seam, "geoms", [seam]):
                dxf_layers["SEAM"].append((list(p.exterior.coords), True))
        else:
            dxf_layers["SEAM"] += [(p, False) for p in seam_paths]
    dxf_layers["INNER"] += [(list(l.coords), False) for l in lines_mm]
    if symmetry in ("left", "right") or half:
        dxf_layers["CENTER"].append(([(ax, top), (ax, bottom)], False))
    dxf = to_dxf(dxf_layers, page_h)

    shape_w = shape.bounds[2] - shape.bounds[0]
    return {
        "svg": svg, "dxf": dxf,
        "width": round(full_w, 1), "height": round(height_mm, 1),
        "piece_width": round(shape_w, 1),
        "page_w": round(page_w, 1), "page_h": round(page_h, 1),
        "lines": len(lines_mm), "real_size": bool(real),
        "symmetry": symmetry, "half": bool(half), "seam_mm": float(seam_mm or 0),
        "area_cm2": round(shape.area / 100, 1),
    }


def to_dxf(layers, page_h):
    """DXF פשוט (R12) במילימטרים: LightBurn, Inkscape, Illustrator ותוכנות גזרות פותחות אותו.
    ב-DXF ציר Y עולה למעלה, אז הופכים."""
    colors = {"OUTLINE": 7, "SEAM": 1, "INNER": 5, "CENTER": 8}
    out = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "4", "0", "ENDSEC",
           "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70", str(len(layers))]
    for name in layers:
        out += ["0", "LAYER", "2", name, "70", "0", "62", str(colors.get(name, 7)), "6", "CONTINUOUS"]
    out += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for name, items in layers.items():
        for pts, closed in items:
            if closed and len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) < 2:
                continue
            out += ["0", "POLYLINE", "8", name, "66", "1", "70", "1" if closed else "0",
                    "10", "0", "20", "0", "30", "0"]
            for x, y in pts:
                out += ["0", "VERTEX", "8", name, "10", f"{x:.3f}", "20", f"{page_h - y:.3f}", "30", "0"]
            out += ["0", "SEQEND", "8", name]
    out += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(out) + "\n"
