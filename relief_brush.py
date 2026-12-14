"""
מכחול תבליט: הציור עצמו קורה בדפדפן (static/relief_brush.js), וכאן רק הופכים
את מפת הגבהים שהדפדפן שולח לקובץ STL סגור (watertight) ל-Bambu Studio.

מפת הגבהים מגיעה כ-Uint16 (0..65535), שורה אחרי שורה, משמאל לימין ומלמעלה למטה.
"""
import struct

import numpy as np
import PIL.Image

MAX_SIDE = 2400            # הדפדפן לא שולח יותר מזה
DETAIL = {"normal": 260, "high": 420}   # כמה משבצות בצד הארוך של הקובץ


def decode(raw, w, h):
    """bytes -> מערך float 0..1 בגודל (h, w). זורק ValueError אם הגודל לא מסתדר."""
    if not (8 <= w <= MAX_SIDE and 8 <= h <= MAX_SIDE) or len(raw) != w * h * 2:
        raise ValueError("bad heightmap size")
    a = np.frombuffer(raw, dtype="<u2").astype(np.float32).reshape(h, w)
    return a / 65535.0


def _downsample(a, cells):
    h, w = a.shape
    s = cells / float(max(h, w))
    if s >= 1:
        return a
    nw, nh = max(2, int(round(w * s))), max(2, int(round(h * s)))
    im = PIL.Image.fromarray(a.astype(np.float32), mode="F").resize((nw, nh), PIL.Image.BOX)
    return np.asarray(im, dtype=np.float32)


def _smooth(a):
    """החלקה קלה (3x3) כדי שלא יהיו מדרגות בין המשבצות."""
    p = np.pad(a, 1, mode="edge")
    k = (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:] + 2 * p[1:-1, :-2] + 4 * p[1:-1, 1:-1] +
         2 * p[1:-1, 2:] + p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) / 16.0
    return np.where(a > 0, k, 0.0).astype(np.float32)


def build_mesh(hmap, width_mm=100.0, relief_mm=4.0, base_mm=1.2, shape_only=True, detail="normal"):
    """
    מחזיר (משולשים [n,3,3] במ"מ, נתונים).
    shape_only: הגוף נחתך לפי צורת הציור (בלי לוח מלבני), ו-width_mm הוא רוחב הציור.
    אחרת: לוח בצורת הקנבס כולו, ו-width_mm הוא רוחב הקנבס.
    """
    if shape_only:
        # הרוחב שבוחרים הוא רוחב הציור עצמו, לא של כל הקנבס
        ys, xs = np.nonzero(hmap > 0.004)
        if not len(ys):
            raise ValueError("empty drawing")
        m = 2
        hmap = np.pad(hmap[ys.min():ys.max() + 1, xs.min():xs.max() + 1], m)
    a = _smooth(_downsample(hmap, DETAIL.get(detail, DETAIL["normal"])))
    rows, cols = a.shape
    mask = a > 0.004 if shape_only else np.ones_like(a, dtype=bool)
    if not mask.any():
        raise ValueError("empty drawing")
    ys, xs = np.nonzero(mask)
    cell = width_mm / (xs.max() - xs.min() + 1)
    top = base_mm + a * relief_mm

    # גובה בכל פינה = ממוצע המשבצות הצבועות שנוגעות בה
    tp = np.pad(np.where(mask, top, 0.0), 1)
    mp = np.pad(mask, 1).astype(np.float32)
    s = tp[:-1, :-1] + tp[:-1, 1:] + tp[1:, :-1] + tp[1:, 1:]
    n = mp[:-1, :-1] + mp[:-1, 1:] + mp[1:, :-1] + mp[1:, 1:]
    cz = np.where(n > 0, s / np.maximum(n, 1), 0.0)              # (rows+1, cols+1)

    X = np.arange(cols + 1) * cell
    Y = (rows - np.arange(rows + 1)) * cell                       # למעלה בתמונה = +Y

    def P(r, c, z):
        return np.stack([X[c], Y[r], z], axis=-1)

    r, c = np.nonzero(mask)
    zeros = np.zeros(len(r))
    A, B = P(r, c, cz[r, c]), P(r, c + 1, cz[r, c + 1])           # A=שמאל-למעלה, B=ימין-למעלה
    C, D = P(r + 1, c + 1, cz[r + 1, c + 1]), P(r + 1, c, cz[r + 1, c])
    a0, b0, c0, d0 = P(r, c, zeros), P(r, c + 1, zeros), P(r + 1, c + 1, zeros), P(r + 1, c, zeros)
    tris = [np.stack([A, D, C], 1), np.stack([A, C, B], 1),       # למעלה, נורמל כלפי מעלה
            np.stack([a0, c0, d0], 1), np.stack([a0, b0, c0], 1)]  # למטה, נורמל כלפי מטה

    mpad = np.pad(mask, 1)
    # קירות בכל צלע שבין משבצת צבועה לריקה (או לשפה)
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        nb = mpad[1 + dr:1 + dr + rows, 1 + dc:1 + dc + cols]
        wr, wc = np.nonzero(mask & ~nb)
        if not len(wr):
            continue
        if (dr, dc) == (-1, 0):        # צלע עליונה: מ-B ל-A (מבחוץ נראית נגד כיוון השעון)
            p, q = (wr, wc + 1), (wr, wc)
        elif (dr, dc) == (1, 0):       # צלע תחתונה: מ-D ל-C
            p, q = (wr + 1, wc), (wr + 1, wc + 1)
        elif (dr, dc) == (0, -1):      # צלע שמאלית: מ-A ל-D
            p, q = (wr, wc), (wr + 1, wc)
        else:                          # צלע ימנית: מ-C ל-B
            p, q = (wr + 1, wc + 1), (wr, wc + 1)
        z0 = np.zeros(len(wr))
        p0, q0 = P(*p, z0), P(*q, z0)
        p1, q1 = P(*p, cz[p]), P(*q, cz[q])
        tris += [np.stack([p0, q0, q1], 1), np.stack([p0, q1, p1], 1)]

    T = np.concatenate(tris).astype(np.float32)
    stats = {
        "width": round(float((xs.max() - xs.min() + 1) * cell), 1),
        "height": round(float((ys.max() - ys.min() + 1) * cell), 1),
        "top": round(float(top[mask].max()), 1),
        "triangles": int(len(T)),
        "cell": round(cell, 2),
    }
    return T, stats


def to_stl(tris, name=b"DigiCraft relief brush"):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 0, n / np.maximum(ln, 1e-12), 0).astype(np.float32)
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tris
    return name[:80].ljust(80, b" ") + struct.pack("<I", len(tris)) + rec.tobytes()
