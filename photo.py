"""
פתיחת תמונות שהועלו בלי לחרוג מהזיכרון של השרת (512MB ב-Render).

תמונה תופסת בזיכרון 3 עד 4 בתים לכל פיקסל, בלי קשר לגודל הקובץ: צילום טלפון של 4MB יכול לתפוס 150MB,
וכל עותק או חישוב מכפיל את זה. אף כלי לא צריך יותר מ-MAX_SIDE פיקסלים, אז מקטינים כבר בפתיחה.
"""
import ctypes

from PIL import Image, ImageOps

MAX_SIDE = 2000
MAX_PIXELS = 50_000_000            # נפתחת כולה לפני ההקטנה
MAX_PIXELS_JPEG = 120_000_000      # JPEG רגיל נפתח ישר בגודל מוקטן, אז אפשר יותר
TOO_BIG = "התמונה גדולה מדי (יותר מדי פיקסלים). הקטיני אותה ונסי שוב."


def _check(img):
    direct = img.format == "JPEG" and not img.info.get("progressive")
    if img.width * img.height > (MAX_PIXELS_JPEG if direct else MAX_PIXELS):
        raise ValueError(TOO_BIG)


def too_big(path):
    """בודק לפי כותרת הקובץ בלבד, בלי לפתוח את התמונה."""
    try:
        with Image.open(path) as img:
            _check(img)
    except ValueError:
        return True
    except Image.DecompressionBombError:
        return True
    except Exception:
        return False        # לא תמונה (למשל SVG): הכלי עצמו יחזיר הודעה מתאימה
    return False


def size(path):
    with Image.open(path) as img:
        return img.size


def _reduce(img, factor):
    """הקטנה פי מספר שלם, ברצועות: בלי עותק נוסף של כל התמונה."""
    w, h = img.size
    out = Image.new(img.mode, (-(-w // factor), -(-h // factor)))
    rows = 64 * factor
    for y in range(0, h, rows):
        out.paste(img.crop((0, y, w, min(h, y + rows))).reduce(factor), (0, y // factor))
    return out


def open_photo(src, max_side=MAX_SIDE, transpose=False):
    """נתיב או קובץ פתוח -> תמונה בזיכרון שהצד הארוך שלה לכל היותר max_side. תמונה קטנה חוזרת כמו שהיא.
    transpose: לסובב לפי ה-EXIF של הצילום."""
    img = Image.open(src)
    _check(img)
    exif = img.getexif() if transpose else None
    if max(img.size) > max_side:
        img.draft(None, (max_side, max_side))       # רק JPEG: פתיחה ישר בגודל מוקטן
        img.load()
        if img.mode not in ("RGB", "RGBA", "L", "LA"):
            transparent = "transparency" in img.info or img.mode == "PA"
            img = img.convert("RGBA" if transparent else "RGB")
        factor = max(img.size) // max_side
        if factor > 1:
            img = _reduce(img, factor)
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    else:
        img.load()
    if exif:
        img.getexif().update(exif)
        img = ImageOps.exif_transpose(img)
    return img


try:
    # כל תהליכון (thread) מקבל אזור זיכרון משלו שלא חוזר למערכת, והשרת תופח מעבודה לעבודה. שניים מספיקים.
    ctypes.CDLL(None).mallopt(-8, 2)              # M_ARENA_MAX
    _malloc_trim = ctypes.CDLL(None).malloc_trim
except (AttributeError, OSError, TypeError):      # לא לינוקס
    _malloc_trim = None


def release_memory():
    """מחזיר למערכת זיכרון שהתפנה אחרי עבודה. בלי זה הוא נשאר רשום על השרת, והעבודה הבאה מתחילה גבוה יותר."""
    if _malloc_trim is not None:
        _malloc_trim(0)
