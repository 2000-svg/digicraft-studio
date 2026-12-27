"""קריאת SVG כמו ש-Inkscape, Illustrator, Figma ו-Canva באמת שומרים."""
import math
import threading
import time

import pytest

import embroidery
import print3d_prep
import svg_read

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100"'
BOX = '<path d="M10 10h30v20h-30z"/>'


def _bounds(body, ns=NS):
    shapes, _ = print3d_prep.read_shapes(f"<svg {ns}>{body}</svg>")
    assert len(shapes) == 1
    return [round(v, 2) for v in shapes[0].bounds]


@pytest.mark.parametrize("body,want", [
    (BOX, [10, 10, 40, 30]),
    (BOX.replace('"/>', '" transform="translate(5 6)"/>'), [15, 16, 45, 36]),
    (f'<g transform="translate(5,6)"><g transform="scale(2)">{BOX}</g></g>', [25, 26, 85, 66]),
    (f'<g transform="rotate(90 10 10)">{BOX}</g>', [-10, 10, 10, 40]),
    (f'<g transform="matrix(1 0 0 -1 0 100)">{BOX}</g>', [10, 70, 40, 90]),
    (f'<defs><g id="a">{BOX}</g></defs><use xlink:href="#a" x="3" y="4"/>', [13, 14, 43, 34]),
    (BOX.replace('"', "'"), [10, 10, 40, 30]),
])
def test_shapes_land_in_the_right_place(body, want):
    assert _bounds(body) == want


def test_stroke_and_colour_are_inherited_from_group():
    colors = []
    svg = f'<svg {NS}><g fill="none" stroke="#ff0000" stroke-width="2" transform="scale(2)"><path d="M0 0H10"/></g></svg>'
    shapes, _ = print3d_prep.read_shapes(svg, None, colors)
    assert colors == ["#ff0000"] and round(shapes[0].bounds[3] - shapes[0].bounds[1], 2) == 4
    items, _ = embroidery.read_svg(svg)
    assert [(i["kind"], i["width"], round(i["geom"].length)) for i in items] == [("line", 4, 20)]


@pytest.mark.parametrize("d", ["M10 50A40 40 0 1 1 90 50A40 40 0 1 1 10 50Z", "M10 50a40 40 0 1180 0a40 40 0 11-80 0z"])
def test_arcs_become_a_circle(d):
    shapes, skipped = print3d_prep.read_shapes(f'<svg {NS}><path d="{d}"/></svg>')
    assert skipped == 0 and shapes[0].area == pytest.approx(math.pi * 1600, rel=0.01)


@pytest.mark.parametrize("data", [
    f"<svg {NS}>{BOX}</svg>".encode("utf-16"),
    '<?xml version="1.0" encoding="windows-1255"?>'.encode() + f'<svg {NS}><g id="שכבה">{BOX}</g></svg>'.encode("cp1255"),
    f"<svg {NS} inkscape:version='1'>{BOX}</svg>".encode(),            # קידומת לא מוגדרת: לא XML תקין
])
def test_encodings_and_broken_xml(data):
    assert len(print3d_prep.read_shapes(svg_read.decode(data))[0]) == 1


def test_hidden_and_nested_use_are_safe():
    svg = f'<svg {NS}><g display="none">{BOX}</g><g id="a"><use href="#a"/></g></svg>'
    assert print3d_prep.read_shapes(svg)[0] == []


@pytest.mark.parametrize("body,word", [('<image xlink:href="data:image/png;base64,AA"/>', "תמונה"), ("<text>hi</text>", "טקסט")])
def test_file_without_shapes_explains_why(body, word):
    for bg in ("", '<rect width="100" height="100"/>'):
        svg = f"<svg {NS}>{bg}{body}</svg>"
        with pytest.raises(ValueError):
            print3d_prep.prepare(svg)
        assert word in svg_read.why_empty(svg)


def test_site_answers_while_a_tool_is_working(app, test_image, monkeypatch):
    import web
    from fastapi.testclient import TestClient
    started, finish = threading.Event(), threading.Event()

    def slow(*_args):
        started.set()
        finish.wait(20)
        return []

    monkeypatch.setattr(web.engines, "generate_contours", slow)
    with TestClient(web.api) as c:
        c.post("/login", data={"username": "mai", "password": "TestPass12345"})

        def run():
            with open(test_image, "rb") as fh:
                c.post("/tool/contours", files={"image": ("a.png", fh, "image/png")})

        t = threading.Thread(target=run)
        t.start()
        try:
            assert started.wait(10)
            t0 = time.time()
            assert c.get("/healthz").status_code == 200 and time.time() - t0 < 5
        finally:
            finish.set()
            t.join()
