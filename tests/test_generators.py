"""מריץ כל אחד מ-15 הכלים עם ערכי ברירת המחדל של הממשק ובודק שנוצרו קבצים תקינים."""
import os
import re

import pytest
from PIL import Image

SRC = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py"), encoding="utf-8").read()
HANDLERS = re.findall(r"\.click\(\s*fn=(generate_\w+),\s*inputs=\[([^\]]*)\]", SRC)


def _args(app, names, image):
    args = []
    for n in [x.strip() for x in names.split(",")]:
        if n == "current_user_state":
            args.append("guest")
            continue
        comp = app.__dict__[n]
        v = comp.value
        if type(comp).__name__ in ("Image", "File") or (isinstance(v, dict) and "path" in v):
            v = image
        args.append(v)
    return args


def test_all_fifteen_tools_are_wired():
    assert len(HANDLERS) == 15


@pytest.mark.parametrize("fn,names", HANDLERS, ids=[h[0] for h in HANDLERS])
def test_generator_produces_files(app, test_image, fn, names):
    out = getattr(app, fn)(*_args(app, names, test_image))
    outs = out if isinstance(out, (list, tuple)) else [out]
    files = [o for o in outs if isinstance(o, str) and os.path.exists(o)]
    assert any(f.endswith((".svg", ".stl")) for f in files), f"{fn}: no SVG/STL"
    pngs = [f for f in files if f.endswith(".png")]
    assert pngs, f"{fn}: no PNG"
    for f in files:
        assert os.path.getsize(f) > 0
    # PNG must not be a single flat colour (the old renderer left text-only designs blank)
    colours = Image.open(pngs[0]).convert("RGB").getcolors(maxcolors=1_000_000)
    assert colours is None or len(colours) > 2, f"{fn}: PNG is blank"


def test_png_renders_text(app, tmp_path):
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 80"><text x="10" y="50" font-family="Heebo" font-size="40" fill="#ffffff">שלום</text></svg>'
    out = app.render_svg_to_png(svg, str(tmp_path / "t.png"), target_max_dim=200)
    colours = Image.open(out).convert("RGB").getcolors(maxcolors=1_000_000)
    assert colours is None or len(colours) > 2, "text was not drawn"


def test_png_renders_embedded_image(app, tmp_path):
    import base64, io
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), (255, 0, 0)).save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><image x="0" y="0" width="100" height="100" href="data:image/png;base64,{b64}"/></svg>'
    out = app.render_svg_to_png(svg, str(tmp_path / "i.png"), target_max_dim=100)
    assert Image.open(out).convert("RGB").getpixel((50, 50)) == (255, 0, 0)
