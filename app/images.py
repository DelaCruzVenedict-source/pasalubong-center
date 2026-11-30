"""Image upload validation/processing and placeholder generation."""
import os
import uuid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_DIMENSION = 1600
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bomb" images


class UploadError(ValueError):
    """Raised with a message that is safe to show to the admin."""


def save_upload(file_storage, subdir, upload_dir, max_mb):
    """Validate, resize and store an uploaded image. Returns the public path, e.g. /uploads/products/ab12.webp"""
    if file_storage is None or not file_storage.filename:
        raise UploadError("Please choose an image file.")
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in ALLOWED_EXT:
        raise UploadError("Only JPG, PNG or WEBP images are allowed.")

    limit = max_mb * 1024 * 1024
    data = file_storage.stream.read(limit + 1)
    if len(data) > limit:
        raise UploadError(f"The image is too large (maximum {max_mb} MB).")
    if not data:
        raise UploadError("The uploaded file is empty.")

    import io
    try:
        probe = Image.open(io.BytesIO(data))
        if probe.format not in ALLOWED_FORMATS:
            raise UploadError("Only JPG, PNG or WEBP images are allowed.")
        probe.verify()  # checks the file is a real, intact image
        img = Image.open(io.BytesIO(data))
        img.load()
    except UploadError:
        raise
    except Exception:
        raise UploadError("That file is not a valid image.")

    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "transparency" in img.info or img.mode in ("LA", "P") else "RGB")
    img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))

    name = f"{uuid.uuid4().hex}.webp"
    folder = Path(upload_dir) / subdir
    folder.mkdir(parents=True, exist_ok=True)
    img.save(folder / name, "WEBP", quality=82, method=4)
    return f"/uploads/{subdir}/{name}"


def resolve_upload(upload_dir, public_path):
    """Map a /uploads/... path to a real file path inside upload_dir, or None if it escapes the folder."""
    if not public_path or not public_path.startswith("/uploads/"):
        return None
    base = Path(upload_dir).resolve()
    target = (base / public_path[len("/uploads/"):]).resolve()
    if base != target and base not in target.parents:
        return None
    return target


def delete_image(upload_dir, public_path):
    target = resolve_upload(upload_dir, public_path)
    if target and target.is_file():
        try:
            target.unlink()
        except OSError:
            pass


def make_placeholder(upload_dir, subdir, filename, label, bg, size=(800, 800), fg=(255, 255, 255)):
    """Create a simple coloured placeholder image (used for seed data). Returns the public path."""
    folder = Path(upload_dir) / subdir
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    if not target.exists():
        img = Image.new("RGB", size, bg)
        draw = ImageDraw.Draw(img)
        # soft diagonal band so it does not look flat
        band = tuple(min(255, c + 22) for c in bg)
        draw.polygon([(0, size[1] * 0.62), (size[0], size[1] * 0.35), (size[0], size[1]), (0, size[1])], fill=band)
        try:
            font = ImageFont.load_default(size=max(28, size[0] // 14))
        except TypeError:  # very old Pillow
            font = ImageFont.load_default()
        text = label
        box = draw.multiline_textbbox((0, 0), text, font=font, align="center")
        tw, th = box[2] - box[0], box[3] - box[1]
        draw.multiline_text(((size[0] - tw) / 2, (size[1] - th) / 2), text, font=font, fill=fg, align="center")
        img.save(target, "WEBP", quality=80)
    return f"/uploads/{subdir}/{filename}"


def make_logo(upload_dir, filename="logo.webp"):
    folder = Path(upload_dir) / "site"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    if not target.exists():
        size = 240
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((4, 4, size - 4, size - 4), fill=(237, 240, 217, 255), outline=(199, 206, 162, 255), width=10)
        d.ellipse((50, 50, size - 50, size - 50), fill=(17, 136, 117, 255))
        try:
            font = ImageFont.load_default(size=40)
        except TypeError:
            font = ImageFont.load_default()
        box = d.textbbox((0, 0), "LOGO", font=font)
        d.text(((size - (box[2] - box[0])) / 2, (size - (box[3] - box[1])) / 2 - 4), "LOGO", font=font, fill=(255, 255, 255, 255))
        img.save(target, "WEBP", quality=90)
    return f"/uploads/site/{filename}"
