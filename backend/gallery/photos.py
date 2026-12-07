"""Uploaded photos, made ready to show on the website: turned upright, shrunk to a sensible size, saved as JPEG (or
PNG when they have see-through parts), and with their metadata removed, including where they were taken. Only the
result is kept. GIFs are kept as they are, so animations still play."""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

# Lets Pillow open iPhone photos (HEIC). AVIF it opens on its own.
register_heif_opener()

# The longest side of a saved photo, in pixels. Plenty for a web page, and a fraction of a phone photo's size.
MAX_SIDE = 2048
# Photos bigger than this are refused instead of opened, so one can't use up the server's memory. Phone cameras
# are at most about 50 megapixels.
MAX_PIXELS = 60_000_000
JPEG_QUALITY = 85


def prepare_photo(file):
    """(bytes, content type, file extension) for an uploaded photo. Raises ValueError if it can't be read."""
    try:
        image = Image.open(file)
        if image.width * image.height > MAX_PIXELS:
            raise ValueError('That photo is too big to use. Try a smaller copy of it.')
        if image.format == 'GIF':
            file.seek(0)
            return file.read(), 'image/gif', 'gif'
        source_format = image.format
        # Only loads what's needed for the smaller size, for JPEGs. Other kinds ignore it.
        image.draft('RGB', (MAX_SIDE, MAX_SIDE))
        icc_profile = image.info.get('icc_profile')
        image = ImageOps.exif_transpose(image)
        image.thumbnail((MAX_SIDE, MAX_SIDE))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("That photo couldn't be read. Try saving it as a JPEG first.") from e

    out = BytesIO()
    # The color profile is kept so colors look right; nothing else from the original is written.
    see_through = image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info
    if source_format == 'PNG' or see_through:
        image.save(out, 'PNG', optimize=True, icc_profile=icc_profile)
        return out.getvalue(), 'image/png', 'png'
    image.convert('RGB').save(out, 'JPEG', quality=JPEG_QUALITY, optimize=True, icc_profile=icc_profile)
    return out.getvalue(), 'image/jpeg', 'jpg'
