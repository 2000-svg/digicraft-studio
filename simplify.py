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
    out = [f"M{_fmt(points[0][0], digits)} {_fmt(points[0][1], digits)}"]
    out += [f"L{_fmt(x, digits)} {_fmt(y, digits)}" for x, y in points[1:]]
    return "".join(out) + ("Z" if closed else "")


def _simplify_path_d(d, eps, digits):
    """פשט נתיב שבנוי רק מ-M/L/Z (קווים ישרים). נתיבים עם עקומות רק מעוגלים."""
    if re.search(r"[CSQTAHVcsqtahvml]", d):
        return _NUM.sub(lambda m: _fmt(float(m.group()), digits), d)
    out = []
    for part in re.split(r"(?=M)", d.strip()):
        if not part.strip():
            continue
        closed = "Z" in part.upper()
        nums = [float(x) for x in _NUM.findall(part)]
        pts = list(zip(nums[0::2], nums[1::2]))
        if len(pts) < 2:
            continue
        pts = rdp(pts, eps)
        out.append(_polyline_d(pts, digits, closed))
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


def simplify_svg(svg, level="medium"):
    if level not in LEVELS:
        return svg
    rel_eps, digits, rel_min = LEVELS[level]
    size = _viewbox_size(svg)
    eps, min_size = rel_eps * size, rel_min * size

    svg = _join_lines(svg, eps, digits)
    svg = re.sub(r'(<path\b[^>]*?\bd=")([^"]*)(")',
                 lambda m: m.group(1) + _simplify_path_d(m.group(2), eps, digits) + m.group(3), svg)

    def _round_pts(m):
        nums = [float(x) for x in _NUM.findall(m.group(2))]
        pts = list(zip(nums[0::2], nums[1::2]))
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
