"""Reading pictures with Pillow, for the systems that have no program of their own for it."""
import io
from importlib.util import find_spec

FORMATS = ("PNG", "JPEG")
MOST = 50_000_000


def available() -> bool:
    return bool(find_spec("PIL"))


def square(data: bytes, side: int) -> bytes:
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            if image.width * image.height > MOST:
                raise ValueError("The picture is too large")
            small = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGBA"), (side, side))
    except (SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("The picture is damaged") from error
    whole = Image.new("RGBA", small.size, "white")
    whole.alpha_composite(small)
    out = io.BytesIO()
    whole.convert("RGB").save(out, "BMP")
    return out.getvalue()
