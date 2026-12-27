"""
פישוט קובצי SVG, כדי שתוכנות כמו LightBurn, Inkscape ו-Illustrator לא ייתקעו.

מה הפישוט עושה:
1. מחבר קווים בודדים (<line>) שממשיכים זה את זה לקו רציף אחד (<path>).
2. מוריד נקודות מיותרות בקווים (אלגוריתם Ramer-Douglas-Peucker), לפי סבולת שנגזרת מגודל הציור.
3. מעגל מספרים לספרה אחת או שתיים אחרי הנקודה.
4. ברמה "חזק": מסיר צורות זעירות שלא ייראו בפועל.

תמונות מוטמעות, טקסט וקבוצות נשארים כמו שהם.
"""
import math
import re

LEVELS = {
    # רמה: (סבולת כחלק מהצלע הארוכה של הציור, ספרות אחרי הנקודה, גודל מינימלי לצורה כחלק מהציור)
    "light": (0.0005, 2, 0.0),
    "medium": (0.0015, 1, 0.0),
    "strong": (0.004, 1, 0.002),
}
LEVEL_LABELS = {"none": "בלי פישוט", "light": "קל", "medium": "בינוני", "strong": "חזק"}

_NUM = re.compile(r"-?\d*\.?\d+(?:[eE][-+]?\d+)?")
_ATTR = re.compile(r'([\w:-]+)="([^"]*)"')


def _viewbox_size(svg):
    m = re.search(r'viewBox="([^"]+)"', svg)
    if m:
        p = [float(x) for x in m.group(1).replace(",", " ").split()]
        if len(p) == 4:
            return max(p[2], p[3])
    w = re.search(r'\bwidth="([\d.]+)', svg)
    h = re.search(r'\bheight="([\d.]+)', svg)
    return max(float(w.group(1)) if w else 1000.0, float(h.group(1)) if h else 1000.0)


def rdp(points, eps):
    """Ramer-Douglas-Peucker, בלי רקורסיה (שלא ייתקע בקווים ארוכים)."""
    n = len(points)
    if n < 3 or eps <= 0:
        return points
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = points[a]
        bx, by = points[b]
        dx, dy = bx - ax, by - ay
        seg = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = points[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / seg if seg else math.hypot(px - ax, py - ay)
            if d > best:
                best, idx = d, i
        if best > eps and idx > 0:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))
    return [p for p, k in zip(points, keep) if k]


def _fmt(v, digits):
    s = f"{v:.{digits}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _polyline_d(points, digits, closed=False):
    """נקודה ראשונה מוחלטת, השאר יחסיות (מספרים קצרים בהרבה כשהציור רחוק מ-0,0).
    ההפרשים מחושבים מהנקודה המעוגלת הקודמת, כך שהעיגול לא מצטבר."""
    px, py = round(points[0][0], digits), round(points[0][1], digits)
    out = [f"M{_fmt(px, digits)} {_fmt(py, digits)}"]
    rel = []
    for x, y in points[1:]:
        rx, ry = round(x, digits), round(y, digits)
        rel.append(f"{_fmt(rx - px, digits)} {_fmt(ry - py, digits)}")
        px, py = rx, ry
    if rel:
        out.append("l" + " ".join(rel))
    return "".join(out) + ("z" if closed else "")


# מאפייני סגנון שבהם Inkscape שומר את ערך ברירת המחדל בכל צורה; מוחקים אותם כי הם לא משנים כלום
_STYLE_DEFAULTS = {"baseline-shift:baseline", "display:inline", "overflow:visible", "opacity:1",
                   "vector-effect:none", "enable-background:accumulate", "stop-color:#000000", "stop-opacity:1"}


def _clean_style(m):
    parts = [p.strip() for p in m.group(1).split(";") if p.strip()]
    parts = [p for p in parts if p.replace(" ", "") not in _STYLE_DEFAULTS]
    return f'style="{";".join(parts)}"' if parts else ""


_TOKEN = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _bezier(p0, ctrl, p3, eps):
    """מפרק עקומה לקטעים ישרים קצרים מספיק כדי שהסטייה תהיה קטנה מ-eps."""
    pts = [p0] + list(ctrl) + [p3]
    length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
    n = max(2, min(64, int(math.ceil(math.sqrt(length / max(eps, 1e-9))))))
    out = []
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        if len(ctrl) == 2:
            (x1, y1), (x2, y2) = ctrl
            x = u**3 * p0[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * p3[0]
            y = u**3 * p0[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * p3[1]
        else:
            (x1, y1), = ctrl
            x = u * u * p0[0] + 2 * u * t * x1 + t * t * p3[0]
            y = u * u * p0[1] + 2 * u * t * y1 + t * t * p3[1]
        out.append((x, y))
    return out


_ARC = re.compile(r"[\s,]*".join([r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"] * 3 + [r"([01])"] * 2 +
                             [r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"] * 2))


def _space_arcs(d):
    """דגלי הקשת יכולים להיכתב צמודים ("0 01.5 3"); מפרידים אותם כדי שיהיו מספרים נפרדים."""
    return re.sub(r"([Aa])([^A-Za-df-z]*)", lambda m: m.group(1) + " " + _ARC.sub(r"\1 \2 \3 \4 \5 \6 \7 ", m.group(2)), d)


def _arc(p0, a, p1, eps):
    """קשת אליפטית -> נקודות (נוסחאות המעבר למרכז מתקן SVG, נספח B)."""
    rx, ry, phi, large, sweep = abs(a[0]), abs(a[1]), math.radians(a[2]), bool(a[3]), bool(a[4])
    if p0 == p1:
        return []
    if rx == 0 or ry == 0:
        return [p1]
    c, s = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    lam = (x1 / rx) ** 2 + (y1 / ry) ** 2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    den = (rx * y1) ** 2 + (ry * x1) ** 2
    k = math.sqrt(max(0.0, (rx * ry) ** 2 / den - 1)) * (-1 if large == sweep else 1)
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx, cy = c * cx1 - s * cy1 + (p0[0] + p1[0]) / 2, s * cx1 + c * cy1 + (p0[1] + p1[1]) / 2
    t0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    dt = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx) - t0
    if sweep and dt < 0:
        dt += 2 * math.pi
    elif not sweep and dt > 0:
        dt -= 2 * math.pi
    n = max(2, min(96, int(math.ceil(abs(dt) * math.sqrt(max(rx, ry) / max(8 * eps, 1e-9)))), int(abs(dt) * 6)))
    out = []
    for i in range(1, n):
        t = t0 + dt * i / n
        out.append((cx + rx * math.cos(t) * c - ry * math.sin(t) * s, cy + rx * math.cos(t) * s + ry * math.sin(t) * c))
    return out + [p1]


def _parse_path(d, eps, arcs=False):
    """קורא נתיב SVG מלא (מוחלט ויחסי, H/V, עקומות) ומחזיר תת-נתיבים כרשימות נקודות.
    מחזיר None אם יש קשתות (A), כדי לא לעוות אותן; עם arcs=True הן הופכות לנקודות כמו עקומות."""
    toks = _TOKEN.findall(_space_arcs(d) if arcs else d)
    subs, cur, nodes = [], None, 0
    x = y = sx = sy = 0.0
    last_ctrl, last_cmd = None, ""
    i, cmd = 0, None
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
        elif cmd is None:
            return None
        up = cmd.upper()
        if up == "A" and not arcs:
            return None
        if up == "Z":
            if cur is not None:
                cur["closed"] = True
                x, y = sx, sy
            last_cmd, last_ctrl = "Z", None
            continue
        n = _ARGS[up]
        if i + n > len(toks) or any(t.isalpha() for t in toks[i:i + n]):
            return None
        a = [float(t) for t in toks[i:i + n]]
        i += n
        rel = cmd.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        nodes += 1
        if up == "M":
            x, y = a[0] + ox, a[1] + oy
            sx, sy = x, y
            cur = {"pts": [(x, y)], "closed": False}
            subs.append(cur)
            cmd = "l" if rel else "L"  # זוגות נוספים אחרי M הם L
            last_ctrl = None
        else:
            if cur is None:
                cur = {"pts": [(x, y)], "closed": False}
                subs.append(cur)
            if up == "L":
                nx, ny = a[0] + ox, a[1] + oy
                cur["pts"].append((nx, ny))
                last_ctrl = None
            elif up == "H":
                nx, ny = a[0] + (x if rel else 0.0), y
                cur["pts"].append((nx, ny))
                last_ctrl = None
            elif up == "V":
                nx, ny = x, a[0] + (y if rel else 0.0)
                cur["pts"].append((nx, ny))
                last_ctrl = None
            elif up == "A":
                nx, ny = a[5] + ox, a[6] + oy
                cur["pts"] += _arc((x, y), a, (nx, ny), eps)
                last_ctrl = None
            elif up in ("C", "S"):
                if up == "C":
                    c1 = (a[0] + ox, a[1] + oy)
                    c2, (nx, ny) = (a[2] + ox, a[3] + oy), (a[4] + ox, a[5] + oy)
                else:
                    c1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_cmd in ("C", "S") and last_ctrl else (x, y)
                    c2, (nx, ny) = (a[0] + ox, a[1] + oy), (a[2] + ox, a[3] + oy)
                cur["pts"] += _bezier((x, y), (c1, c2), (nx, ny), eps)
                last_ctrl = c2
            else:  # Q / T
                if up == "Q":
                    c1, (nx, ny) = (a[0] + ox, a[1] + oy), (a[2] + ox, a[3] + oy)
                else:
                    c1 = (2 * x - last_ctrl[0], 2 * y - last_ctrl[1]) if last_cmd in ("Q", "T") and last_ctrl else (x, y)
                    nx, ny = a[0] + ox, a[1] + oy
                cur["pts"] += _bezier((x, y), (c1,), (nx, ny), eps)
                last_ctrl = c1
            x, y = nx, ny
        last_cmd = up
    return subs, nodes


def _thickness(subs):
    """עובי משוער של צורה סגורה (שטח כפול 2 חלקי היקף). לקו דק שהומר לצורה זה בערך רוחב הקו."""
    area = per = 0.0
    for sub in subs:
        pts = sub["pts"]
        if not sub["closed"] or len(pts) < 3:
            continue
        a = 0.0
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            a += x1 * y2 - x2 * y1
            per += math.hypot(x2 - x1, y2 - y1)
        area += abs(a) / 2
    return 2 * area / per if per > 0 else None


def _simplify_path_d(d, eps, digits):
    """פשט נתיב: מוריד נקודות מיותרות גם בנתיבים עם עקומות ופקודות יחסיות.
    בצורות סגורות דקות (קו שהומר לצורה) הסבולת מוגבלת לחלק מעובי הצורה, כדי לא לקרוס אותה.
    אם התוצאה לא חוסכת נקודות (למשל עיגול שבנוי מ-4 עקומות), משאירים את המקור ורק מעגלים מספרים."""
    rounded = _NUM.sub(lambda m: _fmt(float(m.group()), digits), d)
    parsed = _parse_path(d, eps)
    if not parsed:
        return rounded
    subs, nodes = parsed
    t = _thickness(subs)
    if t is not None and t * 0.15 < eps:
        eps = max(t * 0.15, 1e-6)
        subs, nodes = _parse_path(d, eps)
    # כמה ספרות צריך כדי שהעיגול לא יעוות יותר מהסבולת
    digits = max(digits, min(4, int(math.ceil(-math.log10(eps))) + 1 if eps < 1 else digits))
    out, total = [], 0
    for sub in subs:
        pts = sub["pts"]
        if len(pts) < 2:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if max(xs) - min(xs) < eps and max(ys) - min(ys) < eps:
            continue  # שארית זעירה שלא נראית (נוצרת הרבה באיחוד צורות ב-Inkscape)
        pts = rdp(pts, eps)
        total += len(pts)
        out.append(_polyline_d(pts, digits, sub["closed"]))
    if not out:
        return rounded
    if total >= nodes:
        return rounded
    return "".join(out)


def _join_lines(svg, eps, digits):
    """מחבר <line> רצופים עם אותו סגנון, שקצה אחד נוגע בתחילת הבא, לנתיב אחד."""
    tokens = re.split(r"(<line\b[^>]*/>)", svg)
    out, run, run_style = [], [], None

    def flush():
        nonlocal run, run_style
        if not run:
            return
        if len(run) == 1:
            out.append(run[0][2])
        else:
            chains, cur = [], [run[0][0], run[0][1]]
            for a, b, _raw in run[1:]:
                if math.isclose(a[0], cur[-1][0], abs_tol=1e-6) and math.isclose(a[1], cur[-1][1], abs_tol=1e-6):
                    cur.append(b)
                else:
                    chains.append(cur)
                    cur = [a, b]
            chains.append(cur)
            d = "".join(_polyline_d(rdp(c, eps), digits) for c in chains)
            out.append(f'<path d="{d}" fill="none"{run_style}/>')
        run, run_style = [], None

    for tok in tokens:
        if tok.startswith("<line"):
            attrs = dict(_ATTR.findall(tok))
            try:
                a = (float(attrs.pop("x1")), float(attrs.pop("y1")))
                b = (float(attrs.pop("x2")), float(attrs.pop("y2")))
            except (KeyError, ValueError):
                flush()
                out.append(tok)
                continue
            style = "".join(f' {k}="{v}"' for k, v in sorted(attrs.items()) if k != "fill")
            if run and style != run_style:
                flush()
            run_style = style
            run.append((a, b, tok))
        elif tok.strip() == "" and run:
            continue  # רווחים בין קווים לא שוברים רצף
        else:
            flush()
            out.append(tok)
    flush()
    return "".join(out)


def drawing_bbox(svg):
    """הגבולות האמיתיים של הציור (לפי הקואורדינטות עצמן). None אם אין גאומטריה."""
    xs, ys = [], []
    for d in re.findall(r'<path\b[^>]*?\bd="([^"]*)"', svg):
        parsed = _parse_path(d, 1e12)
        if parsed:
            for sub in parsed[0]:
                xs += [p[0] for p in sub["pts"]]
                ys += [p[1] for p in sub["pts"]]
    for p in re.findall(r'\bpoints="([^"]*)"', svg):
        nums = [float(x) for x in _NUM.findall(p)]
        xs += nums[0::2]
        ys += nums[1::2]
    for tag in re.findall(r"<(?:rect|circle|ellipse|line)\b[^>]*>", svg):
        a = {k: v for k, v in _ATTR.findall(tag)}
        try:
            if tag.startswith("<line"):
                xs += [float(a["x1"]), float(a["x2"])]
                ys += [float(a["y1"]), float(a["y2"])]
            elif tag.startswith("<rect"):
                x, y = float(a.get("x", 0)), float(a.get("y", 0))
                xs += [x, x + float(a["width"])]
                ys += [y, y + float(a["height"])]
            else:
                cx, cy = float(a.get("cx", 0)), float(a.get("cy", 0))
                rx = float(a.get("r", a.get("rx", 0)))
                ry = float(a.get("r", a.get("ry", rx)))
                xs += [cx - rx, cx + rx]
                ys += [cy - ry, cy + ry]
        except (KeyError, ValueError):
            continue
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _viewbox(svg):
    m = re.search(r'viewBox="([^"]+)"', svg)
    if not m:
        return None
    p = [float(x) for x in m.group(1).replace(",", " ").split()]
    return p if len(p) == 4 else None


def fit_page(svg, bbox=None):
    """אם הציור יושב מחוץ לדף (קורה אחרי עבודה ב-Inkscape/Illustrator), מזיז את הדף אל הציור.
    בלי זה התצוגה ריקה וגם הדפסה של "הדף" לא מוציאה כלום. לא נוגע בקבצים עם transform."""
    bbox = bbox or drawing_bbox(svg)
    vb = _viewbox(svg)
    if not bbox or not vb or "transform" in svg:
        return svg, False
    x0, y0, x1, y1 = bbox
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    ix = max(0.0, min(x1, vb[0] + vb[2]) - max(x0, vb[0]))
    iy = max(0.0, min(y1, vb[1] + vb[3]) - max(y0, vb[1]))
    inside = (ix * iy) / (w * h)
    if inside >= 0.5:
        return svg, False
    m = 0.02 * max(w, h)
    nv = [x0 - m, y0 - m, w + 2 * m, h + 2 * m]
    txt = " ".join(_fmt(v, 3) for v in nv)
    svg = re.sub(r'viewBox="[^"]*"', f'viewBox="{txt}"', svg, count=1)
    svg = re.sub(r'(<svg\b[^>]*?\swidth=")[^"]*(")', lambda mm: mm.group(1) + _fmt(nv[2], 3) + mm.group(2), svg, count=1)
    svg = re.sub(r'(<svg\b[^>]*?\sheight=")[^"]*(")', lambda mm: mm.group(1) + _fmt(nv[3], 3) + mm.group(2), svg, count=1)
    return svg, True


def simplify_svg(svg, level="medium"):
    if level not in LEVELS:
        return svg
    rel_eps, digits, rel_min = LEVELS[level]
    bbox = drawing_bbox(svg)
    # הסבולת נגזרת מגודל הציור עצמו, לא מגודל הדף (שיכול להיות ענק)
    size = max(bbox[2] - bbox[0], bbox[3] - bbox[1]) if bbox else _viewbox_size(svg)
    if size <= 0:
        size = _viewbox_size(svg)
    eps, min_size = rel_eps * size, rel_min * size
    svg, _moved = fit_page(svg, bbox)
    svg = re.sub(r'(?<=\s)style="([^"]*)"', _clean_style, svg)

    svg = _join_lines(svg, eps, digits)
    svg = re.sub(r'(<path\b[^>]*?\bd=")([^"]*)(")',
                 lambda m: m.group(1) + _simplify_path_d(m.group(2), eps, digits) + m.group(3), svg)

    def _round_pts(m):
        nums = [float(x) for x in _NUM.findall(m.group(2))]
        pts = rdp(list(zip(nums[0::2], nums[1::2])), eps)
        return m.group(1) + " ".join(f"{_fmt(x, digits)},{_fmt(y, digits)}" for x, y in pts) + m.group(3)
    svg = re.sub(r'(<poly(?:line|gon)\b[^>]*?\bpoints=")([^"]*)(")', _round_pts, svg)

    geo = ("x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "stroke-width")
    svg = re.sub(r'(<(?:rect|circle|ellipse|line|use)\b[^>]*>)',
                 lambda m: re.sub(r'\b(' + "|".join(geo) + r')="(-?[\d.]+(?:e-?\d+)?)"',
                                  lambda a: f'{a.group(1)}="{_fmt(float(a.group(2)), digits)}"', m.group(1)), svg)

    if min_size > 0:
        def _drop_tiny_circle(m):
            r = re.search(r'\br="([\d.]+)"', m.group(0))
            return "" if r and 2 * float(r.group(1)) < min_size else m.group(0)
        svg = re.sub(r"<circle\b[^>]*/>", _drop_tiny_circle, svg)

        def _drop_tiny_rect(m):
            w = re.search(r'\bwidth="([\d.]+)"', m.group(0))
            h = re.search(r'\bheight="([\d.]+)"', m.group(0))
            return "" if w and h and float(w.group(1)) < min_size and float(h.group(1)) < min_size else m.group(0)
        svg = re.sub(r"<rect\b[^>]*/>", _drop_tiny_rect, svg)
    return svg


def stats(svg):
    """כמה אלמנטים ונקודות יש בקובץ: מדד לכמה הוא כבד לתוכנות."""
    elements = len(re.findall(r"<(?:path|line|polyline|polygon|rect|circle|ellipse)\b", svg))
    points = 0
    for d in re.findall(r'\bd="([^"]*)"', svg):
        points += len(_NUM.findall(d)) // 2
    for p in re.findall(r'\bpoints="([^"]*)"', svg):
        points += len(_NUM.findall(p)) // 2
    points += 2 * len(re.findall(r"<line\b", svg))
    return {"elements": elements, "points": points, "kb": round(len(svg.encode()) / 1024, 1)}


def simplify_file(src_path, dst_path, level="medium"):
    with open(src_path, encoding="utf-8") as f:
        before = f.read()
    after = simplify_svg(before, level)
    with open(dst_path, "w", encoding="utf-8") as f:
        f.write(after)
    return stats(before), stats(after)
