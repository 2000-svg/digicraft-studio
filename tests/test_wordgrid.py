"""בדיקות לחדר סכמות מילים: הרשת, ארבעת הסוגים, והדפים באתר."""
import re

import pytest
from fastapi.testclient import TestClient

import wordgrid as W
import wordgrid_font as F


def test_font_covers_hebrew_latin_digits():
    for ch in "אבגדהוזחטיכךלמםנןסעפףצץקרשת" + "ABCXYZabcxyz" + "0123456789" + ".,!?-":
        assert F.glyph(ch) is not None, ch


def test_hebrew_line_reads_right_to_left_and_numbers_stay():
    assert "".join(W.visual_order("שלום")) == "םולש"
    assert "".join(W.visual_order("מאי 2026")) == "2026 יאמ"
    assert "".join(W.visual_order("Hello")) == "Hello"


def test_grid_size_and_missing():
    g = W.build_grid("AB", margin=0)
    assert g.h == 7 and g.w == 5 + 1 + 5
    g = W.build_grid("ך", margin=0)
    assert g.h == 9                      # אותיות סופיות יורדות מתחת לקו
    assert W.build_grid("A☃", margin=0).missing == ["☃"]


def test_hebrew_word_first_letter_on_the_right():
    g = W.build_grid("אב", margin=0)
    first = {v for row in g.cells for v in row[-5:] if v}
    assert {g.letters[v]["ch"] for v in first} == {"א"}


def test_ttf_font_grid():
    g = W.build_grid("מאי", font="heebo", size=20)
    assert g.h > 10 and g.filled() > 30


def test_colors_svg_fixed_half_mm_cells():
    g = W.build_grid("שלום", margin=0)
    svg, info = W.colors_svg(g, shape="square")
    assert f'width="{g.w * 0.5:g}mm"' in svg and f'height="{g.h * 0.5:g}mm"' in svg
    assert info["colors"] == 4                       # ש ל ו ם, כל אות בצבע משלה
    assert svg.count("<path") == 4                   # ריבועים צמודים: צורה אחת לכל צבע
    for shape in ("tile", "circle", "diamond", "heart", "cross"):
        assert "<svg" in W.colors_svg(g, shape=shape)[0]


def test_ascii_letter_and_double():
    g = W.build_grid("I", margin=0)
    txt = W.ascii_text(g, fill="hash", double=False)
    assert txt.splitlines()[0] == "###"
    assert W.ascii_text(g, fill="hash").splitlines()[0] == "######"
    heb = W.ascii_text(W.build_grid("ו", margin=0), fill="letter", lro=True)
    assert heb.startswith("‭וווו")


def test_cross_plan_counts_and_pages():
    g = W.build_grid("AA", margin=0)
    plan = W.cross_plan(g, color_by="one", one_dmc="310")
    assert plan["stitches"] == g.filled() and plan["legend"][0]["code"] == "310"
    assert plan["width_cm"] == round(g.w / 14 * 2.54, 1)
    long = W.build_grid("ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 2)
    assert len(W.cross_pages(long, W.cross_plan(long))) > 1


def test_knit_card_24_wide_and_min_rows():
    pat = W.knit_pattern(W.build_grid("מאי"), orientation="along")
    assert all(len(r) == 24 for r in pat["rows"]) and len(pat["rows"]) >= 36
    pat = W.knit_pattern(W.build_grid("AB"), orientation="across")
    assert all(len(r) == 24 for r in pat["rows"])
    with pytest.raises(ValueError):
        W.knit_pattern(W.build_grid("ABCDEFG"), orientation="across")
    svg = W.card_laser_svg(W.knit_cards(pat["punch"]))
    assert 'stroke="#FF0000"' in svg and "<text" not in svg


def test_make_all_kinds():
    for k in W.KINDS:
        out = W.make(k, "שלום 1", {})
        assert out["preview"].lstrip().startswith(("<svg", "<?xml")) and out["files"]


# ---------- האתר ----------
@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def test_room_lists_four_tools(client):
    r = client.get("/room/words")
    assert r.status_code == 200
    for t in ("צבעים וצורות", "ASCII", "רקמת צלב", "כרטיס סריגה"):
        assert t in r.text
    assert "סכמות מילים" in client.get("/").text


@pytest.mark.parametrize("slug", ["words-colors", "words-ascii", "words-cross", "words-knit"])
def test_tool_page_preview_and_save(client, slug):
    assert client.get(f"/tool/{slug}").status_code == 200
    p = client.post(f"/tool/{slug}/preview", data={"text": "מאי"}).json()
    assert "<svg" in p["svg"] and not p.get("error")
    r = client.post(f"/tool/{slug}", data={"text": "מאי"})
    assert r.status_code == 200 and "הורדת" in r.text
    names = re.findall(r'/files/([^"?]+)\?download=1', r.text)
    assert names
    for n in names:
        assert client.get(f"/files/{n}?download=1").status_code == 200
    if slug == "words-cross":
        assert any(n.endswith(".pdf") for n in names)


def test_preview_needs_login(app):
    import web
    r = TestClient(web.api).post("/tool/words-ascii/preview", data={"text": "a"})
    assert r.status_code == 401


def test_empty_text_shows_error(client):
    r = client.post("/tool/words-colors", data={"text": "  "})
    assert "צריך להקליד" in r.text


# ---------- תמונה ----------
def _test_image():
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (400, 300), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((50, 30, 350, 270), fill=(176, 23, 58))
    d.rectangle((150, 100, 250, 200), fill=(50, 30, 42))
    return im


def test_image_grid_colours_from_picture_and_background_removed():
    g = W.build_image_grid(_test_image(), cols=40, colors=4)
    assert g.colors[0] == "#321E2A" and "#B0173A" in g.colors     # מהכהה לבהיר, בלי הלבן
    assert len(g.colors) == 2
    assert g.w <= 40 and not any(g.cells[0][:2])                   # הפינות (רקע) ריקות
    svg, info = W.colors_svg(g, palette="image")
    assert "#321E2A" in svg and info["colors"] == 2


def test_image_all_kinds_and_knit_two_colours():
    im = _test_image()
    for k in W.KINDS:
        out = W.make(k, "", {"palette": "image", "fill": "ramp"}, image=im)
        assert out["files"]
    out = W.make("knit", "", {}, image=im)
    assert "24 עיניים" in out["notes"][0]


def test_svg_upload_needs_renderer_and_bad_files_rejected():
    with pytest.raises(ValueError):
        W.open_upload(b"hello", "a.txt")
    with pytest.raises(ValueError):
        W.open_upload(b"not an image", "a.png")


def _png_bytes():
    import io
    buf = io.BytesIO()
    _test_image().save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("slug", ["words-colors", "words-ascii", "words-cross", "words-knit"])
def test_upload_image_preview_and_save(client, slug):
    files = {"image": ("pic.png", _png_bytes(), "image/png")}
    p = client.post(f"/tool/{slug}/preview", data={"source": "image", "remove_bg": "on", "img_cols": "30"}, files=files).json()
    assert "<svg" in p["svg"] and not p.get("error")
    r = client.post(f"/tool/{slug}", data={"source": "image", "remove_bg": "on", "img_cols": "30"}, files=files)
    assert r.status_code == 200 and "הורדת" in r.text


def test_upload_svg(client):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect x="10" y="10" width="80" height="30" fill="#B0173A"/></svg>'
    p = client.post("/tool/words-colors/preview", data={"source": "image"}, files={"image": ("a.svg", svg, "image/svg+xml")}).json()
    assert "<svg" in p["svg"] and not p.get("error")


def test_image_source_without_file_shows_error(client):
    p = client.post("/tool/words-colors/preview", data={"source": "image"}).json()
    assert "קובץ" in p["error"]
