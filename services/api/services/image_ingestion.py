"""Validate staged images and give their displayed pixels a consistent orientation."""

import hashlib
import os
import shutil
from pathlib import Path, PurePosixPath
from stat import S_ISLNK
from uuid import NAMESPACE_URL, uuid5
from zipfile import BadZipFile, ZipFile

from PIL import Image, ImageOps

IMAGE_FORMATS = {"JPEG": (".jpg", "image/jpeg"), "PNG": (".png", "image/png"),
                 "WEBP": (".webp", "image/webp"), "BMP": (".bmp", "image/bmp")}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_FILES = 1000
MAX_IMAGE_BYTES = 64 * 1024 * 1024
MAX_BATCH_BYTES = 1024 * 1024 * 1024
BLOCK = 1024 * 1024


class UploadTooLarge(ValueError):
    pass


def copy_upload(source, path: Path, limit: int) -> int:
    size = 0
    with path.open("xb") as output:
        while chunk := source.read(BLOCK):
            size += len(chunk)
            if size > limit:
                raise UploadTooLarge("The file exceeds the upload size limit.")
            output.write(chunk)
    if size == 0:
        raise ValueError("The uploaded file is empty.")
    return size


def normalize_image(path: Path) -> tuple[int, int, str, str, int]:
    with Image.open(path) as image:
        image_format = image.format
        if image_format not in IMAGE_FORMATS or getattr(image, "n_frames", 1) != 1:
            raise ValueError("Unsupported image format.")
        if Image.MAX_IMAGE_PIXELS is not None and image.width * image.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError("The image dimensions are too large.")
        image.load()
        orientation = int(image.getexif().get(274, 1))
        normalized = ImageOps.exif_transpose(image) if orientation in range(2, 9) else image
        width, height = normalized.size
        if normalized is not image:
            temporary = path.with_suffix(".oriented")
            try:
                normalized.save(temporary, format=image_format)
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
    suffix, mime = IMAGE_FORMATS[image_format]
    return width, height, suffix, mime, orientation


def _stage_file(source, path: Path, remaining: int) -> tuple[str, int]:
    checksum = hashlib.sha256()
    size = 0
    with path.open("wb") as output:
        while chunk := source.read(BLOCK):
            size += len(chunk)
            if size > min(MAX_IMAGE_BYTES, remaining):
                raise ValueError("Image exceeds the import size limit.")
            checksum.update(chunk)
            output.write(chunk)
    return checksum.hexdigest(), size


def _relative_name(raw: str) -> PurePosixPath | None:
    path = PurePosixPath(raw.replace("\\", "/"))
    if path.is_absolute() or any(part in ("..", "") or ":" in part or "\x00" in part for part in path.parts):
        return None
    return path


def manifest_path(raw: str) -> str:
    path = _relative_name(raw)
    if path is None or not path.name or any(ord(char) < 32 for char in raw):
        raise ValueError("Use relative image paths in the manifest.")
    return path.as_posix()


def file_checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def staged_preview(files: list[tuple[str, object, int | None]], directory: Path, project_id: str):
    entries = []
    consumed = 0
    seen = {}
    directory.mkdir(parents=True, exist_ok=False)

    def reserve(name: str, stream, size: int | None = None, unsafe=False):
        nonlocal consumed
        if len(entries) >= MAX_FILES:
            raise ValueError("Import up to 1,000 files at a time.")
        relative = _relative_name(name)
        row = {"name": name, "status": "skipped"}
        if size is not None:
            row["byte_size"] = size
        entries.append(row)
        if unsafe or relative is None:
            row["reason"] = "Unsafe archive entry."
            return
        if relative.suffix.lower() not in IMAGE_SUFFIXES:
            row["reason"] = "Unsupported file type."
            return
        if size and (size > MAX_IMAGE_BYTES or size > MAX_BATCH_BYTES - consumed):
            row["reason"] = "Image exceeds the import size limit."
            return

        path = directory / str(len(entries))
        try:
            sha256, size = _stage_file(stream, path, MAX_BATCH_BYTES - consumed)
            consumed += size
            row.update(sha256=sha256, byte_size=size)
            if sha256 in seen:
                row.update(status="duplicate", reason="Identical image in this import.", media_id=seen[sha256])
                return
            width, height, suffix, mime, orientation = normalize_image(path)
            media_id = str(uuid5(NAMESPACE_URL, f"visionstudio/import/{project_id}/{sha256}"))
            seen[sha256] = media_id
            row.update(status="ready", media_id=media_id, stored_sha256=file_checksum(path) if orientation in range(2, 9) else sha256,
                       width=width, height=height,
                       filename=relative.name, orientation=orientation, mime_type=mime,
                       suffix=suffix, staged_name=path.name)
        except (OSError, ValueError, OverflowError, BadZipFile, Image.DecompressionBombError) as error:
            row["reason"] = str(error) if isinstance(error, ValueError) else "Could not decode image."
        finally:
            if row["status"] != "ready":
                path.unlink(missing_ok=True)

    try:
        for filename, stream, size in files:
            if filename.lower().endswith(".zip"):
                with ZipFile(stream) as archive:
                    for item in archive.infolist():
                        if item.is_dir():
                            continue
                        if S_ISLNK(item.external_attr >> 16) or _relative_name(item.filename) is None:
                            reserve(item.filename, None, item.file_size, unsafe=True)
                        elif item.flag_bits & 1:
                            if len(entries) >= MAX_FILES:
                                raise ValueError("Import up to 1,000 files at a time.")
                            entries.append({"name": item.filename, "status": "skipped", "reason": "Encrypted archive entry.", "byte_size": item.file_size})
                        else:
                            try:
                                with archive.open(item) as entry:
                                    reserve(item.filename, entry, item.file_size)
                            except BadZipFile:
                                if len(entries) < MAX_FILES:
                                    entries.append({"name": item.filename, "status": "skipped", "reason": "Corrupt archive entry.", "byte_size": item.file_size})
            else:
                reserve(filename, stream, size)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return entries
