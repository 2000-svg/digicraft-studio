"""בדיקות לכלי "מצילום לשרטוט קווי"."""
import re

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


SHIRT = [(260, 100), (330, 85), (360, 110), (440, 110), (470, 85), (540, 100), (680, 200), (620, 280),
         (550, 240), (555, 620), (245, 620), (250, 240), (180, 280), (120, 200)]


@pytest.fixture(scope="module")
def shirt(tmp_path_factory):
    """חולצה אדומה על רקע בהיר, עם כיס וקו מכפלת כהים."""
    p = tmp_path_factory.mktemp("flat") / "shirt.jpg"
    img = Image.new("RGB", (800, 700), (225, 215, 200))
    d = ImageDraw.Draw(img)
    d.polygon(SHIRT, fill=(170, 30, 55))
    d.rectangle((300, 300, 380, 380), outline=(80, 10, 25), width=5)
    d.line([(250, 590), (555, 590)], fill=(80, 10, 25), width=5)
    img.save(p, quality=90)
    return str(p)


def _bbox_mm(svg, layer):
    g = re.search(rf'<g id="{layer}"[^>]*>(.*?)</g>', svg, re.S).group(1)
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", " ".join(re.findall(r'd="([^"]*)"', g)))]
    xs, ys = nums[0::2], nums[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def test_real_width_and_inner_lines(app, shirt):
    import flat_sketch
    out = flat_sketch.build(shirt, width_mm=500)
    x0, y0, x1, y1 = _bbox_mm(out["svg"], "outline")
    assert x1 - x0 == pytest.approx(500, abs=2)
    # יחס גובה לרוחב כמו בחולצה המקורית (560 / 535 פיקסלים)
    assert (y1 - y0) / (x1 - x0) == pytest.approx(535 / 560, rel=0.04)
    assert 'width="' in out["svg"] and 'mm"' in out["svg"]
    assert out["lines"] >= 2          # הכיס וקו המכפלת
    assert out["real_size"]


def test_symmetry_mirrors_around_center(app, shirt):
    import flat_sketch
    out = flat_sketch.build(shirt, width_mm=400, symmetry="left", detail="none")
    assert '<g id="center"' in out["svg"]
    assert '<g id="inner"' not in out["svg"]
    assert out["width"] == pytest.approx(400, abs=1)


def test_half_pattern_with_seam(app, shirt):
    import flat_sketch
    full = flat_sketch.build(shirt, width_mm=500, symmetry="left", detail="none")
    half = flat_sketch.build(shirt, width_mm=500, half=True, seam_mm=10, detail="none")
    assert half["half"] and half["symmetry"] == "left"
    assert half["piece_width"] == pytest.approx(full["width"] / 2, rel=0.03)
    sx0, _, sx1, _ = _bbox_mm(half["svg"], "seam")
    ox0, _, ox1, _ = _bbox_mm(half["svg"], "outline")
    assert ox0 - sx0 == pytest.approx(10, abs=1.5)     # תוספת תפר בצד החיצוני
    assert sx1 == pytest.approx(ox1, abs=0.5)           # ואין תוספת על הקפל
    assert "FOLD" in half["svg"]
    assert "SEAM" in half["dxf"] and half["dxf"].rstrip().endswith("EOF")


def test_plain_image_fails_cleanly(app, tmp_path):
    import flat_sketch
    p = tmp_path / "plain.png"
    Image.new("RGB", (300, 300), (200, 200, 200)).save(p)
    with pytest.raises(ValueError):
        flat_sketch.build(str(p))


def test_transparent_png_uses_alpha(app, tmp_path):
    import flat_sketch
    p = tmp_path / "t.png"
    img = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((50, 80, 250, 220), fill=(255, 255, 255, 255))
    img.save(p)
    out = flat_sketch.build(str(p), width_mm=100, detail="none")
    x0, y0, x1, y1 = _bbox_mm(out["svg"], "outline")
    assert (y1 - y0) == pytest.approx(70, abs=2)


def test_web_tool(client, shirt):
    page = client.get("/room/textile").text
    assert "מצילום לשרטוט קווי" in page
    with open(shirt, "rb") as fh:
        r = client.post("/tool/flat-sketch", files={"image": ("shirt.jpg", fh, "image/jpeg")},
                        data={"width_cm": "52,5", "symmetry": "left", "detail": "normal", "seam_mm": "10",
                              "half": "on", "smooth": "normal"})
    assert r.status_code == 200
    assert "הורדת DXF" in r.text and "52.5" in r.text
    assert "FOLD" in r.text


def test_web_bad_width(client, shirt):
    with open(shirt, "rb") as fh:
        r = client.post("/tool/flat-sketch", files={"image": ("shirt.jpg", fh, "image/jpeg")},
                        data={"width_cm": "abc"})
    assert "כמספר" in r.text
