"""
פלטת צבעים: מוציאים פלטה מתמונה או מרשימת קודי צבע, ומקבלים:
  - קובצי פלטה: ASE (Adobe/Affinity/Procreate), GPL (Inkscape/GIMP/Krita), Procreate .swatches, JSON
  - לכל צבע: חוט DMC הקרוב ביותר ופילמנט Bambu הקרוב ביותר (לפי ΔE2000, מרחק שהעין מרגישה)
  - דף דוגמיות PNG

הכול רץ בשרת עם numpy ו-scikit-image (כבר בדרישות).
"""
import colorsys
import io
import json
import os
import re
import struct
import zipfile

import numpy as np
import PIL.Image
import PIL.ImageDraw
import PIL.ImageFont
from skimage.color import deltaE_ciede2000, rgb2lab

import photo

ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_COLORS = 16
MERGE_DE = 6.0          # שני צבעים קרובים מזה נחשבים אותו צבע

# 6 ספרות, עם # או בלי (כמו בקישור Coolors); 3 ספרות רק עם # (אחרת מילים כמו "bad" נתפסות)
_HEX = re.compile(r"(?<![0-9a-fA-F#])#?([0-9a-fA-F]{6})(?![0-9a-fA-F])|#([0-9a-fA-F]{3})(?![0-9a-fA-F])")


def _load(name):
    with open(os.path.join(ROOT, "data", name), encoding="utf-8") as fh:
        return json.load(fh)["colors"]


DMC = _load("dmc.json")                       # [code, name, "#RRGGBB"]
BAMBU = _load("bambu_filaments.json")         # [type, name, "#RRGGBB", code]
FILAMENT_TYPES = ["PLA Basic", "PLA Matte", "PLA Silk+", "PLA Silk", "PLA Lite", "PLA Tough+",
                  "PLA Translucent", "PETG HF", "PETG Translucent"]


def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*(int(round(c)) for c in rgb))


def parse_codes(text):
    """קודי צבע מכל טקסט: '#B0173A, a1716e', קישור Coolors ('coolors.co/264653-2a9d8f'), שורות CSS."""
    out = []
    # בקישור Coolors יש מקפים בין הקודים; כאן מספיק שה-regex לא דורש #
    for m in _HEX.finditer(text or ""):
        h = rgb_to_hex(hex_to_rgb(m.group(1) or m.group(2)))
        if h not in out:
            out.append(h)
        if len(out) >= MAX_COLORS:
            break
    return out


def _lab(rgbs):
    arr = np.asarray(rgbs, dtype=np.float64).reshape(-1, 1, 3) / 255.0
    return rgb2lab(arr).reshape(-1, 3)


def from_image(path, n_colors=6):
    """k-means במרחב Lab (מה שהעין רואה). מחזיר [(hex, אחוז)] מהצבע הנפוץ לנדיר."""
    img = photo.open_photo(path)
    img.thumbnail((220, 220))
    img = img.convert("RGBA")
    px = np.asarray(img).reshape(-1, 4)
    px = px[px[:, 3] > 128][:, :3]           # מדלגים על שקיפות
    if len(px) == 0:
        raise ValueError("empty image")
    lab = _lab(px)
    k = max(1, min(int(n_colors), MAX_COLORS, len(np.unique(px, axis=0))))
    rng = np.random.default_rng(7)
    # k-means++ התחלה
    centers = [lab[rng.integers(len(lab))]]
    for _ in range(1, k):
        d = np.min(((lab[:, None, :] - np.array(centers)[None]) ** 2).sum(-1), axis=1)
        if d.sum() == 0:
            break
        centers.append(lab[rng.choice(len(lab), p=d / d.sum())])
    centers = np.array(centers)
    for _ in range(25):
        lbl = np.argmin(((lab[:, None, :] - centers[None]) ** 2).sum(-1), axis=1)
        new = np.array([lab[lbl == i].mean(0) if np.any(lbl == i) else centers[i] for i in range(len(centers))])
        if np.allclose(new, centers, atol=0.05):
            break
        centers = new
    lbl = np.argmin(((lab[:, None, :] - centers[None]) ** 2).sum(-1), axis=1)
    counts = np.bincount(lbl, minlength=len(centers)).astype(float)
    # מאחדים קבוצות שהעין כמעט לא מבדילה ביניהן (למשל שני גוונים של אותו שחור)
    keep = []
    for i in np.argsort(-counts):
        if counts[i] == 0:
            continue
        if keep:
            d = deltaE_ciede2000(np.broadcast_to(centers[i], (len(keep), 3)), centers[keep])
            j = int(np.argmin(d))
            if d[j] < MERGE_DE:
                lbl[lbl == i] = keep[j]
                counts[keep[j]] += counts[i]
                counts[i] = 0
                continue
        keep.append(i)
    out = []
    for i in sorted(keep, key=lambda i: -counts[i]):
        # הצבע עצמו: ממוצע הפיקסלים האמיתיים של הקבוצה (ולא המרכז ב-Lab, שיכול לצאת מחוץ לטווח)
        rgb = px[lbl == i].mean(0)
        out.append((rgb_to_hex(rgb), round(100.0 * float(counts[i]) / float(counts.sum()), 1)))
    return out


_DMC_LAB = _lab([hex_to_rgb(c[2]) for c in DMC])
_BAMBU_LAB = _lab([hex_to_rgb(c[2]) for c in BAMBU])


def _nearest(hex_color, table_lab, table, mask=None):
    lab = _lab([hex_to_rgb(hex_color)])[0]
    d = deltaE_ciede2000(np.broadcast_to(lab, table_lab.shape), table_lab)
    if mask is not None:
        d = np.where(mask, d, np.inf)
    i = int(np.argmin(d))
    return table[i], float(d[i])


def closeness(de):
    """ΔE במילים: עד 2 כמעט זהה, עד 5 קרוב, עד 10 דומה, מעל זה רחוק."""
    if de <= 2:
        return "כמעט זהה"
    if de <= 5:
        return "קרוב"
    if de <= 10:
        return "דומה"
    return "רחוק"


def match(colors, filament="PLA Basic"):
    """לכל צבע: DMC ו-Bambu הקרובים ביותר. filament='all' מחפש בכל הסוגים."""
    mask = None if filament == "all" else np.array([b[0] == filament for b in BAMBU])
    if mask is not None and not mask.any():
        mask = None
    rows = []
    for hx, share in colors:
        dmc, d1 = _nearest(hx, _DMC_LAB, DMC)
        fil, d2 = _nearest(hx, _BAMBU_LAB, BAMBU, mask)
        rows.append({
            "hex": hx, "share": share,
            "dmc": {"code": dmc[0], "name": dmc[1], "hex": dmc[2], "de": round(d1, 1), "how": closeness(d1)},
            "bambu": {"type": fil[0], "name": fil[1], "hex": fil[2], "code": fil[3], "de": round(d2, 1),
                      "how": closeness(d2)},
        })
    return rows


# ------------------------------------------------------------------
# קובצי פלטה
# ------------------------------------------------------------------

def to_ase(rows, title="DigiCraft"):
    """Adobe Swatch Exchange: Illustrator, Photoshop, InDesign, Affinity, Procreate."""
    blocks = []

    def utf16(s):
        s = s[:60] + "\0"
        return struct.pack(">H", len(s)) + s.encode("utf-16-be")

    blocks.append(struct.pack(">H", 0xC001) + struct.pack(">I", len(utf16(title))) + utf16(title))
    for r in rows:
        name = utf16(r["hex"])
        rgb = [c / 255.0 for c in hex_to_rgb(r["hex"])]
        body = name + b"RGB " + struct.pack(">fff", *rgb) + struct.pack(">H", 2)   # 2 = רגיל (לא גלובלי)
        blocks.append(struct.pack(">H", 0x0001) + struct.pack(">I", len(body)) + body)
    blocks.append(struct.pack(">H", 0xC002) + struct.pack(">I", 0))
    return b"ASEF" + struct.pack(">HH", 1, 0) + struct.pack(">I", len(blocks)) + b"".join(blocks)


def to_gpl(rows, title="DigiCraft"):
    """GIMP Palette: Inkscape, GIMP, Krita."""
    lines = ["GIMP Palette", f"Name: {title}", "Columns: 0", "#"]
    for r in rows:
        rr, gg, bb = hex_to_rgb(r["hex"])
        lines.append(f"{rr:3d} {gg:3d} {bb:3d}\t{r['hex']} DMC {r['dmc']['code']}")
    return "\n".join(lines) + "\n"


def to_procreate(rows, title="DigiCraft"):
    """Procreate .swatches: קובץ ZIP עם Swatches.json (צבעים ב-HSB)."""
    sw = []
    for r in rows[:30]:
        h, s, v = colorsys.rgb_to_hsv(*(c / 255.0 for c in hex_to_rgb(r["hex"])))
        sw.append({"hue": h, "saturation": s, "brightness": v, "alpha": 1, "colorSpace": 0})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Swatches.json", json.dumps([{"name": title, "swatches": sw}]))
    return buf.getvalue()


def _font(size, bold=False):
    p = os.path.join(ROOT, "fonts", "Heebo[wght].ttf")
    try:
        f = PIL.ImageFont.truetype(p, size)
        try:
            f.set_variation_by_axes([700 if bold else 400])
        except Exception:
            pass
        return f
    except OSError:
        return PIL.ImageFont.load_default()


def swatch_sheet(rows, path):
    """דף דוגמיות: לכל צבע פס גדול, ומתחתיו ריבועים קטנים של DMC ו-Bambu להשוואה."""
    n = len(rows)
    cols = min(n, 4) if n > 4 else n
    nrows = (n + cols - 1) // cols
    cw, ch, pad = 300, 360, 24
    W, H = pad + cols * (cw + pad), pad + nrows * (ch + pad)
    im = PIL.Image.new("RGB", (W, H), "#F9F4F1")
    dr = PIL.ImageDraw.Draw(im)
    f_big, f_small, f_tiny = _font(26, True), _font(17), _font(14)
    ink, muted = "#321E2A", "#7A5F5C"
    for i, r in enumerate(rows):
        x0 = pad + (i % cols) * (cw + pad)
        y0 = pad + (i // cols) * (ch + pad)
        dr.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], 14, fill="#FFFFFF", outline="#EADAD1")
        dr.rounded_rectangle([x0 + 12, y0 + 12, x0 + cw - 12, y0 + 170], 10, fill=r["hex"])
        label = r["hex"] + (f"   {r['share']:g}%" if r["share"] is not None else "")
        dr.text((x0 + 14, y0 + 182), label, font=f_big, fill=ink)
        for j, (key, title) in enumerate((("dmc", "DMC"), ("bambu", "Bambu"))):
            m = r[key]
            yy = y0 + 226 + j * 64
            dr.rounded_rectangle([x0 + 14, yy, x0 + 64, yy + 50], 6, fill=m["hex"], outline="#EADAD1")
            name = f"{title} {m['code']}" if key == "dmc" else f"{m['type']}"
            dr.text((x0 + 76, yy + 2), name, font=f_small, fill=ink)
            dr.text((x0 + 76, yy + 26), f"{m['name'][:26]}  dE {m['de']:g}", font=f_tiny, fill=muted)
    im.save(path)
    return path


def export(rows, stem, title="DigiCraft palette"):
    """כותב את כל הקבצים ליד stem. מחזיר {סיומת: נתיב}."""
    files = {}
    files["png"] = swatch_sheet(rows, stem + ".png")
    with open(stem + ".ase", "wb") as fh:
        fh.write(to_ase(rows, title))
    files["ase"] = stem + ".ase"
    with open(stem + ".gpl", "w", encoding="utf-8") as fh:
        fh.write(to_gpl(rows, title))
    files["gpl"] = stem + ".gpl"
    with open(stem + ".swatches", "wb") as fh:
        fh.write(to_procreate(rows, title))
    files["swatches"] = stem + ".swatches"
    with open(stem + ".json", "w", encoding="utf-8") as fh:
        json.dump({"name": title, "colors": rows}, fh, ensure_ascii=False, indent=1)
    files["json"] = stem + ".json"
    return files
