"""SVG או תמונה ל-STL: גוף סגור, מידות נכונות, ודף הכלי."""
import io
import re
import time

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw


@pytest.fixture(scope="module")
def maker(app):
    import stl_maker
    return stl_maker


def _ring(bg="white", size=600):
    """טבעת כחולה עם עיגול שחור באמצע."""
    im = Image.new("RGBA", (size, size), bg)
    d = ImageDraw.Draw(im)
    u = size / 600
    d.ellipse([v * u for v in (100, 100, 500, 500)], fill=(40, 120, 220, 255))
    d.ellipse([v * u for v in (200, 200, 400, 400)], fill=(0, 0, 0, 255))
    return im


def _solid(out):
    m = trimesh.load(io.BytesIO(out["stl"]), file_type="stl")
    assert m.is_watertight and m.is_winding_consistent and m.volume > 0
    assert np.allclose(m.bounds[0], 0, atol=1e-4)
    return m


# מידות במ"מ, transform, טקסט, קו בלי מילוי: כל מה שכלי השכבות מדלג עליו
SVG = ("<svg xmlns='http://www.w3.org/2000/svg' width='100mm' height='60mm' viewBox='0 0 100 60'>"
       "<g transform='translate(10 10)'><rect width='40' height='20'/>"
       "<text x='45' y='18' font-family='Heebo' font-size='20'>מאי</text>"
       "<path d='M0 30 H80' fill='none' stroke='#000' stroke-width='2'/></g></svg>")


def test_svg_size_and_volume(maker, tmp_path):
    p = tmp_path / "a.svg"
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="40mm" viewBox="0 0 50 40">'
                 '<path fill-rule="evenodd" d="M5 5H45V25H5Z M15 10H35V20H15Z"/></svg>', encoding="utf-8")
    m = _solid(maker.make(maker.open_input(str(p)), width_mm=80, height_mm=5))
    assert np.allclose(m.extents, [80, 40, 5], atol=0.2)
    assert m.volume == pytest.approx((80 * 40 - 40 * 20) * 5, rel=0.01)      # החור נשאר חור


def test_svg_with_transform_text_and_stroke(maker, tmp_path):
    p = tmp_path / "a.svg"
    p.write_text(SVG, encoding="utf-8")
    out = maker.make(maker.open_input(str(p)), width_mm=80, height_mm=2)
    m = _solid(out)
    assert out["pieces"] >= 5 and m.extents[0] == pytest.approx(80, abs=0.2) and m.extents[1] == pytest.approx(31, abs=0.4)
    plate = maker.make(maker.open_input(str(p)), width_mm=80, height_mm=2, plate="rect", plate_mm=1, margin_mm=5)
    assert plate["pieces"] == 1 and _solid(plate).extents[2] == pytest.approx(3, abs=0.01)
    assert plate["width"] == pytest.approx(90, abs=0.2)


def test_svg_drawn_outside_the_page_and_without_viewbox(maker, tmp_path):
    p = tmp_path / "a.svg"
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect x="-3000" y="-3000" width="40" height="20"/></svg>')
    assert _solid(maker.make(maker.open_input(str(p)), width_mm=40)).extents[1] == pytest.approx(20, abs=0.3)
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10cm" height="10cm"><circle cx="100" cy="100" r="50"/></svg>')
    assert _solid(maker.make(maker.open_input(str(p)), width_mm=40)).extents[1] == pytest.approx(40, abs=0.3)


@pytest.mark.parametrize("bg", ["white", (0, 0, 0, 0), (250, 220, 90, 255)])
def test_png_levels_one_step_per_colour(maker, bg):
    out = maker.make(_ring(bg), mode="levels", width_mm=60, height_mm=4, n_colors=6)
    assert [z for z, _c in out["levels"]] == [2, 4]          # בלי מדרגה מיותרת מה-anti-aliasing
    m = _solid(out)
    assert m.volume == pytest.approx(np.pi * (30 ** 2 * 2 + 15 ** 2 * 2), rel=0.02)


def test_thin_lines_do_not_add_a_false_colour(maker):
    im = Image.new("RGBA", (3200, 3200), (20, 20, 20, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((1200, 1200, 2000, 2000), fill=(232, 108, 82, 255))
    for i in range(12):
        d.ellipse((200 + 40 * i, 200 + 40 * i, 3000 - 40 * i, 3000 - 40 * i), outline=(232, 108, 82, 255), width=3)
    im = im.resize((1100, 1100), Image.LANCZOS)
    assert len(maker.make(im, mode="levels", width_mm=150)["levels"]) == 1


def test_light_parts_and_mirror(maker):
    im = _ring("black")
    out = maker.make(im, pick="light", width_mm=60, height_mm=2)
    assert _solid(out).volume == pytest.approx(np.pi * (30 ** 2 - 15 ** 2) * 2, rel=0.03)
    el = Image.new("RGB", (300, 300), "white")
    ImageDraw.Draw(el).polygon([(50, 50), (100, 50), (100, 200), (250, 200), (250, 250), (50, 250)], fill="black")
    a = _solid(maker.make(el.convert("RGBA"), width_mm=40))
    b = _solid(maker.make(el.convert("RGBA"), width_mm=40, mirror=True))
    assert a.center_mass[0] < 18 and b.center_mass[0] > 22


@pytest.mark.parametrize("plate", ["none", "outline", "rect"])
def test_relief_is_watertight(maker, plate):
    out = maker.make(_ring(), mode="relief", width_mm=60, height_mm=3, plate=plate, plate_mm=1, margin_mm=4)
    m = _solid(out)
    assert out["height"] == pytest.approx(4, abs=0.1)
    assert out["width"] == pytest.approx(60 if plate == "none" else 68, abs=0.8)
    assert m.volume > 0


def test_shadow_on_scan_is_not_part_of_the_drawing(maker):
    a = np.full((500, 500, 3), 245, np.float32)
    y, x = np.mgrid[0:1:500j, 0:1:500j]
    a -= (90 * np.clip(x + y - 0.6, 0, 2) ** 2 / 1.96)[..., None]
    a[200:300, 150:350] = 20
    im = Image.fromarray(a.astype(np.uint8)).convert("RGBA")
    out = maker.make(im, width_mm=40)
    assert out["pieces"] == 1 and out["depth"] == pytest.approx(20, abs=0.4)


def test_thin_lines_are_reported_and_can_be_thickened(maker):
    im = Image.new("RGBA", (1000, 1000), "white")
    ImageDraw.Draw(im).line((50, 500, 950, 500), fill="black", width=3)
    assert maker.make(im, width_mm=90)["thin"] > 0.9
    thick = maker.make(im, width_mm=90, grow_mm=0.4)
    assert thick["thin"] < 0.05 and thick["depth"] == pytest.approx(1.1, abs=0.15)


def test_empty_and_broken_files(maker, tmp_path):
    with pytest.raises(ValueError, match="לא מצאתי"):
        maker.make(Image.new("RGBA", (100, 100), (0, 0, 0, 0)))
    p = tmp_path / "a.svg"
    for text in ("not svg", "<svg><path d='M0 0"):
        p.write_text(text)
        with pytest.raises(ValueError, match="לא הצלחתי"):
            maker.open_input(str(p))


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    c.post("/login", data={"username": "mai", "password": "TestPass12345"})
    return c


def _run(client, name, data, kind, **form):
    r = client.post("/tool/to-stl", data=form, files={"image": (name, data, kind)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/job/")
    for _ in range(300):
        page = client.get(r.headers["location"]).text
        if 'http-equiv="refresh"' not in page:
            return page
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_tool_page_svg_png_and_errors(client):
    assert "יצירת STL" in client.get("/tool/to-stl").text
    assert client.get("/room/print3d").text.index("/tool/to-stl") < client.get("/room/print3d").text.index("/tool/relief")
    buf = io.BytesIO()
    _ring().save(buf, "PNG")
    for args in (("a.svg", SVG.encode(), "image/svg+xml"), ("a.png", buf.getvalue(), "image/png")):
        page = _run(client, *args, mode="levels", plate="rect")
        name = re.search(r"/files/(to_stl_\d+\.stl)\?download=1", page).group(1)
        m = trimesh.load(io.BytesIO(client.get(f"/files/{name}").content), file_type="stl")
        assert m.is_watertight
        assert name in client.get("/gallery").text
    assert "לא הצלחתי לקרוא את ה-SVG" in _run(client, "b.svg", b"hello", "image/svg+xml")
    r = client.post("/tool/to-stl", files={"image": ("a.exe", b"x", "application/octet-stream")})
    assert "לא נתמך" in r.text
