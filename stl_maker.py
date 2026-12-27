"""
SVG או תמונה (PNG, JPG) -> קובץ STL אחד, סגור (watertight), מוכן ל-Bambu Studio.

שלוש דרכים:
- flat:   הצורה עצמה, בגובה אחיד (לוגו, אותיות, חותכן, מחזיק מפתחות).
- levels: מדרגה לכל צבע, הכהה הכי גבוה (או הבהיר, לפי בחירה).
- relief: תבליט חלק, הגובה לפי בהיר וכהה.

SVG עובר קודם רינדור ברזולוציה גבוהה, ולכן עובד גם עם טקסט, transform, קווים וצורות חתוכות.
ב-1600 פיקסלים על 150 מ"מ כל פיקסל הוא כ-0.09 מ"מ, הרבה פחות מרוחב קו של פיה 0.4.
"""
import io
import math
import os
import re

import numpy as np
from PIL import Image

import photo
import relief_brush
import simplify

MAX_SIDE = 1600
NOZZLE_MM = 0.4
MIN_SPECK_MM2 = 0.15        # כתמים וחורים קטנים מזה לא מודפסים, אז הם נמחקים
MAX_POINTS = 40000          # נקודות בכל קווי המתאר יחד. מעבר לזה הזיכרון של השרת (512MB) לא מספיק לחיבור הגופים
ALPHA_LEVEL = 0.3
LUM = np.array([0.299, 0.587, 0.114], dtype=np.float32)
RELIEF_CELLS = {"normal": 256, "high": 340}     # משבצות בצד הארוך של תבליט
RELIEF_FLOOR = 0.03         # הנקודה הכי נמוכה של התבליט, כדי שהצורה לא תיחתך שם

EMPTY = "לא מצאתי צורה בקובץ. נסי קובץ עם ניגוד ברור מהרקע, או שני את 'מה בולט' בהגדרות המתקדמות."
TOO_BUSY = "הציור עמוס מדי בפרטים. נסי פחות מדרגות צבע, 'הצורה עצמה' בגובה אחיד, או פישוט של הקובץ."
BAD_SVG = "לא הצלחתי לקרוא את ה-SVG. נסי לשמור אותו מחדש, או לייצא אותו כ-PNG."


# ------------------------------------------------------------------
# קריאת הקובץ
# ------------------------------------------------------------------
_UNITS = {"": 1.0, "px": 1.0, "pt": 4 / 3, "pc": 16.0, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0}


def _attr(tag, name):
    m = re.search(rf"\s{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", tag)
    return (m.group(1) if m.group(1) is not None else m.group(2)) if m else None


def _with_viewbox(svg, box=None):
    """מחזיר (svg, viewBox) כשהגודל נקבע רק לפי ה-viewBox. resvg לא מקבל גודל במ"מ, ולא כל קובץ מגיע עם viewBox."""
    m = re.search(r"<svg\b[^>]*>", svg)
    if not m:
        raise ValueError(BAD_SVG)
    tag = m.group(0)
    if box is None:
        nums = [float(x) for x in simplify._NUM.findall(_attr(tag, "viewBox") or "")]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            box = nums
        else:
            size = []
            for name in ("width", "height"):
                mm = re.fullmatch(r"\s*([\d.]+(?:e[-+]?\d+)?)\s*([a-z]*)\s*", _attr(tag, name) or "")
                size.append(float(mm.group(1)) * _UNITS.get(mm.group(2), 1.0) if mm else 0)
            box = [0, 0, size[0] or 800, size[1] or 800]
    new = re.sub(r"\s(?:viewBox|width|height|preserveAspectRatio)\s*=\s*(?:\"[^\"]*\"|'[^']*')", "", tag)
    new = new.replace("<svg", '<svg viewBox="%s"' % " ".join(f"{v:.6g}" for v in box), 1)
    return svg[:m.start()] + new + svg[m.end():], box


def _resvg(svg, box, side):
    import resvg_py
    fonts = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    try:
        data = resvg_py.svg_to_bytes(svg_string=svg, zoom=side / max(box[2], box[3]), font_dirs=[fonts],
                                     font_family="Heebo", sans_serif_family="Heebo",
                                     serif_family="Frank Ruhl Libre", monospace_family="Space Mono")
    except Exception as ex:
        raise ValueError(BAD_SVG) from ex
    img = Image.open(io.BytesIO(bytes(data)))
    return img.convert("RGBA")


def render_svg(svg):
    """SVG -> תמונה עם שקיפות, ממוקדת על הציור: דף גדול וריק מסביב לא גוזל רזולוציה."""
    svg, _moved = simplify.fit_page(svg)          # ציור שיושב מחוץ לדף
    svg, box = _with_viewbox(svg)
    small = _resvg(svg, box, 500)
    bb = small.getchannel("A").getbbox()
    if not bb:
        raise ValueError(EMPTY)
    k = max(box[2], box[3]) / 500
    if max(bb[2] - bb[0], bb[3] - bb[1]) < 0.8 * max(small.size):
        pad = 6
        box = [box[0] + (bb[0] - pad) * k, box[1] + (bb[1] - pad) * k,
               (bb[2] - bb[0] + 2 * pad) * k, (bb[3] - bb[1] + 2 * pad) * k]
        svg, box = _with_viewbox(svg, box)
    return _resvg(svg, box, MAX_SIDE)


def open_input(path):
    if path.lower().endswith(".svg"):
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            return render_svg(fh.read())
    return photo.open_photo(path, MAX_SIDE, transpose=True).convert("RGBA")


# ------------------------------------------------------------------
# מה הצורה ומה הרקע
# ------------------------------------------------------------------
def _otsu(v):
    from skimage.filters import threshold_otsu
    return float(threshold_otsu(v)) if v.max() - v.min() > 0.02 else None


def _far_from_background(rgb, limit):
    """מה ששונה מהרקע. הרקע נלמד ממסגרת התמונה, כמשטח שמשתנה לאט: כך צל בפינה של צילום או סריקה לא נחשב ציור."""
    h, w = rgb.shape[:2]
    x, y = np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32)

    def terms(x, y):
        return [np.ones_like(x * y), x + 0 * y, y + 0 * x, x * x + 0 * y, x * y, y * y + 0 * x]

    ex = np.concatenate([x, x, np.full(h, -1), np.full(h, 1)])
    ey = np.concatenate([np.full(w, -1), np.full(w, 1), y, y])
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(np.float32)
    A = np.stack(terms(ex, ey), 1)
    coef = np.zeros((6, 3), dtype=np.float32)
    coef[0] = np.median(edge, axis=0)
    ok = np.abs(edge - coef[0]).max(1) < 40
    # ציור שנוגע בשפה לא נכנס לחישוב: כל סיבוב לוקח רק מה שקרוב למשטח
    for _ in range(8):
        if ok.sum() < 0.3 * len(ok) or np.ptp(edge[ok], axis=0).max() < 6:
            break
        coef = np.linalg.lstsq(A[ok], edge[ok], rcond=None)[0].astype(np.float32)
        ok = np.abs(edge - A @ coef).max(1) < 25
    out = np.zeros((h, w), dtype=bool)
    T = terms(x[None, :], y[:, None]) if np.abs(coef[1:]).max() > 0 else None
    for c in range(3):
        bg = np.float32(coef[0, c]) if T is None else np.clip(sum(k * t for k, t in zip(coef[:, c], T)), 0, 255)
        out |= np.abs(rgb[..., c] - bg) > limit
    return out


def subject(img, pick="auto", sensitivity=0.15):
    """(מסכה, rgb uint8). auto: כל מה ששונה מהרקע (או לא שקוף). dark / light: רק החלקים הכהים / הבהירים."""
    a = np.asarray(img, dtype=np.uint8)
    alpha = a[..., 3]
    clear = float((alpha < 128).mean())
    see_through = clear > 0.05          # פינות מעוגלות של צילום מסך הן עדיין תמונה מלאה
    al = alpha[..., None].astype(np.float32) / 255
    rgb = (a[..., :3] * al + 255 * (1 - al) + 0.5).astype(np.uint8)
    del al
    solid = alpha > 255 * ALPHA_LEVEL
    if pick in ("dark", "light"):
        lum = (rgb @ LUM) / 255
        t = _otsu(lum[solid]) if solid.any() else None
        if t is None:
            raise ValueError(EMPTY)
        mask = (lum <= t if pick == "dark" else lum > t) & solid
    elif see_through:
        mask = solid
    else:
        mask = _far_from_background(rgb, 255 * sensitivity)
        if not mask.any() and clear == 0:
            mask = np.ones_like(mask)   # צבע אחד על כל הדף: זו הצורה
    if not mask.any():
        raise ValueError(EMPTY)
    return mask, rgb


def _halo(rgb):
    """פיקסלים של מעבר (anti-aliasing) בין שני צבעים. בלי זה, בין שחור ללבן נוצרת מדרגה אפורה דקה."""
    g = np.pad((rgb @ LUM).astype(np.float32), 1, mode="edge")
    mid = g[1:-1, 1:-1]
    out = np.zeros(mid.shape, dtype=bool)
    for a, b in ((g[1:-1, :-2], g[1:-1, 2:]), (g[:-2, 1:-1], g[2:, 1:-1]),
                 (g[:-2, :-2], g[2:, 2:]), (g[:-2, 2:], g[2:, :-2])):
        p, q = mid - a, b - mid
        out |= (p * q > 0) & (np.minimum(np.abs(p), np.abs(q)) > 8)
    return out


def _cluster(px, n):
    """עד n צבעים. צבעים קרובים מאוד מתאחדים, כך שציור בשני צבעים נותן שתי מדרגות גם אם ביקשו ארבע."""
    if len(px) > 40000:
        px = px[np.random.default_rng(1).choice(len(px), 40000, replace=False)]
    px = px.astype(np.float32)
    # התחלה: הצבע הנפוץ, ואחריו כל פעם הצבע הנפוץ שהכי רחוק ממה שכבר נבחר
    q, inv, cnt = np.unique((px // 16).astype(np.int32) @ np.array([256, 16, 1]), return_inverse=True, return_counts=True)
    mean = np.stack([np.bincount(inv, px[:, c]) / cnt for c in range(3)], 1)
    centers = [mean[cnt.argmax()]]
    while len(centers) < min(n, len(q)):
        d = np.min([np.linalg.norm(mean - c, axis=1) for c in centers], axis=0)
        d[cnt < 0.002 * len(px)] = 0
        if d.max() < 24:
            break
        centers.append(mean[(d * np.sqrt(cnt)).argmax()] if len(centers) > 1 else mean[d.argmax()])
    c = np.array(centers, dtype=np.float32)
    for _ in range(12):
        lab = ((px[:, None] - c[None]) ** 2).sum(2).argmin(1)
        c = np.array([px[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(len(c))], dtype=np.float32)
    keep = []
    for v in c:
        if all(np.linalg.norm(v - k) >= 20 for k in keep):
            keep.append(v)
    return np.array(keep)


def _real_colors(rgb, pure, colors, outside):
    """קו דק מאוד מתערבב עם הרקע ונראה כמו צבע נוסף. צבע שהוא תערובת של שני אחרים, ואין לו אף אזור אחיד, נמחק."""
    from scipy import ndimage
    if len(colors) < 2:
        return colors
    g = (rgb @ LUM).astype(np.float32)
    calm = pure & (ndimage.maximum_filter(g, 3) - ndimage.minimum_filter(g, 3) < 10)
    del g
    share = []
    for c in colors:
        near = pure & (np.abs(rgb - c.astype(np.float32)).max(2) < 30)
        share.append((near & calm).sum() / max(near.sum(), 1))
    keep = []
    for i, c in enumerate(colors):
        others = [o for j, o in enumerate(colors) if j != i] + [outside]
        mixed = False
        for a in range(len(others)):
            for b in range(a):
                ab = others[b] - others[a]
                t = np.dot(c - others[a], ab) / max(np.dot(ab, ab), 1e-6)
                mixed |= 0.1 < t < 0.9 and np.linalg.norm(others[a] + t * ab - c) < 15
        if not (mixed and share[i] < 0.05):
            keep.append(c)
    return np.array(keep) if keep else colors


def color_ranks(rgb, mask, n, light_high=False):
    """מספר מדרגה לכל פיקסל (0 = נמוך) והצבעים לפי הסדר. מחוץ למסכה: -1."""
    from scipy import ndimage
    halo = _halo(rgb) & mask
    pure = mask & ~halo
    if not pure.any():
        pure, halo = mask, np.zeros_like(mask)
    outside = np.median(rgb[~mask][::7], axis=0) if (~mask).sum() > 7 else np.array([255.0, 255, 255])
    colors = _real_colors(rgb, pure, _cluster(rgb[pure], n), outside)
    colors = colors[np.argsort(colors @ LUM)]
    if not light_high:
        colors = colors[::-1]
    best = np.full(mask.shape, np.inf, dtype=np.float32)
    rank = np.full(mask.shape, -1, dtype=np.int8)
    for i, c in enumerate(colors):
        d = np.zeros(mask.shape, dtype=np.float32)
        for ch in range(3):
            d += (rgb[..., ch] - c[ch]) ** 2
        near = d < best
        best[near], rank[near] = d[near], i
    if halo.any():
        # פיקסל מעבר מקבל את הצבע הנקי הקרוב אליו
        idx = ndimage.distance_transform_edt(~pure, return_distances=False, return_indices=True)
        rank[halo] = rank[idx[0][halo], idx[1][halo]]
    rank[~mask] = -1
    return rank, colors


# ------------------------------------------------------------------
# מתמונה לגאומטריה
# ------------------------------------------------------------------
def _contours(mask):
    """קווי המתאר של המסכה, חלקים (לא מדרגות של פיקסלים). ציר Y כלפי מעלה."""
    from scipy import ndimage
    from skimage.measure import find_contours
    f = ndimage.gaussian_filter(np.pad(mask, 3).astype(np.float32), 0.8, truncate=2.5)
    h = mask.shape[0]
    return [np.column_stack([c[:-1, 1] - 3, h - (c[:-1, 0] - 3)]) for c in find_contours(f, 0.5) if len(c) > 3]


def _area(c):
    x, y = c[:, 0], c[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _section(mask, k, origin, grow_mm, tol):
    from manifold3d import CrossSection
    speck = 0.02 if grow_mm > 0 else MIN_SPECK_MM2      # כשמעבים, גם קו דק מאוד נשאר
    rings = [(c - origin) * k for c in _contours(mask)]
    rings = [c for c in rings if abs(_area(c)) >= speck]
    if not rings:
        return CrossSection()
    cs = CrossSection.even_odd(rings).simplify(tol)
    return cs.offset(grow_mm).simplify(tol) if grow_mm > 0 else cs


def _sections(masks, k, origin, grow_mm):
    """חתך לכל מדרגה, כל אחד בתוך הקודם. ציור עמוס מאוד מקבל סטייה מותרת גדולה יותר (עדיין הרבה פחות מהפיה)."""
    for tol in (0.02, 0.04, 0.07, 0.1):
        out = []
        for m in masks:
            cs = _section(m, k, origin, grow_mm, tol)
            out.append(cs ^ out[-1] if out else cs)
        if sum(cs.num_vert() for cs in out) <= MAX_POINTS:
            return out
    if sum(cs.num_vert() for cs in out) > 2 * MAX_POINTS:
        raise ValueError(TOO_BUSY)
    return out


def _plate(cs, kind, margin):
    from manifold3d import CrossSection, JoinType
    if kind == "outline":
        out = cs.offset(margin, JoinType.Round, 2.0, 48)
        # בלי חורים בלוח
        return CrossSection([p for p in out.to_polygons() if _area(p) > 0])
    x0, y0, x1, y1 = cs.bounds()
    return CrossSection.square((x1 - x0 + 2 * margin, y1 - y0 + 2 * margin)).translate((x0 - margin, y0 - margin))


def _thin_share(cs):
    """איזה חלק מהשטח נמצא בקווים דקים מהפיה."""
    r = NOZZLE_MM * 0.49
    kept = cs.offset(-r).offset(r * 1.02)
    return max(0.0, 1 - (kept ^ cs).area() / max(cs.area(), 1e-9))


def _raster(cs, k, x0, y1, shape):
    from PIL import ImageDraw
    im = Image.new("1", (shape[1], shape[0]))
    d = ImageDraw.Draw(im)
    for p in sorted(cs.to_polygons(), key=lambda p: -abs(_area(p))):
        d.polygon([((x - x0) * k, (y1 - y) * k) for x, y in p], fill=int(_area(p) > 0))
    return np.asarray(im)


def _fill_diagonals(m):
    """שתי משבצות שנוגעות רק בפינה יוצרות מודל לא סגור. ממלאים את הפינה."""
    m = m.copy()
    while True:
        a, b, c, d = m[:-1, :-1], m[:-1, 1:], m[1:, :-1], m[1:, 1:]
        p, q = a & d & ~b & ~c, b & c & ~a & ~d
        if not (p.any() or q.any()):
            return m
        m[:-1, 1:] |= p
        m[:-1, :-1] |= q


def _resize(a, size):
    return np.asarray(Image.fromarray(a.astype(np.float32)).resize(size, Image.BOX))


def _relief(rgb, mask, width_mm, height_mm, plate, plate_mm, margin_mm, light_high, detail):
    from scipy import ndimage
    ys, xs = np.nonzero(mask)
    cut = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    mask = mask[cut]
    lum = (rgb[cut] @ LUM) / 255
    lo, hi = np.percentile(lum[mask], [1, 99])
    v = np.clip((lum - lo) / (hi - lo), 0, 1) if hi - lo > 0.02 else np.ones_like(lum)
    if not light_high and hi - lo > 0.02:
        v = 1 - v
    h, w = mask.shape
    m = margin_mm if plate != "none" else 0
    cells = RELIEF_CELLS[detail]
    long_mm = max(width_mm, width_mm * h / w) + 2 * m
    cell = max(long_mm / cells, width_mm / w)
    size = (max(2, round(width_mm / cell)), max(2, round(width_mm * h / w / cell)))
    cover = _resize(mask, size)
    val = _resize(np.where(mask, v, 0), size) / np.maximum(cover, 1e-6)
    pad = math.ceil(m / cell)
    inside = np.pad(cover >= 0.5, pad)
    if not inside.any():
        raise ValueError(EMPTY)
    hm = np.where(inside, RELIEF_FLOOR + (1 - RELIEF_FLOOR) * np.pad(val, pad), 0)
    if plate == "rect":
        body = np.ones_like(inside)
    elif plate == "outline":
        body = ndimage.binary_fill_holes(ndimage.distance_transform_edt(~inside) * cell <= m)
    else:
        body = inside
    body = _fill_diagonals(np.pad(body, 2))
    hm = np.where(body, np.maximum(np.pad(hm, 2), RELIEF_FLOOR), 0).astype(np.float32)
    cols = np.nonzero(body.any(0))[0]
    tris, _st = relief_brush.build_mesh(hm, (cols[-1] - cols[0] + 1) * cell, height_mm, plate_mm, True, "high")
    return tris, np.where(body, plate_mm + hm * height_mm, 0), 1 / cell


# ------------------------------------------------------------------
# תצוגה מקדימה: מבט אלכסוני מלמעלה
# ------------------------------------------------------------------
def preview(hmap, px_mm, path, max_side=1100):
    """hmap: גובה במ"מ לכל פיקסל, px_mm: פיקסלים למ"מ."""
    s = min(max_side / max(hmap.shape), 6)
    if s != 1:
        size = (max(1, round(hmap.shape[1] * s)), max(1, round(hmap.shape[0] * s)))
        hmap = np.asarray(Image.fromarray(hmap.astype(np.float32)).resize(size, Image.NEAREST if s < 1 else Image.BILINEAR))
        px_mm *= s
    top = float(hmap.max())
    lift = min(px_mm * 0.7, 0.16 * max(hmap.shape) / max(top, 1e-6))      # כמה פיקסלים למעלה לכל מ"מ
    level = np.ceil(hmap * lift - 1e-4).astype(np.int32)
    level[(hmap > 0) & (level == 0)] = 1
    n = max(1, int(level.max()))
    pad = 24
    h, w = hmap.shape
    out = np.empty((h + n + 2 * pad, w + 2 * pad, 3), dtype=np.uint8)
    out[:] = (249, 244, 241)
    gy, gx = np.gradient(hmap * px_mm)
    shade = np.clip(0.80 + 0.35 * (gx + gy) / np.sqrt(1 + gx * gx + gy * gy), 0.35, 1.15)
    tone = 0.72 + 0.28 * hmap / max(top, 1e-6)
    face = np.clip(np.array([206, 120, 128], np.float32) * (shade * tone)[..., None] * 1.15, 0, 255).astype(np.uint8)
    for z in range(1, n + 1):
        view = out[pad + n - z:pad + n - z + h, pad:pad + w]
        view[level > z] = (105, 42, 58)
        here = level == z
        view[here] = face[here]
    Image.fromarray(out).save(path)
    return path


# ------------------------------------------------------------------
def make(img, mode="flat", width_mm=100.0, height_mm=3.0, plate="none", plate_mm=1.6, margin_mm=3.0,
         pick="auto", n_colors=4, grow_mm=0.0, sensitivity=0.15, mirror=False, detail="normal",
         preview_path=None, progress=None):
    """
    img: PIL RGBA (מ-open_input). מחזיר מילון עם stl (bytes) ונתונים לתצוגה.
    width_mm הוא רוחב הציור עצמו; לוח בסיס מוסיף שוליים מסביב.
    """
    say = progress or (lambda _m: None)
    say("מפרידה בין הציור לרקע")
    mask, rgb = subject(img, pick, sensitivity)
    del img
    if mirror:
        mask, rgb = mask[:, ::-1], rgb[:, ::-1]
    light_high = pick == "light"

    if mode == "relief":
        say("בונה את התבליט")
        tris, hmap, px_mm = _relief(rgb, mask, width_mm, height_mm, plate, plate_mm, margin_mm, light_high, detail)
        info = {"levels": [], "pieces": None, "thin": 0.0}
    else:
        from manifold3d import Manifold, OpType
        say("עוקבת אחרי קווי המתאר")
        if mode == "levels":
            rank, colors = color_ranks(rgb, mask, n_colors, light_high)
            masks = [rank >= i for i in range(len(colors))]
        else:
            colors, masks = None, [mask]
        del rgb
        pts = _contours(mask)
        if not pts:
            raise ValueError(EMPTY)
        lo = np.min([c.min(0) for c in pts], axis=0)
        hi = np.max([c.max(0) for c in pts], axis=0)
        k = width_mm / max(hi[0] - lo[0], 1e-9)
        sections = []
        for i, cs in enumerate(_sections(masks, k, lo, grow_mm)):
            if cs.is_empty() or cs.area() < MIN_SPECK_MM2:
                continue
            sections.append((cs, colors[i] if colors is not None else None))
        if not sections:
            raise ValueError(EMPTY)
        say("בונה את הגוף התלת־ממדי")
        z0 = plate_mm if plate != "none" else 0.0
        n = len(sections)
        solids = [(cs, z0 + height_mm * (i + 1) / n) for i, (cs, _c) in enumerate(sections)]
        if z0:
            solids.insert(0, (_plate(sections[0][0], plate, margin_mm), z0))
        del masks, mask, pts
        body = Manifold.batch_boolean([Manifold.extrude(cs, z) for cs, z in solids], OpType.Add)
        mesh = body.to_mesh()
        tris = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts)]
        info = {"pieces": len(solids[0][0].decompose()), "thin": _thin_share(sections[0][0]),
                "levels": [(z, "#%02X%02X%02X" % tuple(int(round(v)) for v in c))
                           for (_cs, z), (_s, c) in zip(solids[1 if z0 else 0:], sections) if c is not None]}
        x0, y0, x1, y1 = solids[0][0].bounds()
        px_mm = min(1100 / max(x1 - x0, y1 - y0), 20)
        shape = (math.ceil((y1 - y0) * px_mm) + 1, math.ceil((x1 - x0) * px_mm) + 1)
        hmap = np.zeros(shape, dtype=np.float32)
        for cs, z in solids:
            hmap[_raster(cs, px_mm, x0, y1, shape)] = z

    tris = np.asarray(tris, dtype=np.float32)
    corner = tris.reshape(-1, 3).min(0)
    tris = tris - corner                        # פינה ב-0,0 ותחתית על המשטח
    size = tris.reshape(-1, 3).max(0)
    if preview_path:
        say("מכינה תצוגה מקדימה")
        preview(hmap, px_mm, preview_path)
    return dict(info, stl=relief_brush.to_stl(tris, b"DigiCraft STL"), triangles=len(tris),
                width=round(float(size[0]), 1), depth=round(float(size[1]), 1), height=round(float(size[2]), 1))
