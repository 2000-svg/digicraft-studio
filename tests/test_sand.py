"""בדיקות לחדר חול: נקודות וקווים, פיזור חול, ודף הסרטון."""
import io
import struct

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def _circle(bg="white", fg="black"):
    img = Image.new("RGB", (200, 160), bg)
    ImageDraw.Draw(img).ellipse((40, 20, 160, 140), fill=fg)
    return img


def test_load_follows_background(app):
    import sand
    d_light, _ = sand.load(_circle("white", "black"))
    d_dark, _ = sand.load(_circle("black", "white"))
    # בשני המקרים העיגול (הנושא) צפוף, והרקע ריק
    for d in (d_light, d_dark):
        assert d[80, 100] > 0.9 and d[5, 5] == 0
    d_inv, _ = sand.load(_circle(), invert=True)
    assert d_inv[80, 100] == 0 and d_inv[5, 5] > 0.9


def test_dots_stay_on_subject_and_dont_touch(app):
    import sand
    r = sand.dots(_circle(), n_points=800, width_mm=100, dot_max_mm=5, link_mode="near")
    assert len(r["xy"]) == 800 and len(r["links"]) > 0
    cx, cy = 100 * 100 / 200, 80 * 100 / 200
    dist = np.hypot(r["xy"][:, 0] - cx, r["xy"][:, 1] - cy)
    assert (dist < 31).all()                     # העיגול: רדיוס 60px = 30 מ"מ
    assert r["capped"] is not None and r["dia"].max() <= r["gap"] * 0.9 + 1e-6
    both, only_dots, only_links = sand.dots_svgs(r)
    assert 'width="100mm"' in both and both.count("<circle") == 800 and 'id="links"' in both
    assert 'id="links"' not in only_dots and "<circle" not in only_links


def test_pins_stl_is_valid(app):
    import sand
    import trimesh
    r = sand.dots(_circle(), n_points=300, width_mm=80, link_mode="none")
    tris, st = sand.pins_mesh(r, base_mm=1.2, pin_max_mm=3)
    data = sand.to_stl(tris)
    assert struct.unpack("<I", data[80:84])[0] == len(tris)
    m = trimesh.load(io.BytesIO(data), file_type="stl")
    assert m.bounds[0][2] == pytest.approx(0) and m.bounds[1][2] == pytest.approx(st["height"], abs=0.01)
    assert st["pins"] == 300 and st["min_dia"] >= 0.8


def test_drift_blows_one_side(app):
    import sand
    img = Image.new("RGB", (200, 200), "white")
    ImageDraw.Draw(img).rectangle((20, 20, 180, 180), fill="black")
    calm = sand.drift(img, n_points=3000, strength=0.1, scatter=0, fade=0, paper="white")
    windy = sand.drift(img, n_points=3000, strength=1.2, scatter=0.5, fade=0.6, paper="white", angle=0)
    # angle=0: החול עף שמאלה, אז הצד השמאלי מתדלדל והגרגרים יוצאים מהריבוע
    assert windy["count"] < calm["count"]
    assert (windy["xy"][:, 0] < 20 * 200 / 200 - 1).any()
    svg = sand.drift_svg(sand.drift(img, n_points=500, paper="black", color_mode="image"))
    assert 'id="paper"' in svg and "#141417" in svg


def test_sand_room_and_tools(client):
    r = client.get("/room/sand")
    assert r.status_code == 200
    for slug in ("sand-dots", "sand-drift", "sand-video"):
        assert f"/tool/{slug}" in r.text
    r = client.get("/tool/sand-video")
    assert r.status_code == 200 and "sand_video.js" in r.text


def _png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def test_run_sand_dots(client):
    r = client.post("/tool/sand-dots", files={"image": ("c.png", _png(_circle()), "image/png")},
                    data={"n_points": "600", "width_mm": "90", "link_mode": "near", "make_stl": "on"})
    assert r.status_code == 200 and 'class="alert"' not in r.text
    for kind in ("_dots.svg", "_links.svg", ".stl", ".png"):
        assert kind + "?download=1" in r.text


def test_run_sand_drift_and_errors(client):
    r = client.post("/tool/sand-drift", files={"image": ("c.png", _png(_circle()), "image/png")},
                    data={"paper": "white", "color_mode": "accent", "direction": "90"})
    assert r.status_code == 200 and ".svg?download=1" in r.text
    blank = Image.new("RGB", (100, 100), "white")
    r = client.post("/tool/sand-drift", files={"image": ("b.png", _png(blank), "image/png")}, data={})
    assert 'class="alert"' in r.text
    r = client.post("/tool/sand-dots", files={"image": ("x.txt", b"hello", "text/plain")}, data={})
    assert 'class="alert"' in r.text
