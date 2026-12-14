"""מכונת כתיבה צבעונית: פריסה, צבעים, SVG ודף הכלי."""
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

import typewriter as tw


def test_every_letter_becomes_one_block_and_spaces_do_not():
    rects, height = tw.layout("שלום world 12!")
    assert len(rects) == len("שלוםworld12!")
    assert height > 0


def test_auto_direction_per_line():
    rects, _ = tw.layout("אב\nab", width=100, margin=10)
    he = [r for r in rects if r[4] in "אב"]
    en = [r for r in rects if r[4] in "ab"]
    assert he[0][0] > he[1][0]  # האות הראשונה בעברית מימין
    assert en[0][0] < en[1][0]  # באנגלית משמאל
    assert abs(he[0][0] + he[0][2] - 90) < 1e-6 and abs(en[0][0] - 10) < 1e-6


def test_long_text_wraps_inside_the_page():
    rects, height = tw.layout("מילה " * 200, size=6, width=120, margin=10)
    assert all(10 - 1e-6 <= x and x + w <= 110 + 1e-6 for x, _, w, _, _ in rects)
    assert height > 100


def test_colors_by_group_and_final_letters():
    cmap = tw.color_map("cloud")
    assert tw.char_color("ם", cmap) == tw.char_color("מ", cmap)
    assert tw.char_color("A", cmap) == tw.char_color("a", cmap)
    assert tw.char_color("😀", cmap) == tw.OTHER_COLOR
    flat = tw.color_map("cloud", flat=True)
    assert len({tw.char_color(c, flat) for c in "בגדזחטכלמנספצקרשת"}) == 1


def test_svg_is_valid_with_a_layer_per_color():
    svg, info = tw.to_svg("שלום <b>&\"", palette="wild-jungle", flat=True)
    root = ET.fromstring(svg)
    groups = root.findall("{http://www.w3.org/2000/svg}g")
    assert len(groups) == info["colors"] <= 5
    assert root.get("width").endswith("mm")


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_tool_page_and_save(client):
    page = client.get("/tool/typewriter").text
    assert "tw-config" in page and "cloud" in page
    assert "/tool/typewriter" in client.get("/room/graphics").text
    r = client.post("/tool/typewriter", data={"text": "שלום עולם\nhello", "palette": "lipstick", "direction": "auto",
                                              "size": "6", "width": "150", "spacing": "0"})
    assert r.status_code == 200 and "הורדת SVG" in r.text
    name = r.text.split('href="/files/')[1].split("?")[0]
    assert name.endswith(".svg")
    assert "<rect" in client.get(f"/files/{name}").text
    assert "מכונת כתיבה" in client.get("/gallery").text


def test_empty_text_shows_error(client):
    r = client.post("/tool/typewriter", data={"text": "   "})
    assert "צריך להקליד" in r.text
