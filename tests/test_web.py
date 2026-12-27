"""בדיקות לממשק החדש: כניסה, הרצת כלי, הורדות וגלריה."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture(scope="module")
def client(app):
    import web
    return TestClient(web.api)


def _png_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 120), "white")
    img.paste((176, 23, 58), (30, 30, 90, 90))
    img.save(buf, "PNG")
    return buf.getvalue()


def _login(client):
    r = client.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303


def test_pages_require_login(client):
    client.cookies.clear()
    for path in ("/", "/gallery", "/tool/contours", "/files/anything.png"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_wrong_password_rejected(client):
    client.cookies.clear()
    r = client.post("/login", data={"username": "mai", "password": "nope", "next": "/"})
    assert "שגויים" in r.text
    client.cookies.clear()


def test_open_redirect_blocked(client):
    client.cookies.clear()
    r = client.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "//evil.com"}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_home_shows_rooms_and_rooms_list_their_tools(client):
    _login(client)
    import web
    home = client.get("/").text
    assert "/tool/" not in home  # בדף הבית רואים רק חדרים, לא את כל הכלים
    for c in web.CATEGORIES:
        assert f'/room/{c["slug"]}' in home
    for t in web.CATALOG.values():
        room = client.get(f'/room/{t["category"]}').text
        assert f'/tool/{t["slug"]}' in room
    assert client.get("/room/nope").status_code == 200 and "/tool/" not in client.get("/room/nope").text
    assert client.get("/tool/contours").text.count('href="/room/laser"') >= 1


def test_run_tool_and_download(client):
    _login(client)
    r = client.post("/tool/contours", files={"image": ("a.png", _png_bytes(), "image/png")})
    assert r.status_code == 200 and "הורדת SVG" in r.text
    import re
    name = re.search(r'/files/([^"?]+\.svg)\?download=1', r.text).group(1)
    d = client.get(f"/files/{name}?download=1")
    assert d.status_code == 200 and b"<svg" in d.content


def test_run_without_image_shows_error(client):
    _login(client)
    r = client.post("/tool/contours")
    assert "צריך להעלות תמונה" in r.text


def test_non_image_upload_rejected(client):
    _login(client)
    r = client.post("/tool/contours", files={"image": ("x.exe", b"MZ", "application/octet-stream")})
    assert "רק תמונות" in r.text


def test_path_traversal_blocked(client):
    _login(client)
    assert client.get("/files/..%2Fusers.json").status_code == 404


def test_gallery_shows_creations(client):
    _login(client)
    r = client.get("/gallery")
    assert r.status_code == 200 and "shot" in r.text


def test_hebrew_labels():
    import web
    assert web.hebrew_label("אריגת ז'קארד (Jacquard Weave)") == "אריגת ז'קארד"
    assert web.hebrew_label("Teletext Pattern (פסי שידור ורטרו CRT)") == "פסי שידור ורטרו CRT"
    assert web.hebrew_label("Dark Cyber / Acid Print") == "Dark Cyber / Acid Print"


@pytest.mark.parametrize("slug", ["svg-to-3d", "to-stl"])
def test_upload_again_from_job_page(client, slug):
    """מדף התוצאה (/job/...) אפשר להעלות שוב: הטופס נשלח לכלי ולא לכתובת של העבודה."""
    import re
    import time
    _login(client)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 50"><path d="M5 5h20v20h-20z"/></svg>'
    url = f"/tool/{slug}"
    for _ in range(2):
        r = client.post(url, files={"image": ("a.svg", svg, "image/svg+xml")})
        for _ in range(100):
            if 'http-equiv="refresh"' not in r.text:
                break
            time.sleep(0.1)
            r = client.get(str(r.url))
        assert r.status_code == 200 and r.url.path.startswith("/job/") and "/files/" in r.text
        url = re.search(r'<form class="card panel"[^>]*action="([^"]+)"', r.text).group(1)
        assert url == f"/tool/{slug}"
    lost = client.get(f"/job/nope?tool={slug}").text
    assert "לא מצאתי את העבודה" in lost and f'action="/tool/{slug}"' in lost
