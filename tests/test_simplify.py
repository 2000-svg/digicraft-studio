"""בדיקות לפישוט וקטורים: המנוע עצמו, הבחירה בכלים, וכלי העזר "פישוט SVG"."""
import math
import re

import pytest

import simplify


def _wiggly_svg(n=2000):
    # קו ארוך עם הרבה נקודות כמעט על ישר אחד, כמו שהמנועים מייצרים
    pts = " ".join(f"L{i * 0.5:.4f} {50 + 0.01 * math.sin(i):.4f}" for i in range(1, n))
    lines = "".join(f'<line x1="{i}" y1="10" x2="{i + 1}" y2="10" stroke="#000" stroke-width="0.5"/>' for i in range(300))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 100">'
            f'<path d="M0 50 {pts}" fill="none" stroke="#000"/>{lines}'
            f'<circle cx="5" cy="5" r="0.3"/><circle cx="50" cy="50" r="20"/></svg>')


def test_rdp_keeps_corners():
    pts = [(0, 0), (1, 0.001), (2, 0), (2, 5), (2.001, 10)]
    out = simplify.rdp(pts, 0.1)
    assert out[0] == (0, 0) and out[-1] == (2.001, 10)
    assert (2, 0) in out and len(out) == 3


@pytest.mark.parametrize("level", ["light", "medium", "strong"])
def test_levels_reduce_points_and_size(level):
    src = _wiggly_svg()
    out = simplify.simplify_svg(src, level)
    b, a = simplify.stats(src), simplify.stats(out)
    assert a["points"] < b["points"] / 5
    assert a["kb"] < b["kb"]
    assert a["elements"] < b["elements"]  # 300 קווים מחוברים לנתיב אחד
    assert out.startswith("<svg") and out.rstrip().endswith("</svg>")


def test_strong_drops_tiny_shapes_only():
    out = simplify.simplify_svg(_wiggly_svg(), "strong")
    assert 'r="20"' in out and 'r="0.3"' not in out
    assert 'r="0.3"' in simplify.simplify_svg(_wiggly_svg(), "medium")


def test_none_and_unknown_level_leave_file_alone():
    src = _wiggly_svg(50)
    assert simplify.simplify_svg(src, "none") == src
    assert simplify.simplify_svg(src, "bogus") == src


def test_curves_are_rounded_not_broken():
    src = '<svg viewBox="0 0 100 100"><path d="M10.123456 10 C 20.987654 30, 40 30, 50.5555 10"/></svg>'
    out = simplify.simplify_svg(src, "medium")
    assert re.search(r'd="M10\.1 10 C 21 30, 40 30, 50\.6 10"', out)


@pytest.fixture(scope="module")
def client(app):
    import web
    from fastapi.testclient import TestClient
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_tool_page_shows_simplify_choice(client):
    r = client.get("/tool/guilloche")
    assert "פישוט וקטורים" in r.text and 'value="strong"' in r.text
    assert "פישוט וקטורים" not in client.get("/tool/relief").text  # אין SVG בכלי הזה


def test_tool_run_with_simplify_offers_simple_svg(client, test_image):
    with open(test_image, "rb") as fh:
        r = client.post("/tool/guilloche", data={"simplify": "medium"},
                        files={"image": ("t.png", fh, "image/png")})
    assert r.status_code == 200
    names = re.findall(r'/files/([\w.]+_simple\.svg)\?download=1', r.text)
    assert names, "no simplified download"
    assert "לפני" in r.text and "אחרי" in r.text
    f = client.get(f"/files/{names[0]}")
    assert f.status_code == 200 and "<svg" in f.text
    assert "sandbox" in f.headers.get("content-security-policy", "")
    assert names[0] in client.get("/gallery").text


def test_tool_run_without_simplify_has_no_extra_file(client, test_image):
    with open(test_image, "rb") as fh:
        r = client.post("/tool/waveform", data={"simplify": "none"}, files={"image": ("t.png", fh, "image/png")})
    assert r.status_code == 200 and "_simple.svg" not in r.text


def test_svg_simplify_helper_tool(client):
    assert "פישוט SVG" in client.get("/room/helpers").text
    r = client.post("/tool/svg-simplify", data={"simplify": "strong"},
                    files={"image": ("big.svg", _wiggly_svg().encode(), "image/svg+xml")})
    assert r.status_code == 200
    assert re.search(r'/files/svg_simplify_\d+_simple\.svg\?download=1', r.text)
    assert re.search(r'<img src="/files/svg_simplify_\d+\.png"', r.text)


def test_svg_simplify_rejects_non_svg(client):
    r = client.post("/tool/svg-simplify", data={"simplify": "medium"},
                    files={"image": ("x.png", b"\x89PNG....", "image/png")})
    assert "רק קובצי SVG" in r.text
