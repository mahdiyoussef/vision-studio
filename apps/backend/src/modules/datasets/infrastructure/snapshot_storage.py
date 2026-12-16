"""Copy and publish immutable dataset image blobs."""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

BLOCK_SIZE = 1024 * 1024


def copy_hash(source, target) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(BLOCK_SIZE):
        digest.update(chunk)
        target.write(chunk)
    return digest.hexdigest()


def preserve_image(source: Path, blobs: Path) -> str:
    temporary = None
    try:
        with source.open("rb") as image, NamedTemporaryFile(dir=blobs, prefix=".capture-", delete=False) as staging:
            temporary = Path(staging.name)
            checksum = copy_hash(image, staging)
            if not staging.tell():
                raise ValueError(f"{source.name} is empty.")
            staging.flush()
            os.fsync(staging.fileno())
        os.replace(temporary, blobs / checksum)
        return checksum
    except OSError as error:
        raise ValueError(f"Could not preserve {source.name} for the dataset snapshot.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
