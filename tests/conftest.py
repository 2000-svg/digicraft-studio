import importlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    """טוען את app.py בתיקייה זמנית, כך שהבדיקות לא נוגעות בנתונים אמיתיים."""
    work = tmp_path_factory.mktemp("studio")
    os.chdir(work)
    os.environ["ADMIN_PASSWORD"] = "TestPass12345"
    sys.path.insert(0, ROOT)
    return importlib.import_module("app")


@pytest.fixture(scope="session")
def test_image(tmp_path_factory):
    from PIL import Image, ImageDraw
    path = tmp_path_factory.mktemp("img") / "test.png"
    img = Image.new("RGB", (300, 300), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((40, 40, 260, 260), fill=(200, 60, 90))
    d.rectangle((110, 110, 190, 190), fill=(40, 90, 200))
    img.save(path)
    return str(path)
