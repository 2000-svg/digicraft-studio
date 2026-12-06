import math
import re

import pyembroidery as pe
import pytest

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
<rect x="0" y="0" width="200" height="200" fill="#fff"/>
<circle cx="100" cy="100" r="70" fill="#B0173A"/>
<path d="M60 100 L100 60 L140 100 L100 140 Z" fill="#F9F4F1"/>
<path d="M20 180 C60 150 140 150 180 180" fill="none" stroke="#321E2A" stroke-width="6"/>
<path d="M20 20 L180 20" fill="none" stroke="#321E2A" stroke-width="1"/>
</svg>"""


def _longest_stitch(pat):
    last, longest = None, 0
    for x, y, c in pat.stitches:
        c &= pe.COMMAND_MASK
        if c == pe.STITCH:
            if last is not None:
                longest = max(longest, math.dist(last, (x, y)) / 10)
            last = (x, y)
        elif c in (pe.JUMP, pe.TRIM, pe.COLOR_CHANGE):
            last = (x, y) if c == pe.JUMP else None
    return longest


def test_svg_to_stitches_size_colors_and_no_long_stitches(app):
    import embroidery
    pat, info = embroidery.from_svg(SVG, width_mm=90)
    st = embroidery.pattern_stats(pat)
    # הרקע הלבן מושמט, ושלושה צבעים (אדום, לבן-שמנת, סגול כהה)
    assert st["colors"] == 3 and info["shapes"] == 4
    assert abs(st["width"] - 90) < 3
    assert st["stitches"] > 2000
    assert _longest_stitch(pat) <= 7


def test_knockout_avoids_stacked_fill():
    import embroidery
    full, _ = embroidery.from_svg(SVG.replace('fill="#F9F4F1"', 'fill="none"'), width_mm=90)
    knocked, _ = embroidery.from_svg(SVG, width_mm=90)
    # המעוין נתפר במקום האדום שמתחתיו, לא מעליו: לא הרבה יותר תפרים
    assert embroidery.pattern_stats(knocked)["stitches"] < embroidery.pattern_stats(full)["stitches"] * 1.15


@pytest.mark.parametrize("ext", ["dst", "pes", "exp", "jef", "vp3"])
def test_every_format_reads_back(tmp_path, ext):
    import embroidery
    pat, _ = embroidery.from_svg(SVG, width_mm=60)
    files, zpath = embroidery.export_all(pat, str(tmp_path / "d"))
    back = embroidery.read_file(files[ext])
    a, b = embroidery.pattern_stats(pat), embroidery.pattern_stats(back)
    assert a["stitches"] == b["stitches"]
    assert abs(a["width"] - b["width"]) < 1


def test_image_to_stitches(app, test_image):
    import embroidery
    pat, info = embroidery.from_image(test_image, width_mm=70, n_colors=4)
    st = embroidery.pattern_stats(pat)
    assert st["colors"] == 2  # רקע לבן מושמט: אדום וכחול
    assert abs(st["width"] - 70) < 3
    assert _longest_stitch(pat) <= 7


@pytest.fixture(scope="module")
def client(app):
    import web
    from fastapi.testclient import TestClient
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_embroidery_tool_runs_and_lands_in_gallery(client):
    assert "קובץ רקמה מציור" in client.get("/room/textile").text
    r = client.post("/tool/embroidery", data={"width_mm": "80", "hoop": "100x100", "outline": "on"},
                    files={"image": ("d.svg", SVG.encode(), "image/svg+xml")})
    assert r.status_code == 200
    m = re.search(r'/files/(embroidery_\d+)_all\.zip\?download=1', r.text)
    assert m, r.text[:2000]
    for ext in ("pes", "dst", "exp", "jef", "vp3", "gcode"):
        assert f"{m.group(1)}.{ext}" in r.text
    assert "נכנס בחישוק" in r.text
    assert client.get(f"/files/{m.group(1)}.pes").status_code == 200
    assert f"{m.group(1)}.pes" in client.get("/gallery").text


def test_hoop_warning(client):
    r = client.post("/tool/embroidery", data={"width_mm": "150", "hoop": "100x100"},
                    files={"image": ("d.svg", SVG.encode(), "image/svg+xml")})
    assert "לא נכנס בחישוק" in r.text


def test_convert_tool(client, tmp_path):
    import embroidery
    pat, _ = embroidery.from_svg(SVG, width_mm=60)
    p = tmp_path / "x.dst"
    pe.write(pat, str(p))
    r = client.post("/tool/embroidery-convert", data={"hoop": "100x100"},
                    files={"image": ("x.dst", p.read_bytes(), "application/octet-stream")})
    assert r.status_code == 200 and re.search(r"embroidery_\d+\.pes", r.text)
    r = client.post("/tool/embroidery-convert", data={}, files={"image": ("x.be", b"zz", "application/octet-stream")})
    assert "Save Stitch File" in r.text
    r = client.post("/tool/embroidery-convert", data={}, files={"image": ("x.pes", b"garbage", "application/octet-stream")})
    assert "לא הצלחתי לקרוא" in r.text


def test_gcode_for_grbl(tmp_path):
    import embroidery
    pat, _ = embroidery.from_svg(SVG, width_mm=60)
    st = embroidery.pattern_stats(pat)
    p = embroidery.write_gcode(pat, str(tmp_path / "d.gcode"), z_per_stitch=2.5, flip_y=True)
    lines = open(p, encoding="ascii").read().splitlines()
    zs = [float(l[4:]) for l in lines if l.startswith("G0 Z")]
    assert len(zs) == st["stitches"]
    assert zs == sorted(zs) and abs(zs[1] - zs[0] - 2.5) < 1e-6  # Z עולה בסיבוב אחד לכל תפר
    assert lines.count("M0") == st["colors"] - 1
    assert "G21" in lines and "G90" in lines and lines[-1] == "M2"
    xy = [tuple(float(t[1:]) for t in l.split()[1:]) for l in lines if l.startswith("G0 X")]
    xs, ys = [a for a, b in xy], [b for a, b in xy]
    # ממורכז סביב 0,0 ובתוך גודל הרקמה
    assert max(xs) - min(xs) <= st["width"] + 0.5 and abs(max(xs) + min(xs)) < 3
    # היפוך Y: הקו הדק שבראש הציור (y קטן ב-SVG) נמצא ב-Y חיובי
    flipped = embroidery.write_gcode(pat, str(tmp_path / "n.gcode"), flip_y=False)
    first_y = lambda path: next(float(l.split()[2][1:]) for l in open(path) if l.startswith("G0 X"))
    assert first_y(p) == -first_y(flipped)
