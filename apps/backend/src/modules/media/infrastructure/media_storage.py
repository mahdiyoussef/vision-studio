import os

from PIL import Image

STORAGE_DIR = os.path.abspath("./storage")
THUMBNAIL_DIR = os.path.join(STORAGE_DIR, "thumbnails")
os.makedirs(STORAGE_DIR, exist_ok=True)
os.makedirs(THUMBNAIL_DIR, exist_ok=True)


def generate_thumbnail(img_path: str, thumb_path: str, max_size=(200, 200)):
    with Image.open(img_path) as img:
        img.thumbnail(max_size)
        img.convert("RGBA").save(thumb_path)
