"""חדר פלטות צבעים: הדפים, מעבר הקודים, וספריית הפלטות."""
import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def _csrf(client):
    page = client.get("/tool/palette-build").text
    return re.search(r'data-csrf="([^"]+)"', page).group(1)


def test_room_lists_all_palette_tools(client):
    room = client.get("/room/colors").text
    slugs = ["palette-build", "palette-preview", "palette-check", "palette-library", "palette"]
    pos = [room.index(f"/tool/{s}\"") for s in slugs]
    assert pos == sorted(pos)          # ארבעת הכלים קודם, ואחריהם החוטים והקבצים
    for s in slugs[:4]:
        page = client.get(f"/tool/{s}").text
        assert "palette_studio.js" in page and f'aria-current="page"' in page


def test_palette_tool_prefills_codes_and_links_back(client):
    page = client.get("/tool/palette?codes=B0173A-a1716e").text
    assert 'value="#B0173A #A1716E"' in page
    r = client.post("/tool/palette", data={"codes": "#B0173A #A1716E", "n_colors": "6", "filament": "PLA Basic"})
    assert "/tool/palette-preview?codes=B0173A-A1716E" in r.text


def test_studio_post_redirects(client):
    r = client.post("/tool/palette-check", follow_redirects=False)
    assert r.status_code == 303


def test_library_save_update_delete(client):
    token = _csrf(client)
    h = {"X-CSRF": token}
    assert client.post("/api/palettes", json={"name": "x", "colors": ["#B0173A"]}).status_code == 401  # בלי csrf
    r = client.post("/api/palettes", headers=h, json={"name": "  שקיעה  ", "colors": ["b0173a", "#A1716E", "#a1716e", "bad", "#12"]})
    assert r.status_code == 200
    p = r.json()["palette"]
    assert p["name"] == "שקיעה" and p["colors"] == ["#B0173A", "#A1716E"]
    r = client.post("/api/palettes", headers=h, json={"id": p["id"], "name": "שקיעה 2", "colors": ["#321E2A"]})
    mine = r.json()["palettes"]
    assert len([x for x in mine if x["id"] == p["id"]]) == 1 and mine[0]["name"] == "שקיעה 2"
    assert client.get("/api/palettes").json()["palettes"][0]["colors"] == ["#321E2A"]
    assert client.post("/api/palettes", headers=h, json={"name": "ריק", "colors": []}).status_code == 400
    r = client.post("/api/palettes/delete", headers=h, json={"id": p["id"]})
    assert all(x["id"] != p["id"] for x in r.json()["palettes"])


def test_library_needs_login(app):
    import web
    anon = TestClient(web.api)
    assert anon.get("/api/palettes").status_code == 401
