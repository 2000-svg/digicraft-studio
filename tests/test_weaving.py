"""חדר אריגה: הדפים נטענים, החדר מופיע בבית, ושליחת טופס חוזרת לדף."""
import pytest
from fastapi.testclient import TestClient

SLUGS = ["weave-calc", "weave-plaid", "weave-picture"]


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_home_and_room_list_weaving(client):
    assert "/room/weave" in client.get("/").text
    room = client.get("/room/weave").text
    pos = [room.index(f"/tool/{s}\"") for s in SLUGS]
    assert pos == sorted(pos)


@pytest.mark.parametrize("slug", SLUGS)
def test_weaving_pages(client, slug):
    page = client.get(f"/tool/{slug}").text
    assert "weaving.js" in page and 'aria-current="page"' in page
    for s in SLUGS:
        assert f"/tool/{s}\"" in page


def test_weaving_post_redirects(client):
    r = client.post("/tool/weave-calc", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/tool/weave-calc"


def test_weaving_samples_exist():
    import os
    import web
    for s in SLUGS:
        assert os.path.exists(os.path.join(os.path.dirname(web.__file__), "static", web.CATALOG[s]["sample"]))
