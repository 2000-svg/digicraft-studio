"""
הכנת קובץ SVG של קווים להדפסת תלת־ממד (למשל ב-Bambu A1).

מה זה עושה:
1. קורא כל צורה בקובץ: צורה ממולאת, או קו (stroke) שהופך לצורה לפי עובי הקו.
2. מקטין או מגדיל את הציור לרוחב שבחרת במילימטרים.
3. מעבה קווים שדקים מהמינימום שהדיזה יכולה להדפיס.
4. מחלק את הצורות לשכבות כך שבתוך כל שכבה אין חיתוכים, וכל שתי צורות רחוקות זו מזו לפחות במרווח שבחרת.
5. מייצא: SVG במילימטרים עם שכבה לכל קבוצה, STL אחד של הכול, ו-ZIP עם STL נפרד לכל שכבה (ולוח הבסיס),
   כולם באותן קואורדינטות, כך שאפשר לטעון אותם יחד ולערוך כל שכבה בנפרד.

רקע (צורה שמכסה את רוב הציור) מושמט אוטומטית.
"""
import io
import math
import re
import zipfile

import numpy as np
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely.validation import make_valid

import simplify

# צבעים שונים לכל שכבה (אותם צבעים כמו שכבות LightBurn, נוח גם ב-Bambu Studio)
LAYER_COLORS = ["#0000FF", "#FF0000", "#00A000", "#D0A000", "#FF8000", "#00B0C0", "#FF00FF", "#7F7F7F",
                "#0000A0", "#A00000", "#006000", "#A0A000", "#C06000", "#0080FF", "#A000A0", "#000000"]

_ELEM = re.compile(r"<(path|polygon|polyline|rect|circle|ellipse|line)\b([^>]*)>", re.S)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')


def _css_classes(svg):
    rules = {}
    for block in re.findall(r"<style[^>]*>(.*?)</style>", svg, re.S):
        block = re.sub(r"<!\[CDATA\[|\]\]>", "", block)
        for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", block):
            props = dict(p.split(":", 1) for p in body.split(";") if ":" in p)
            props = {k.strip(): v.strip() for k, v in props.items()}
            for s in sel.split(","):
                s = s.strip()
                if s.startswith("."):
                    rules.setdefault(s[1:], {}).update(props)
    return rules


def _style(attrs, classes):
    st = {}
    for c in attrs.get("class", "").split():
        st.update(classes.get(c, {}))
    for k in ("fill", "stroke", "stroke-width", "fill-rule", "display"):
        if k in attrs:
            st[k] = attrs[k]
    for p in attrs.get("style", "").split(";"):
        if ":" in p:
            k, v = p.split(":", 1)
            st[k.strip()] = v.strip()
    return st


def _num(v, default=0.0):
    m = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)", v or "")
    return float(m.group(1)) if m else default


def _rings(tag, a):
    """מחזיר (רשימת תת-נתיבים כנקודות, האם סגורים)."""
    if tag == "path":
        parsed = simplify._parse_path(a.get("d", ""), 0.02)
        return [(s["pts"], s["closed"]) for s in parsed[0]] if parsed else []
    if tag in ("polygon", "polyline"):
        n = [float(x) for x in simplify._NUM.findall(a.get("points", ""))]
        return [(list(zip(n[0::2], n[1::2])), tag == "polygon")]
    if tag == "rect":
        x, y, w, h = (_num(a.get(k)) for k in ("x", "y", "width", "height"))
        return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
    if tag in ("circle", "ellipse"):
        cx, cy = _num(a.get("cx")), _num(a.get("cy"))
        rx = _num(a.get("r", a.get("rx")))
        ry = _num(a.get("r", a.get("ry", a.get("rx"))))
        return [([(cx + rx * math.cos(t), cy + ry * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 72, endpoint=False)], True)]
    if tag == "line":
        return [([(_num(a.get("x1")), _num(a.get("y1"))), (_num(a.get("x2")), _num(a.get("y2")))], False)]
    return []


def _evenodd_slow(polys):
    """XOR של כל הטבעות. בזוגות, כמו עץ (1^2, 3^4, ואז התוצאות), ולא אחת-אחת לתוך צורה שהולכת וגדלה:
    התוצאה זהה (XOR לא תלוי בסדר), אבל בנתיב עם מאות תת-נתיבים זה מהיר פי כמה."""
    if not polys:
        return None
    level = list(polys)
    while len(level) > 1:
        nxt = [level[i].symmetric_difference(level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level = nxt
    return level[0]


def _evenodd(polys):
    """מילוי even-odd של כמה טבעות. במקום XOR חוזר (איטי מאוד לנתיב עם הרבה תת-נתיבים, כמו אותיות),
    בונים לכל טבעת "חיצונית" את החורים שבתוכה ישירות. אם הטבעות חוצות זו את זו, חוזרים לדרך האיטית."""
    if len(polys) < 3:
        return _evenodd_slow(polys)
    if any(p.geom_type != "Polygon" for p in polys):
        return _evenodd_slow(polys)
    order = sorted(range(len(polys)), key=lambda i: -polys[i].area)
    polys = [polys[i] for i in order]
    tree = STRtree(polys)
    parent, depth = [-1] * len(polys), [0] * len(polys)
    for i, p in enumerate(polys):
        pt = p.representative_point()
        cands = [int(j) for j in tree.query(pt, predicate="within") if int(j) != i]
        # רק טבעות גדולות יותר יכולות להכיל; ההורה הישיר הוא הקטנה מביניהן
        cands = [j for j in cands if j < i]
        depth[i] = len(cands)
        parent[i] = max(cands) if cands else -1
    holes = {}
    for i in range(len(polys)):
        if depth[i] % 2 == 1 and parent[i] >= 0:
            holes.setdefault(parent[i], []).append(polys[i].exterior.coords)
    parts = [Polygon(polys[i].exterior.coords, holes.get(i, [])) for i in range(len(polys)) if depth[i] % 2 == 0]
    g = make_valid(unary_union([make_valid(q) for q in parts]))
    expect = sum(p.area * (1 if d % 2 == 0 else -1) for p, d in zip(polys, depth))
    if abs(g.area - expect) > 1e-6 * max(1.0, abs(expect)):
        return _evenodd_slow(polys)  # טבעות חוצות או מקוננות בצורה מוזרה
    return g


def _norm_color(c):
    c = (c or "").strip().lower()
    names = {"black": "#000000", "white": "#ffffff", "none": "none"}
    c = names.get(c, c)
    if re.fullmatch(r"#[0-9a-f]{3}", c):
        c = "#" + "".join(ch * 2 for ch in c[1:])
    return c


def _is_white(c):
    return c in ("#ffffff",)


def _polys_only(g):
    """רק החלקים השטוחים (מצולעים) של גאומטריה; קווים ונקודות שנשארים מחיתוך נזרקים."""
    from shapely.geometry import MultiPolygon
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    parts = []
    for q in getattr(g, "geoms", []):
        if q.geom_type == "Polygon":
            parts.append(q)
        elif q.geom_type == "MultiPolygon":
            parts.extend(q.geoms)
    return MultiPolygon(parts) if parts else Polygon()


def stack_by_paint_order(shapes, colors):
    """לציורים שבנויים משכבות צבע אחת מעל השנייה (כמו אפקט צל/עומק): כל צבע הוא גובה,
    לפי סדר הציור (מה שצויר מאוחר יותר גבוה יותר). מה שמכוסה על ידי צורה מאוחרת יותר נחתך,
    וצורה לבנה מוחקת את מה שמתחתיה (חור). מחזיר (צורות, אינדקס שכבה לכל צורה)."""
    import shapely
    grid = 0.001  # מ"מ; עיגול קטן שמונע שגיאות גאומטריה בצורות שנוגעות זו בזו
    covered = None
    visible = [None] * len(shapes)
    for i in range(len(shapes) - 1, -1, -1):
        g = _polys_only(shapely.set_precision(make_valid(shapes[i]), grid))
        visible[i] = g if covered is None else _polys_only(shapely.difference(g, covered, grid_size=grid))
        covered = g if covered is None else _polys_only(shapely.union(covered, g, grid_size=grid))
    levels, order = {}, []
    for c in colors:
        if not _is_white(c) and c not in levels:
            levels[c] = len(levels)
    per_level = {}
    for g, c in zip(visible, colors):
        if _is_white(c) or g.is_empty:
            continue
        per_level.setdefault(levels[c], []).append(g)
    out, idx = [], []
    for lv in sorted(per_level):
        out.append(make_valid(unary_union(per_level[lv])))
        idx.append(lv)
    # שכבות ריקות (צבע שכוסה לגמרי) לא תופסות גובה
    remap = {lv: n for n, lv in enumerate(sorted(set(idx)))}
    return out, [remap[i] for i in idx]


def read_shapes(svg, progress=None, colors=None):
    """כל הצורות בקובץ כגאומטריות shapely, ביחידות של הקובץ, לפי סדר הציור. מחזיר גם כמה אלמנטים דולגו.
    colors: רשימה אופציונלית שאליה נוסף הצבע של כל צורה (מילוי, או צבע הקו לקו)."""
    classes = _css_classes(svg)
    shapes, skipped = [], 0
    body = re.sub(r"<defs\b.*?</defs>", "", svg, flags=re.S)
    elems = list(_ELEM.finditer(body))
    for n, m in enumerate(elems):
        if progress and n % max(1, min(50, len(elems) // 20)) == 0:
            progress(f"קוראת את הצורות בקובץ ({n} מתוך {len(elems)})")
        tag, raw = m.group(1), m.group(2)
        a = dict(_ATTR.findall(raw))
        if "transform" in a:
            skipped += 1
            continue
        st = _style(a, classes)
        if st.get("display") == "none":
            continue
        fill = st.get("fill", "#000")  # ברירת המחדל של SVG היא מילוי שחור
        stroke = st.get("stroke", "none")
        sw = _num(st.get("stroke-width"), 1.0)
        filled = fill not in ("none", "transparent") and tag != "line"
        geoms = []
        rings = _rings(tag, a)
        if filled:
            polys = []
            for pts, _closed in rings:
                if len(pts) < 3:
                    continue
                p = make_valid(Polygon(pts))
                if not p.is_empty:
                    polys.append(p)
            g = _evenodd(polys)
            if g is not None and not g.is_empty:
                geoms.append((make_valid(g), fill))
        if stroke not in ("none", "transparent") and sw > 0:
            for pts, closed in rings:
                if len(pts) >= 2:
                    line = LineString(pts + ([pts[0]] if closed else []))
                    geoms.append((line.buffer(sw / 2, cap_style="round", join_style="round"), stroke))
        for g, col in geoms:
            g = g.buffer(0)
            if not g.is_empty and g.area > 0:
                shapes.append(g)
                if colors is not None:
                    colors.append(_norm_color(col))
    return shapes, skipped


def _thickness(g):
    return 2 * g.area / g.length if g.length > 0 else 0


def color_layers(shapes, gap):
    """צביעת גרף (DSatur): שתי צורות שקרובות זו לזו פחות מהמרווח לא יכולות להיות באותה שכבה."""
    n = len(shapes)
    tree = STRtree(shapes)
    nbrs = [set() for _ in range(n)]
    for i, g in enumerate(shapes):
        for j in tree.query(g.buffer(gap * 0.999)):
            j = int(j)
            if j != i and g.distance(shapes[j]) < gap:
                nbrs[i].add(j)
                nbrs[j].add(i)
    color = [-1] * n
    sat = [set() for _ in range(n)]
    # תור עדיפויות (במקום חיפוש על כל הצורות בכל צעד, שהיה איטי מאוד בקבצים עם אלפי צורות).
    # סדר הבחירה זהה: הכי הרבה צבעים שכנים, אחר כך הכי הרבה שכנים, אחר כך האינדקס הקטן.
    import heapq
    heap = [(0, -len(nbrs[k]), k) for k in range(n)]
    heapq.heapify(heap)
    while heap:
        neg_sat, _deg, i = heapq.heappop(heap)
        if color[i] >= 0 or -neg_sat != len(sat[i]):
            continue  # רשומה ישנה
        c = 0
        while c in sat[i]:
            c += 1
        color[i] = c
        for j in nbrs[i]:
            if color[j] < 0 and c not in sat[j]:
                sat[j].add(c)
                heapq.heappush(heap, (-len(sat[j]), -len(nbrs[j]), j))
    conflicts = sum(len(s) for s in nbrs) // 2
    return color, conflicts


def _svg_path(g):
    polys = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
    d = []
    for p in polys:
        for ring in [p.exterior, *p.interiors]:
            c = list(ring.coords)[:-1]
            if len(c) >= 3:
                d.append("M" + " L".join(f"{x:.3f} {y:.3f}" for x, y in c) + "Z")
    return "".join(d)


def _extrude(poly, height):
    """מחלץ מצולע לגוף תלת־ממדי. קודם עם trimesh (earcut), ואם אין, עם החלוקה למשולשים של shapely."""
    import trimesh
    try:
        return trimesh.creation.extrude_polygon(poly, height)
    except Exception:
        import shapely
        tris = [t for t in shapely.constrained_delaunay_triangles(poly).geoms if t.area > 0]
        index, verts, faces = {}, [], []
        for t in tris:
            c = list(t.exterior.coords)[:3]
            if Polygon(c).exterior.is_ccw is False:
                c = c[::-1]
            f = []
            for v in c:
                key = (round(v[0], 6), round(v[1], 6))
                if key not in index:
                    index[key] = len(verts)
                    verts.append(key)
                f.append(index[key])
            faces.append(f)
        return trimesh.creation.extrude_triangulation(np.array(verts), np.array(faces), height)


def prepare(svg, width_mm=150.0, min_line_mm=0.8, gap_mm=0.4, step_mm=0.6, base_mm=1.2, margin_mm=3.0, progress=None,
            mode="lines"):
    """mode: "lines" = קווים שחוצים זה את זה מחולקים לשכבות בלי חיתוכים; "stack" = שכבה לכל צבע לפי סדר הציור.
progress: פונקציה אופציונלית שמקבלת משפט קצר על השלב הנוכחי (למסך ההתקדמות באתר).
מחזיר מילון עם svg (טקסט), stl (הכול בקובץ אחד), stl_zip (STL לכל שכבה), ומספרים לתצוגה."""
    if progress:
        progress("קוראת את הצורות בקובץ")
    colors = []
    shapes, skipped = read_shapes(svg, progress, colors)
    if not shapes:
        raise ValueError("no shapes")
    allb = unary_union([s.envelope for s in shapes]).bounds
    area_all = (allb[2] - allb[0]) * (allb[3] - allb[1])
    # רקע: צורה אחת שמכסה את רוב הציור
    keep = [i for i, s in enumerate(shapes) if s.area < 0.6 * area_all] or list(range(len(shapes)))
    shapes, colors = [shapes[i] for i in keep], [colors[i] for i in keep]
    x0, y0, x1, y1 = unary_union([s.envelope for s, c in zip(shapes, colors) if not _is_white(c)]
                                 or [s.envelope for s in shapes]).bounds
    k = width_mm / max(x1 - x0, 1e-9)

    # ליחידות מ"מ, עם ציר Y הפוך (ב-SVG הוא כלפי מטה, בהדפסה כלפי מעלה)
    def to_mm(g):
        from shapely import affinity
        return affinity.affine_transform(g, [k, 0, 0, -k, -x0 * k, y1 * k])

    shapes = [to_mm(s) for s in shapes]
    conflicts = 0
    if mode == "stack":
        if progress:
            progress("מסדרת שכבה לכל צבע לפי סדר הציור")
        shapes, color = stack_by_paint_order(shapes, colors)
        # ניקוי רצועות דקות מדי להדפסה שנשארות בין שכבות (פחות מחצי עובי הקו המינימלי)
        r = min_line_mm / 4
        cleaned, ccol = [], []
        for s, c in zip(shapes, color):
            s = s.buffer(-r, join_style="mitre").buffer(r, join_style="mitre").simplify(0.02, preserve_topology=True).buffer(0)
            if not s.is_empty and s.area > 0.05:
                cleaned.append(s)
                ccol.append(c)
        if not cleaned:
            raise ValueError("no shapes")
        remap = {lv: n for n, lv in enumerate(sorted(set(ccol)))}
        shapes, color = cleaned, [remap[c] for c in ccol]
        thin_before = 0
    else:
        if progress:
            progress(f"מעבה קווים דקים ({len(shapes)} צורות)")
        thin_before = sum(1 for s in shapes if _thickness(s) < min_line_mm)
        fixed = []
        for s in shapes:
            t = _thickness(s)
            if t < min_line_mm:
                s = s.buffer((min_line_mm - t) / 2, join_style="round")
            s = s.simplify(0.02, preserve_topology=True).buffer(0)
            if not s.is_empty:
                fixed.append(s)
        shapes = fixed
        if progress:
            progress("מחלקת לשכבות בלי חיתוכים")
        color, conflicts = color_layers(shapes, gap_mm)
    n_layers = max(color) + 1
    W, H = width_mm, (y1 - y0) * k

    # SVG במילימטרים, שכבה לכל צבע
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'width="{W + 2 * margin_mm:.2f}mm" height="{H + 2 * margin_mm:.2f}mm" '
           f'viewBox="{-margin_mm:.2f} {-margin_mm:.2f} {W + 2 * margin_mm:.2f} {H + 2 * margin_mm:.2f}">']
    for layer in range(n_layers):
        col = LAYER_COLORS[layer % len(LAYER_COLORS)]
        out.append(f'<g id="Layer_{layer + 1:02d}" inkscape:groupmode="layer" inkscape:label="שכבה {layer + 1}">')
        for s, c in zip(shapes, color):
            if c == layer:
                # חזרה לציר Y של SVG
                from shapely import affinity
                sv = affinity.affine_transform(s, [1, 0, 0, -1, 0, H])
                out.append(f'<path d="{_svg_path(sv)}" fill="{col}" fill-rule="evenodd"/>')
        out.append("</g>")
    out.append("</svg>")
    svg_out = "\n".join(out)

    # STL: לוח בסיס + גוף לכל שכבה, כל שכבה גבוהה מהקודמת ב-step_mm.
    # כל הקבצים באותן קואורדינטות, כך שטעינה שלהם יחד שומרת על המיקום.
    # כל שכבה נכתבת ל-STL ומשתחררת מיד, כדי לא להחזיק את כל הגופים בזיכרון (בשרת קטן זה מה שהפיל את הכלי).
    # ה-STL המשותף נבנה מחיבור המשולשים של כל השכבות (STL בינארי: כותרת 80 בתים, מספר משולשים, 50 בתים לכל משולש).
    import struct
    # כל גוף הופך מיד למשולשים של STL: אלפי אובייקטים של trimesh יחד תופסים הרבה יותר מהקובץ עצמו.
    parts, n_tris = [], 0
    stl_all = bytearray(b"DigiCraft STL".ljust(80, b" ") + struct.pack("<I", 0))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, body):
            nonlocal n_tris
            count = len(body) // 50
            with z.open(f"{name}.stl", "w") as fh:
                fh.write(b"DigiCraft STL".ljust(80, b" ") + struct.pack("<I", count))
                fh.write(body)
            n_tris += count
            stl_all.extend(body)
            parts.append(name)

        def body_of(mesh):
            return mesh.export(file_type="stl")[84:]

        if base_mm > 0:
            plate = box(-margin_mm, -margin_mm, W + margin_mm, H + margin_mm)
            add("base", body_of(_extrude(plate, base_mm)))
        for layer in range(n_layers):
            if progress:
                progress(f"בונה גוף תלת־ממדי לשכבה {layer + 1} מתוך {n_layers}")
            h = step_mm * (layer + 1)
            body = bytearray()
            for s, c in zip(shapes, color):
                if c != layer:
                    continue
                for p in ([s] if s.geom_type == "Polygon" else [q for q in getattr(s, "geoms", []) if q.geom_type == "Polygon"]):
                    if p.area > 0.01:
                        m = _extrude(p, h)
                        m.apply_translation([0, 0, base_mm])
                        body += body_of(m)
            if body:
                add(f"layer_{layer + 1:02d}", body)
    stl_zip = buf.getvalue()
    del buf
    stl_all[80:84] = struct.pack("<I", n_tris)
    return {
        "svg": svg_out, "stl": bytes(stl_all), "stl_zip": stl_zip, "parts": parts, "shapes": len(shapes), "layers": n_layers,
        "conflicts": conflicts, "thickened": thin_before, "skipped": skipped,
        "fill_colors": len({c for c in colors if not _is_white(c)}),
        "width": round(W + 2 * margin_mm, 1), "height": round(H + 2 * margin_mm, 1),
        "max_height": round(base_mm + step_mm * n_layers, 1),
    }
