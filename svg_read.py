"""
קריאת הצורות מקובץ SVG, לכל הכלים שהופכים SVG לקובץ למכונה (הדפסת תלת־ממד, רקמה).

מטפל במה ש-Inkscape, Illustrator, Figma ו-Canva באמת שומרים: transform על צורה או על שכבה, עיצוב שעובר בירושה
מהקבוצה, <use>, מרכאות בודדות, קידומת svg:, וקידוד UTF-16. טקסט חי ותמונות אינם צורות: הם רק נספרים.
"""
import math
import re
import xml.etree.ElementTree as ET

SHAPES = {"path", "polygon", "polyline", "rect", "circle", "ellipse", "line"}
_HIDDEN = {"defs", "symbol", "clipPath", "mask", "marker", "pattern", "linearGradient", "radialGradient", "style",
           "metadata", "title", "desc", "script", "foreignObject"}
_INHERIT = ("fill", "stroke", "stroke-width", "fill-rule", "visibility")
_PROPS = _INHERIT + ("display",)
_ELEM = re.compile(r"<(?:\w+:)?(path|polygon|polyline|rect|circle|ellipse|line)\b([^>]*)>", re.S)
_ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
MAX_ELEMENTS = 200_000          # הגנה מפני <use> מקונן שמתנפח


def decode(data):
    """בתים של קובץ SVG -> טקסט, לפי ה-BOM או הקידוד שכתוב בקובץ. זורק UnicodeDecodeError אם אי אפשר."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        m = re.match(rb"""\s*<\?xml[^>]*encoding\s*=\s*["']([\w.-]+)""", data)
        if not m:
            raise
        try:
            return data.decode(m.group(1).decode("ascii"))
        except LookupError:
            pass
        raise


def multiply(m, n):
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return (a * g + c * h, b * g + d * h, a * i + c * j, b * i + d * j, a * k + c * l + e, b * k + d * l + f)


def for_shapely(m):
    """shapely מסדר את המטריצה לפי שורות, SVG לפי עמודות."""
    a, b, c, d, e, f = m
    return [a, c, b, d, e, f]


def parse_transform(text):
    out = IDENTITY
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in _NUM.findall(args)]
        if name == "matrix" and len(v) == 6:
            m = tuple(v)
        elif name == "translate" and v:
            m = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            m = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate" and v:
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            m = (c, s, -s, c, 0, 0)
            if len(v) == 3:
                m = multiply(multiply((1, 0, 0, 1, v[1], v[2]), m), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX" and v:
            m = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY" and v:
            m = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        out = multiply(out, m)
    return out


def css_classes(svg):
    rules = {}
    for block in re.findall(r"<(?:\w+:)?style[^>]*>(.*?)</(?:\w+:)?style>", svg, re.S):
        block = re.sub(r"<!\[CDATA\[|\]\]>|/\*.*?\*/", "", block, flags=re.S)
        for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", block):
            props = dict(p.split(":", 1) for p in body.split(";") if ":" in p)
            props = {k.strip(): v.strip() for k, v in props.items()}
            for s in sel.split(","):
                s = s.strip()
                if s.startswith("."):
                    rules.setdefault(s[1:], {}).update(props)
    return rules


def _style(attrs, classes, parent):
    st = {k: parent[k] for k in _INHERIT if k in parent}
    own = {k: attrs[k] for k in _PROPS if k in attrs}
    for c in attrs.get("class", "").split():
        own.update(classes.get(c, {}))
    for p in attrs.get("style", "").split(";"):
        if ":" in p:
            k, v = p.split(":", 1)
            own[k.strip()] = v.strip()
    st.update({k: v.replace("!important", "").strip() for k, v in own.items()
               if not (v.strip() == "inherit" and k in _INHERIT)})
    if st.get("fill", "").lower() == "currentcolor":
        st["fill"] = "#000"
    if st.get("stroke", "").lower() == "currentcolor":
        st["stroke"] = "#000"
    return st


def _local(name):
    return name.rsplit("}", 1)[-1] if isinstance(name, str) else ""


def _loose(svg, classes, info):
    """קובץ שאינו XML תקין: קריאה פשוטה של כל צורה בנפרד, בלי קבוצות."""
    body = re.sub(r"<defs\b.*?</defs>", "", svg, flags=re.S)
    info["text"] = len(re.findall(r"<text\b", body))
    info["image"] = len(re.findall(r"<image\b", body))
    out = []
    for m in _ELEM.finditer(body):
        a = {k: v or w for k, v, w in _ATTR.findall(m.group(2))}
        st = _style(a, classes, {})
        if st.get("display") != "none" and st.get("visibility") != "hidden":
            out.append((m.group(1), a, st, parse_transform(a.get("transform"))))
    return out


def elements(svg):
    """כל הצורות הגלויות לפי סדר הציור: רשימת (תגית, מאפיינים, עיצוב, מטריצה), ומילון של מה שלא נקרא כצורה."""
    classes, info = css_classes(svg), {"text": 0, "image": 0}
    try:
        # הטקסט כבר מפוענח, אז הצהרת הקידוד שבראש הקובץ כבר לא נכונה
        root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", svg, count=1).lstrip("\ufeff \r\n\t"))
    except (ET.ParseError, ValueError):
        return _loose(svg, classes, info), info
    ids = {e.get("id"): e for e in root.iter() if e.get("id")} if "use" in svg else {}
    out = []

    def walk(e, style, matrix, uses):
        tag = _local(e.tag)
        if not tag or (tag in _HIDDEN and not (tag == "symbol" and uses)):
            return
        a = {_local(k): v for k, v in e.attrib.items()}
        st = _style(a, classes, style)
        if st.get("display") == "none":
            return
        if "transform" in a:
            matrix = multiply(matrix, parse_transform(a["transform"]))
        if tag in SHAPES:
            if st.get("visibility") not in ("hidden", "collapse"):
                out.append((tag, a, st, matrix))
                if len(out) > MAX_ELEMENTS:
                    raise ValueError("too many shapes")
        elif tag in ("text", "image"):
            info[tag] += 1
        elif tag == "use":
            ref = a.get("href", "").lstrip("#")
            if ref in ids and ref not in uses and len(uses) < 8:
                v = [float((_NUM.findall(a.get(k, "")) or [0])[0]) for k in ("x", "y")]
                walk(ids[ref], st, multiply(matrix, (1, 0, 0, 1, *v)), uses + (ref,))
        else:
            for child in e:
                walk(child, st, matrix, uses)

    walk(root, {}, IDENTITY, ())
    return out, info


def why_empty(svg):
    """הסבר בעברית למה לא נמצאו צורות, לפי מה שכן יש בקובץ."""
    info = elements(svg)[1]
    if info["text"]:
        return ("בקובץ יש רק טקסט חי, והכלי צריך צורות. ב-Illustrator: Type ← Create Outlines. "
                "ב-Inkscape: Path ← Object to Path. ואז לשמור שוב כ-SVG ולהעלות.")
    if info["image"]:
        return ("בקובץ יש רק תמונה (פיקסלים) בתוך SVG, בלי קווים וקטוריים. ב-Inkscape: לבחור את התמונה, "
                "Path ← Trace Bitmap, למחוק את התמונה המקורית ולשמור.")
    return "לא מצאתי בקובץ צורות."
