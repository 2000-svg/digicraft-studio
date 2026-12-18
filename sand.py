"""
חדר חול: תמונה שמתפרקת לנקודות (בהשראת Gather של DAO).

שני כלים בצד השרת:
  * נקודות וקווים: ענן נקודות לפי כהות התמונה (stippling), קווים בין נקודות שכנות,
    SVG במ"מ ללייזר (נקודות וקווים בשכבות נפרדות) ו-STL של "פינים" בגבהים להדפסה.
  * פיזור חול: אותה תמונה, אבל צד אחד של קו "נושב" ומתפזר לחול, כמו רגע קפוא.

הסרטון לאינסטגרם רץ כולו בדפדפן (static/sand_video.js).
"""
import math

import numpy as np
import PIL.Image
from scipy.spatial import cKDTree

import relief_brush

MAX_POINTS = 20000
MAX_STL_POINTS = 8000
WORK_SIDE = 420            # הצד הארוך של התמונה בזמן החישוב (מספיק לפיזור הנקודות)
INK = "#321E2A"            # צבע הטקסט של האתר
LINE = "#A1716E"
ACCENT = "#B0173A"
PAPER_BLACK = "#141417"

LINK_MODES = {"none": "בלי קווים", "near": "קווים לשכנות קרובות", "web": "רשת צפופה"}
SIZE_MODES = {"dark": "גדולות יותר באזורים כהים", "even": "כולן באותו גודל"}
COLOR_MODES = {"ink": "צבע אחד", "image": "הצבעים של התמונה", "accent": "אדום שפתון"}


# ------------------------------------------------------------------
# קריאת התמונה
# ------------------------------------------------------------------

def load(img, invert=False, contrast=1.0):
    """
    PIL.Image -> (density [h,w] 0..1, rgb [h,w,3] uint8).
    density גבוה = כאן יהיו הרבה נקודות: מה שלא דומה לרקע. רקע בהיר (או שקוף) -> האזורים הכהים,
    רקע כהה -> האזורים הבהירים. invert הופך.
    """
    img = img.convert("RGBA")
    s = WORK_SIDE / float(max(img.size))
    if s < 1:
        img = img.resize((max(8, round(img.width * s)), max(8, round(img.height * s))), PIL.Image.LANCZOS)
    a = np.asarray(img, dtype=np.float32) / 255.0
    alpha = a[..., 3:4]
    rgb = a[..., :3] * alpha + (1 - alpha)          # שקוף = נייר לבן
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    border = np.concatenate([lum[0], lum[-1], lum[:, 0], lum[:, -1]])
    light_bg = float(np.median(border)) >= 0.5
    d = 1.0 - lum if light_bg else lum
    if invert:
        d = 1.0 - d
    # מנרמלים כדי שגם תמונה אפורה וחלשה תיתן ניגוד, ואז ניגודיות לפי בחירה
    lo, hi = np.percentile(d, 1), np.percentile(d, 99.5)
    d = np.clip((d - lo) / max(hi - lo, 1e-3), 0, 1)
    d = d ** (1.0 / max(contrast, 0.2))
    d[d < 0.04] = 0          # נייר ריק נשאר ריק
    return d.astype(np.float32), (np.clip(rgb, 0, 1) * 255).astype(np.uint8)


def readable(rgb, black):
    """צבעים שנבלעים בנייר (כהה על שחור, בהיר על לבן) מקבלים גוון שרואים."""
    c = rgb.astype(np.float32)
    lum = c @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    if black:
        t = np.clip((110 - lum) / 110, 0, 1)[:, None] * 0.8
        tgt = np.array([249, 244, 241], dtype=np.float32)
    else:
        t = np.clip((lum - 170) / 85, 0, 1)[:, None] * 0.8
        tgt = np.array([50, 30, 42], dtype=np.float32)
    return (c + (tgt - c) * t).astype(np.uint8)


def stipple(density, n, seed=1, iterations=10):
    """
    פיזור n נקודות לפי צפיפות (weighted Voronoi stippling).
    מחזיר מערך [n,2] בפיקסלים של density (x, y).
    """
    h, w = density.shape
    rng = np.random.default_rng(seed)
    flat = density.ravel().astype(np.float64)
    total = flat.sum()
    if total <= 0:
        raise ValueError("empty image")
    n = int(max(10, min(n, MAX_POINTS, (flat > 0).sum())))
    idx = rng.choice(flat.size, size=n, replace=False, p=flat / total)
    pts = np.stack([idx % w, idx // w], 1).astype(np.float64) + rng.random((n, 2))
    # כל פיקסל עם משקל מושך את הנקודה הקרובה אליו; כמה סבבים מסדרים את הנקודות יפה
    ys, xs = np.nonzero(density > 0)
    wgt = density[ys, xs].astype(np.float64)
    pix = np.stack([xs + 0.5, ys + 0.5], 1)
    for _ in range(iterations):
        _d, near = cKDTree(pts).query(pix, workers=-1)
        m = np.bincount(near, weights=wgt, minlength=n)
        cx = np.bincount(near, weights=wgt * pix[:, 0], minlength=n)
        cy = np.bincount(near, weights=wgt * pix[:, 1], minlength=n)
        ok = m > 0
        pts[ok, 0] = cx[ok] / m[ok]
        pts[ok, 1] = cy[ok] / m[ok]
    return pts


def sample_at(arr, pts):
    h, w = arr.shape[:2]
    xi = np.clip(pts[:, 0].astype(int), 0, w - 1)
    yi = np.clip(pts[:, 1].astype(int), 0, h - 1)
    return arr[yi, xi]


def links(pts, mode="near"):
    """קווים בין שכנות. מחזיר מערך [m,2] של זוגות אינדקסים (בלי כפילויות)."""
    if mode == "none" or len(pts) < 3:
        return np.zeros((0, 2), dtype=int)
    k, reach = (2, 1.6) if mode == "near" else (4, 2.4)
    tree = cKDTree(pts)
    dist, nb = tree.query(pts, k=k + 1)
    spacing = np.median(dist[:, 1])
    pairs = []
    for j in range(1, k + 1):
        ok = dist[:, j] <= spacing * reach
        a = np.nonzero(ok)[0]
        pairs.append(np.stack([a, nb[ok, j]], 1))
    p = np.sort(np.concatenate(pairs), axis=1)
    return np.unique(p, axis=0)


# ------------------------------------------------------------------
# נקודות וקווים
# ------------------------------------------------------------------

def dots(img, n_points=4000, width_mm=150.0, dot_min_mm=0.3, dot_max_mm=1.2, size_mode="dark",
         link_mode="near", invert=False, contrast=1.0, seed=1):
    """מחשב את הנקודות. מחזיר dict עם הכול במ"מ."""
    density, rgb = load(img, invert=invert, contrast=contrast)
    h, w = density.shape
    pts = stipple(density, n_points, seed=seed)
    d = sample_at(density, pts)
    scale = width_mm / float(w)
    lo, hi = sorted((float(dot_min_mm), float(dot_max_mm)))
    # נקודות לא נוגעות זו בזו: הגודל המקסימלי מוגבל לפי המרחק בין שכנות
    gap = float(np.median(cKDTree(pts).query(pts, k=2)[0][:, 1])) * scale if len(pts) > 2 else hi
    capped = hi > gap * 0.9
    if capped:
        hi = max(gap * 0.9, 0.05)
        lo = min(lo, hi)
    if size_mode == "even":
        dia = np.full(len(pts), hi)
    else:
        dia = lo + (hi - lo) * np.clip(d, 0, 1)
    return {
        "xy": pts * scale, "dia": dia, "dark": d, "rgb": sample_at(rgb, pts),
        "links": links(pts, link_mode), "width": width_mm, "height": h * scale,
        "capped": round(hi, 2) if capped else None, "gap": round(gap, 2),
    }


def _f(v):
    return f"{v:.3f}".rstrip("0").rstrip(".")


def _svg_open(w, h, bg=None):
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{_f(w)}mm" height="{_f(h)}mm" '
         f'viewBox="0 0 {_f(w)} {_f(h)}">\n')
    if bg:
        s += f'<rect id="paper" width="{_f(w)}" height="{_f(h)}" fill="{bg}"/>\n'
    return s


def _dots_group(xy, dia, fill=None, colors=None, gid="dots"):
    out = [f'<g id="{gid}"' + (f' fill="{fill}"' if fill else "") + ">"]
    for i, ((x, y), d) in enumerate(zip(xy, dia)):
        c = f' fill="#{colors[i][0]:02x}{colors[i][1]:02x}{colors[i][2]:02x}"' if colors is not None else ""
        out.append(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(d / 2)}"{c}/>')
    out.append("</g>")
    return "\n".join(out) + "\n"


def _links_group(xy, pairs, stroke=LINE, width=0.15):
    if not len(pairs):
        return ""
    d = " ".join(f"M{_f(xy[a][0])} {_f(xy[a][1])}L{_f(xy[b][0])} {_f(xy[b][1])}" for a, b in pairs)
    return (f'<g id="links" fill="none" stroke="{stroke}" stroke-width="{_f(width)}" stroke-linecap="round">'
            f'<path d="{d}"/></g>\n')


def dots_svgs(r, line_mm=0.15):
    """שלושה קבצים: הכול יחד, רק נקודות, רק קווים (או None כשאין קווים).
    לנקודות ולקווים צבעים שונים, כך ש-LightBurn פותח אותם כשתי שכבות."""
    w, h = r["width"], r["height"]
    dots_g = _dots_group(r["xy"], r["dia"], fill=INK)
    links_g = _links_group(r["xy"], r["links"], width=line_mm)
    both = _svg_open(w, h) + links_g + dots_g + "</svg>\n"
    only_dots = _svg_open(w, h) + dots_g + "</svg>\n"
    only_links = (_svg_open(w, h) + links_g + "</svg>\n") if links_g else None
    return both, only_dots, only_links


def pins_mesh(r, base_mm=1.2, pin_min_mm=0.6, pin_max_mm=3.0, min_dia_mm=0.8, sides=8, margin_mm=3.0):
    """
    לוח עם "פינים" עגולים: כל נקודה הופכת לעמוד, וגובהו לפי הכהות.
    כל עמוד הוא גוף סגור שיושב קצת בתוך הלוח, ו-Bambu Studio מאחד אותם.
    מחזיר (משולשים [n,3,3], נתונים).
    """
    xy, dia, dark = r["xy"], r["dia"], r["dark"]
    if len(xy) > MAX_STL_POINTS:
        keep = np.argsort(-dark)[:MAX_STL_POINTS]
        xy, dia, dark = xy[keep], dia[keep], dark[keep]
    dia = np.maximum(dia, min_dia_mm)
    W, H = r["width"] + 2 * margin_mm, r["height"] + 2 * margin_mm
    # Y הפוך: בתמונה למטה זה Y גדל, בהדפסה למעלה
    cx = xy[:, 0] + margin_mm
    cy = H - (xy[:, 1] + margin_mm)
    top = base_mm + pin_min_mm + (pin_max_mm - pin_min_mm) * np.clip(dark, 0, 1)
    bot = np.full(len(xy), base_mm * 0.5)

    ang = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    rad = dia[:, None] / 2
    px, py = cx[:, None] + rad * ca, cy[:, None] + rad * sa          # [n, sides]
    n = len(xy)
    nxt = (np.arange(sides) + 1) % sides

    def P(x, y, z):
        return np.stack([x, y, np.broadcast_to(z, x.shape)], -1)

    lo_ring = P(px, py, bot[:, None])
    hi_ring = P(px, py, top[:, None])
    c_lo = np.stack([cx, cy, bot], -1)[:, None, :].repeat(sides, 1)
    c_hi = np.stack([cx, cy, top], -1)[:, None, :].repeat(sides, 1)
    tris = [
        np.stack([c_hi, hi_ring, hi_ring[:, nxt]], 2),                 # מכסה
        np.stack([c_lo, lo_ring[:, nxt], lo_ring], 2),                 # תחתית
        np.stack([lo_ring, lo_ring[:, nxt], hi_ring[:, nxt]], 2),      # דפנות
        np.stack([lo_ring, hi_ring[:, nxt], hi_ring], 2),
    ]
    pins = np.concatenate([t.reshape(-1, 3, 3) for t in tris])
    plate = _box(0, 0, 0, W, H, base_mm)
    st = {"pins": n, "width": round(W, 1), "depth": round(H, 1), "height": round(float(top.max()), 2),
          "min_dia": round(float(dia.min()), 2)}
    return np.concatenate([plate, pins]).astype(np.float32), st


def _box(x0, y0, z0, x1, y1, z1):
    v = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                  [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], dtype=np.float32)
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
         (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return v[np.array(f)]


def to_stl(tris):
    return relief_brush.to_stl(tris, name=b"DigiCraft sand pins")


# ------------------------------------------------------------------
# פיזור חול
# ------------------------------------------------------------------

def drift(img, n_points=9000, width_mm=200.0, angle=90.0, position=0.0, strength=0.6, scatter=0.5,
          fade=0.6, paper="white", color_mode="ink", dot_mm=0.7, seed=1):
    """
    angle: לאן החול עף. 0 = שמאלה, 90 = למעלה, 180 = ימינה, 270 = למטה.
    position: הזזת הקו מהמרכז, -1..1. strength: כמה רחוק החול עף. scatter: כמה הוא מתפזר לצדדים.
    fade: כמה מהחול נעלם בדרך.
    """
    black = paper == "black"
    density, rgb = load(img, contrast=1.0)
    h, w = density.shape
    pts = stipple(density, n_points, seed=seed, iterations=6)
    rng = np.random.default_rng(seed + 7)
    d = sample_at(density, pts)
    cols = readable(sample_at(rgb, pts), black)

    th = math.radians(angle)
    nrm = np.array([-math.cos(th), -math.sin(th)])         # הכיוון שאליו החול עף (0 = שמאלה, 90 = למעלה)
    tan = np.array([-nrm[1], nrm[0]])
    center = np.array([w / 2, h / 2])
    half = 0.5 * (abs(w * nrm[0]) + abs(h * nrm[1]))        # כמה רחוק אפשר להגיע לאורך הנורמל
    origin = center + nrm * position * half
    s = (pts - origin) @ nrm / max(half, 1)                 # >0: הצד שנושב
    t = np.clip(s, 0, None)
    t = t / max(t.max(), 1e-6)

    reach = strength * max(w, h) * 0.8
    jitter = rng.standard_normal(len(pts))
    push = (t ** 1.4) * reach * (0.55 + 0.45 * np.abs(jitter))
    side = rng.standard_normal(len(pts)) * scatter * (t ** 1.2) * max(w, h) * 0.18
    moved = pts + push[:, None] * nrm + side[:, None] * tan
    keep = rng.random(len(pts)) > fade * (t ** 0.9)
    keep &= (moved[:, 0] >= 0) & (moved[:, 0] <= w) & (moved[:, 1] >= 0) & (moved[:, 1] <= h)
    shrink = 1.0 - 0.6 * t

    scale = width_mm / float(w)
    xy = moved[keep] * scale
    dia = dot_mm * (0.45 + 0.55 * np.clip(d[keep], 0, 1)) * shrink[keep]
    return {"xy": xy, "dia": dia, "rgb": cols[keep], "width": width_mm, "height": h * scale,
            "paper": PAPER_BLACK if black else None, "color_mode": color_mode, "black": black,
            "count": int(keep.sum()), "blown": int((t[keep] > 0).sum())}


def drift_svg(r):
    if r["color_mode"] == "image":
        g = _dots_group(r["xy"], r["dia"], colors=r["rgb"])
    else:
        fill = ACCENT if r["color_mode"] == "accent" else ("#F9F4F1" if r["black"] else INK)
        g = _dots_group(r["xy"], r["dia"], fill=fill)
    return _svg_open(r["width"], r["height"], bg=r["paper"]) + g + "</svg>\n"
