"""בדיקות: פישוט קבצים מ-Inkscape, התאמת דף, שכבות בקווי גובה, והכנה להדפסת תלת־ממד."""
import io
import re
import time
import zipfile

import pytest

import print3d_prep
import simplify

# קובץ בסגנון Inkscape: פקודות יחסיות, עקומות, הציור רחוק מחוץ לדף, קווים דקים ממולאים
OFFPAGE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000000 500000" width="1000000" height="500000">'
           '<style>.a{fill:#692b1e}</style>'
           + "".join(
               f'<path class="a" style="opacity:1;vector-effect:none;fill:#692b1e" d="m -300000,{-900000 + i * 3} '
               + " ".join("c 1,0 2,0.01 3,0" for _ in range(60)) + " v 0.8 "
               + " ".join("c -1,0 -2,-0.01 -3,0" for _ in range(60)) + ' z"/>'
               for i in range(8))
           + '</svg>')


def test_offpage_drawing_is_moved_onto_page():
    bbox = simplify.drawing_bbox(OFFPAGE)
    assert bbox[0] == pytest.approx(-300000) and bbox[1] == pytest.approx(-900000)
    out = simplify.simplify_svg(OFFPAGE, "medium")
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', out).group(1).split()]
    assert vb[0] < -300000 < vb[0] + vb[2] and vb[2] < 1000


def test_relative_curves_are_simplified_without_collapsing_thin_shapes():
    out = simplify.simplify_svg(OFFPAGE, "strong")
    assert simplify.stats(out)["points"] < simplify.stats(OFFPAGE)["points"] / 3
    assert "vector-effect" not in out and "fill:#692b1e" in out
    # every thin shape is still there and still has some area
    shapes, _ = print3d_prep.read_shapes(out)
    assert len(shapes) == 8 and all(s.area > 50 for s in shapes)


def test_contours_layers(app, test_image):
    out = app.generate_contours(test_image, 9, 3.0, "#e86c52", "#141414", 3, True, "guest")
    svg = open(out[1], encoding="utf-8").read()
    assert svg.count('inkscape:groupmode="layer"') == 1 + 3  # רקע + 3 שכבות
    assert 'stroke="#0000FF"' in svg and 'stroke="#FF0000"' in svg
    plain = open(app.generate_contours(test_image, 9, 3.0, "#e86c52", "#141414", 0, False, "guest")[1], encoding="utf-8").read()
    assert "groupmode" not in plain


def _crossing_lines():
    # שני קווים שחוצים זה את זה + קו שלישי רחוק, + רקע
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<rect width="100" height="100" fill="#111"/>'
            '<path d="M10 50 L90 50" stroke="#000" stroke-width="0.2" fill="none"/>'
            '<path d="M50 10 L50 90" stroke="#000" stroke-width="0.2" fill="none"/>'
            '<path d="M10 95 L90 95" stroke="#000" stroke-width="0.2" fill="none"/></svg>')


def test_print3d_layers_have_no_crossings_and_respect_gap():
    out = print3d_prep.prepare(_crossing_lines(), width_mm=80, min_line_mm=0.8, gap_mm=0.5)
    assert out["shapes"] == 3 and out["layers"] == 2 and out["thickened"] == 3
    shapes, _ = print3d_prep.read_shapes(out["svg"])
    groups = re.findall(r'<g id="Layer_\d+"[^>]*>(.*?)</g>', out["svg"], re.S)
    for g in groups:
        layer_shapes, _ = print3d_prep.read_shapes(f'<svg>{g}</svg>')
        for i, a in enumerate(layer_shapes):
            assert a.length / 2 > 1  # thickened shapes are real, not slivers
            for b in layer_shapes[i + 1:]:
                assert a.distance(b) >= 0.5 - 1e-6
    import trimesh
    z = zipfile.ZipFile(io.BytesIO(out["stl_zip"]))
    assert sorted(z.namelist()) == ["base.stl", "layer_01.stl", "layer_02.stl"]
    for n in z.namelist():
        m = trimesh.load(io.BytesIO(z.read(n)), file_type="stl")
        assert m.is_watertight
    whole = trimesh.load(io.BytesIO(out["stl"]), file_type="stl")
    assert whole.bounds[1][2] > whole.bounds[0][2]


@pytest.fixture(scope="module")
def client(app):
    import web
    from fastapi.testclient import TestClient
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_print3d_tool_page_and_run(client):
    r = client.get("/tool/svg-to-3d")
    assert r.status_code == 200 and "רווח מינימלי" in r.text
    r = client.post("/tool/svg-to-3d", data={"width_mm": "80", "min_line_mm": "0.8", "gap_mm": "0.5"},
                    files={"image": ("lines.svg", _crossing_lines().encode(), "image/svg+xml")},
                    follow_redirects=False)
    # העבודה רצה ברקע: מקבלים הפניה לדף התקדמות שמתעדכן לבד עד שהתוצאה מוכנה
    assert r.status_code == 303 and r.headers["location"].startswith("/job/")
    job_url = r.headers["location"]
    for _ in range(300):
        r = client.get(job_url)
        assert r.status_code == 200
        if 'http-equiv="refresh"' not in r.text:
            break
        assert "עובדת על lines.svg" in r.text
        time.sleep(0.1)
    mf = re.search(r'/files/(print3d_layers_\d+_stl\.zip)\?download=1', r.text)
    assert re.search(r'/files/print3d_layers_\d+\.stl\?download=1', r.text)
    assert mf and "2 שכבות" in r.text
    assert client.get(f"/files/{mf.group(1)}").status_code == 200
    assert mf.group(1) in client.get("/gallery").text


def test_print3d_unknown_job_shows_friendly_message(client):
    r = client.get("/job/does-not-exist")
    assert r.status_code == 200 and "נסי להעלות שוב" in r.text


def test_print3d_progress_callback_reports_stages():
    stages = []
    print3d_prep.prepare(_crossing_lines(), width_mm=80, progress=stages.append)
    assert stages[0].startswith("קוראת") and any("שכבה" in m for m in stages)


def test_evenodd_fast_path_matches_xor():
    from shapely.geometry import Polygon
    sq = lambda a, b: Polygon([(a, a), (b, a), (b, b), (a, b)])
    rings = [sq(0, 10), sq(1, 9), sq(2, 8), sq(20, 25)]  # ריבוע, חור, אי בתוך החור, וריבוע נפרד
    fast, slow = print3d_prep._evenodd(rings), print3d_prep._evenodd_slow(rings)
    assert fast.equals(slow) and abs(fast.area - (100 - 64 + 36 + 25)) < 1e-9


def _stacked_shadow():
    # שלושה ריבועים בגוונים, כל אחד מעל הקודם ומוזז קצת (כמו אפקט צל), ופס לבן שחותך את כולם
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<rect x="20" y="20" width="50" height="50" fill="#333"/>'
            '<rect x="15" y="15" width="50" height="50" fill="#777"/>'
            '<rect x="10" y="10" width="50" height="50" fill="#bbb"/>'
            '<rect x="0" y="35" width="100" height="5" fill="#fff"/></svg>')


def test_stack_mode_one_layer_per_colour_in_paint_order():
    out = print3d_prep.prepare(_stacked_shadow(), width_mm=70, mode="stack")
    assert out["layers"] == 3 and out["parts"] == ["base", "layer_01", "layer_02", "layer_03"]
    layers = re.findall(r'<g id="Layer_\d+".*?</g>', out["svg"], re.S)
    areas = []
    for g in layers:
        shapes, _ = print3d_prep.read_shapes(f'<svg>{g}</svg>')
        areas.append(sum(s.area for s in shapes))
    # השכבה העליונה (האחרונה שצוירה) שלמה פרט לפס הלבן; התחתונות רואות רק את מה שבולט מתחת לה
    top_full = 50 * 50 - 50 * 5
    scale = (70 / 60) ** 2
    assert abs(areas[2] - top_full * scale) / (top_full * scale) < 0.03
    assert areas[0] < areas[2] and areas[1] < areas[2]


def test_stack_mode_from_tool_page(client):
    r = client.post("/tool/svg-to-3d", data={"mode": "stack", "width_mm": "70"},
                    files={"image": ("shadow.svg", _stacked_shadow().encode(), "image/svg+xml")})
    for _ in range(300):
        if 'http-equiv="refresh"' not in r.text:
            break
        time.sleep(0.1)
        r = client.get(str(r.url))
    assert "3 שכבות, אחת לכל צבע" in r.text
