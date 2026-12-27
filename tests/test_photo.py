"""תמונות גדולות: נפתחות מוקטנות, כדי שהשרת (512MB) לא ייפול."""
import re

import numpy as np
import pytest
from PIL import Image


@pytest.fixture(scope="module")
def big(app, tmp_path_factory):
    """אותו ציור כ-JPG וכ-PNG שקוף, 4400x3300."""
    d = tmp_path_factory.mktemp("big")
    a = np.zeros((3300, 4400, 4), np.uint8)
    a[800:2500, 1000:3000] = (200, 60, 90, 255)
    Image.fromarray(a).save(d / "a.png")
    flat = Image.new("RGB", (4400, 3300), "white")
    flat.paste((200, 60, 90), (1000, 800, 3000, 2500))
    exif = Image.Exif()
    exif[0x0112] = 6                      # צולם לאורך: צריך סיבוב של 90 מעלות
    flat.save(d / "a.jpg", exif=exif)
    return d


@pytest.mark.parametrize("name,mode", [("a.jpg", "RGB"), ("a.png", "RGBA")])
def test_big_photo_opens_small(big, name, mode):
    import photo
    img = photo.open_photo(big / name)
    assert img.size == (2000, 1500) and img.mode == mode
    r, g, b = img.getpixel((900, 750))[:3]
    assert abs(r - 200) < 6 and abs(g - 60) < 6 and abs(b - 90) < 6
    if mode == "RGBA":
        assert img.getpixel((10, 10))[3] == 0 and img.getpixel((900, 750))[3] == 255


def test_small_photo_is_untouched(app, test_image):
    import photo
    assert photo.open_photo(test_image).tobytes() == Image.open(test_image).tobytes()


def test_transpose_follows_camera_rotation(big):
    import photo
    assert photo.open_photo(big / "a.jpg", 1100, transpose=True).size == (825, 1100)


def test_contours_of_big_photo_keep_original_units(app, big):
    svg = open(app.generate_contours(str(big / "a.jpg"), 5, 4.5, "#ffffff", "#000000")[1], encoding="utf-8").read()
    assert 'viewBox="0 0 4400 3300"' in svg
    xs = [float(x) for x in re.findall(r"[ML] ([\d.]+) [\d.]+", svg)]
    assert abs(min(xs) - 1000) < 15 and abs(max(xs) - 3000) < 15


def test_too_many_pixels_gives_clear_message(app, big, monkeypatch):
    import photo
    import web
    from fastapi.testclient import TestClient
    monkeypatch.setattr(photo, "MAX_PIXELS", 1_000_000)
    c = TestClient(web.api)
    c.post("/login", data={"username": "mai", "password": "TestPass12345"})
    for slug in ("contours", "sand-dots", "embroidery"):
        with open(big / "a.png", "rb") as fh:
            r = c.post(f"/tool/{slug}", files={"image": ("a.png", fh, "image/png")})
        assert photo.TOO_BIG in r.text, slug
