"""בדיקות לפלטת הצבעים ולמכחול התבליט."""
import io
import json
import struct
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image


@pytest.fixture(scope="module")
def client(app):
    import web
    c = TestClient(web.api)
    r = c.post("/login", data={"username": "mai", "password": "TestPass12345", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


# ---------------- פלטה ----------------

def test_parse_codes(app):
    import palette
    got = palette.parse_codes("https://coolors.co/264653-2a9d8f-e9c46a  #B0173A, a1716e #fff bad add")
    assert got == ["#264653", "#2A9D8F", "#E9C46A", "#B0173A", "#A1716E", "#FFFFFF"]


def test_from_image_merges_near_duplicates(app, tmp_path):
    import palette
    img = Image.new("RGB", (100, 100), (20, 20, 20))
    img.paste((22, 21, 20), (0, 0, 50, 100))        # כמעט אותו שחור
    img.paste((176, 23, 58), (60, 60, 100, 100))
    p = tmp_path / "a.png"
    img.save(p)
    cols = palette.from_image(str(p), 6)
    assert len(cols) == 2
    assert cols[0][1] > cols[1][1]
    assert sum(c[1] for c in cols) == pytest.approx(100, abs=0.2)


def test_match_finds_exact_dmc_and_bambu(app):
    import palette
    dmc_black = next(c for c in palette.DMC if c[0] == "310")
    rows = palette.match([(dmc_black[2], None)], "PLA Basic")
    assert rows[0]["dmc"]["code"] == "310" and rows[0]["dmc"]["de"] == 0
    assert rows[0]["bambu"]["type"] == "PLA Basic"
    anyfil = palette.BAMBU[5]
    rows = palette.match([(anyfil[2], None)], "all")
    assert rows[0]["bambu"]["de"] == 0


def test_ase_and_procreate_files(app):
    import palette
    rows = palette.match([("#B0173A", None), ("#321E2A", None)])
    ase = palette.to_ase(rows)
    assert ase[:4] == b"ASEF" and struct.unpack(">I", ase[8:12])[0] == 4   # קבוצה, 2 צבעים, סוף קבוצה
    assert b"RGB " in ase
    z = zipfile.ZipFile(io.BytesIO(palette.to_procreate(rows)))
    sw = json.loads(z.read("Swatches.json"))
    assert len(sw[0]["swatches"]) == 2
    gpl = palette.to_gpl(rows)
    assert gpl.startswith("GIMP Palette") and "176  23  58" in gpl


def test_palette_tool_from_codes(client):
    r = client.post("/tool/palette", data={"codes": "#B0173A #A1716E", "n_colors": "6", "filament": "PLA Matte"})
    assert r.status_code == 200
    assert "חוט DMC" in r.text and "PLA Matte" in r.text
    for ext in (".ase", ".gpl", ".swatches", ".json", ".png"):
        assert ext + "?download=1" in r.text


def test_palette_tool_from_image(client, test_image):
    with open(test_image, "rb") as fh:
        r = client.post("/tool/palette", data={"n_colors": "3", "filament": "PLA Basic"},
                        files={"image": ("t.png", fh, "image/png")})
    assert r.status_code == 200 and "% מהתמונה" in r.text


def test_palette_tool_needs_input(client):
    r = client.post("/tool/palette", data={"codes": "", "n_colors": "6"})
    assert "צריך להעלות תמונה" in r.text


# ---------------- מכחול תבליט ----------------

def _dome(w=300, h=200):
    yy, xx = np.mgrid[:h, :w]
    d = np.hypot(xx - 120, yy - 100)
    a = np.clip(1 - (d / 60) ** 2, 0, None) ** 0.5
    a[150:160, 200:280] = 0.4
    return a


def test_mesh_is_watertight(app):
    import trimesh
    import relief_brush
    for shape in (True, False):
        tris, st = relief_brush.build_mesh(_dome(), width_mm=80, relief_mm=4, base_mm=1.2, shape_only=shape)
        m = trimesh.load(io.BytesIO(relief_brush.to_stl(tris)), file_type="stl")
        assert m.is_watertight and m.is_winding_consistent and m.volume > 0
        assert st["top"] == pytest.approx(5.2, abs=0.15)
        assert m.bounds[1][0] - m.bounds[0][0] == pytest.approx(80, abs=1)


def test_relief_page_and_export(client):
    r = client.get("/tool/relief-brush")
    assert r.status_code == 200 and "relief_brush.js" in r.text
    a = _dome()
    buf = io.BytesIO()
    Image.new("RGBA", (300, 200)).save(buf, "PNG")
    r = client.post("/tool/relief-brush/export",
                    data={"w": "300", "h": "200", "width_mm": "60", "relief_mm": "3", "base_mm": "1",
                          "body": "shape", "detail": "normal"},
                    files={"heights": ("h.bin", (a * 65535).astype("<u2").tobytes()),
                           "png": ("p.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["stl"].endswith(".stl")
    assert client.get(f"/files/{j['stl']}").content[80:84] != b"\0\0\0\0"


def test_relief_export_rejects_empty_and_bad_size(client):
    buf = io.BytesIO()
    Image.new("RGBA", (10, 10)).save(buf, "PNG")
    png = ("p.png", buf.getvalue(), "image/png")
    r = client.post("/tool/relief-brush/export", data={"w": "20", "h": "20"},
                    files={"heights": ("h.bin", bytes(20 * 20 * 2)), "png": png})
    assert r.status_code == 400
    r = client.post("/tool/relief-brush/export", data={"w": "20", "h": "20"},
                    files={"heights": ("h.bin", bytes(10)), "png": png})
    assert r.status_code == 400


def test_relief_export_needs_login(app):
    import web
    c = TestClient(web.api)
    r = c.post("/tool/relief-brush/export", files={"heights": ("h", b""), "png": ("p", b"")})
    assert r.status_code == 401
