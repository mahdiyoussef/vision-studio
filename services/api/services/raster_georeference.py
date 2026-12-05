"""Read local raster footprints and reproject labeled image pixels to a WGS84 base."""

from dataclasses import dataclass
from io import BytesIO
from math import hypot, isfinite, isclose
from pathlib import Path
import re
import warnings

import numpy as np
from PIL import Image


class RasterUnavailable(RuntimeError):
    pass


@dataclass
class GeoRaster:
    png: bytes
    bounds: dict
    metadata: dict
    width: int
    height: int


def _driver_for(path: Path) -> str:
    with path.open("rb") as file:
        header = file.read(8)
    if header[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return "GTiff"
    if header == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if header.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    raise ValueError("Use a GeoTIFF or a PNG or JPEG with a world file.")


def world_file_transform(text: bytes) -> tuple[float, ...]:
    try:
        a, d, b, e, c, f = map(float, text.decode("utf-8-sig").split())
    except (ValueError, UnicodeError):
        raise ValueError("Use a world file containing six numeric coefficients.") from None
    if not all(map(isfinite, (a, b, c, d, e, f))) or not isfinite(a * e - b * d) or a * e == b * d:
        raise ValueError("The world file must describe an invertible pixel transform.")
    return a, b, c - (a + b) / 2, d, e, f - (d + e) / 2


def _perimeter(width, height, affine):
    corners = [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]
    points = []
    for (x1, y1), (x2, y2) in zip(corners[:-1], corners[1:], strict=True):
        points.extend(affine @ (x1 + (x2 - x1) * i / 32, y1 + (y2 - y1) * i / 32) for i in range(32))
    points.append(affine @ (0, 0))
    return zip(*points, strict=True)


def _rgba(data, mask) -> bytes:
    valid = mask > 0
    if not valid.any():
        raise ValueError("The reprojected image contains only nodata pixels.")
    pixels = []
    for band in data:
        if band.dtype == np.uint8:
            pixels.append(band)
            continue
        usable = band[valid & np.isfinite(band)]
        if not usable.size or usable.min() == usable.max():
            pixels.append(np.zeros(band.shape, dtype=np.uint8))
            continue
        shifted = band.astype(np.float64) - float(usable.min())
        shifted[~np.isfinite(shifted)] = 0
        pixels.append((shifted * (255.0 / (float(usable.max()) - float(usable.min())))).clip(0, 255).astype(np.uint8))
    if len(pixels) == 1:
        pixels *= 3
    output = BytesIO()
    Image.fromarray(np.stack([*pixels, mask], axis=-1)).save(output, "PNG")
    return output.getvalue()


def prepare_raster(
    path: Path, world_file: bytes | None, epsg: str | None, max_edge: int, *,
    opener=None, clip: dict | None = None,
) -> GeoRaster:
    try:
        import rasterio
        from rasterio.crs import CRS
        from rasterio.enums import ColorInterp, Resampling
        from rasterio.errors import CRSError, NotGeoreferencedWarning, RasterioError
        from rasterio.transform import Affine
        from rasterio.vrt import WarpedVRT
        from rasterio.warp import transform
    except ImportError as error:
        raise RasterUnavailable("Install the Vision Studio Rasterio dependency to import georeferenced images.") from error

    if world_file is not None and not epsg:
        raise ValueError("Enter the EPSG CRS code associated with the world file.")
    if epsg and not re.fullmatch(r"EPSG:[0-9]{3,6}", epsg, re.IGNORECASE):
        raise ValueError("Enter the source CRS as an EPSG code, such as EPSG:32629.")

    try:
        source_crs = CRS.from_string(epsg) if epsg else None
        coefficients = world_file_transform(world_file) if world_file is not None else None
        # Disable auxiliary file lookup and PROJ downloads for a local import.
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", PROJ_NETWORK="OFF", GDAL_CACHEMAX=32 * 1024**2):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", NotGeoreferencedWarning)
                source = rasterio.open(path, driver="GTiff" if opener else _driver_for(path), opener=opener)
            with source:
                affine = Affine(*coefficients) if coefficients else source.transform
                crs = source_crs or source.crs
                if crs is None or (coefficients is None and (affine.is_identity or source.gcps[0] or source.rpcs)):
                    raise ValueError("This image needs a usable affine transform and CRS. Provide a world file and its EPSG code.")
                if not all(map(isfinite, affine[:6])) or affine.determinant == 0:
                    raise ValueError("The raster transform must be finite and invertible.")
                if source.count < 1 or source.width * source.height > 268_435_456 or source.count > 32:
                    raise ValueError("Use a raster with up to 268 million pixels and 32 bands.")
                if source.colorinterp[0] == ColorInterp.palette:
                    raise ValueError("Export the paletted raster as an RGB GeoTIFF before importing.")
                xs, ys = _perimeter(source.width, source.height, affine)
                lons, lats = transform(crs, CRS.from_epsg(4326), xs, ys)
                west, south, east, north = min(lons), min(lats), max(lons), max(lats)
                if not all(map(isfinite, (*lons, *lats))) or not (
                    -180 <= west < east <= 180 and -90 <= south < north <= 90
                ) or any(abs(a - b) > 180 for a, b in zip(lons[:-1], lons[1:], strict=True)):
                    raise ValueError("Use a raster with a valid WGS84 extent within the antimeridian.")
                target_width, target_height = source.width, source.height
                if clip is not None:
                    bounds_width, bounds_height = east - west, north - south
                    west, south = max(west, clip["west"]), max(south, clip["south"])
                    east, north = min(east, clip["east"]), min(north, clip["north"])
                    if east <= west or north <= south:
                        raise ValueError("The selected window does not overlap this raster.")
                    target_width = source.width * (east - west) / bounds_width
                    target_height = source.height * (north - south) / bounds_height
                scale = min(1, max_edge / max(target_width, target_height))
                width, height = max(1, round(target_width * scale)), max(1, round(target_height * scale))
                target = Affine((east - west) / width, 0, west, 0, (south - north) / height, north)
                alpha_indexes = [i for i, tag in enumerate(source.colorinterp, 1) if tag == ColorInterp.alpha]
                indexes = [i for i in range(1, source.count + 1) if i not in alpha_indexes]
                if not indexes:
                    raise ValueError("The raster does not contain an imagery band.")
                indexes = indexes[:3] if len(indexes) >= 3 else indexes[:1]
                with WarpedVRT(
                    source, src_crs=crs, src_transform=affine, crs="EPSG:4326", transform=target,
                    width=width, height=height, add_alpha=not alpha_indexes, resampling=Resampling.nearest,
                    warp_mem_limit=32,
                ) as warped:
                    values = warped.read(indexes)
                    mask = warped.dataset_mask()
                    png = _rgba(values, mask)
                nodata = source.nodatavals
                metadata = {
                    "format": source.driver, "crs": crs.to_string(), "affine": list(affine[:6]),
                    "pixel_size": [hypot(affine.a, affine.d), hypot(affine.b, affine.e)],
                    "rotated": not isclose(affine.b, 0.0, abs_tol=1e-12) or not isclose(affine.d, 0.0, abs_tol=1e-12),
                    "nodata": [None if item is None else item if isfinite(item) else str(item) for item in nodata],
                    "original_dimensions": [source.width, source.height],
                    "display_dimensions": [width, height], "display_crs": "EPSG:4326", "display_affine": list(target[:6]),
                    "georeference": "world_file" if coefficients else "embedded",
                }
        return GeoRaster(png, dict(west=west, south=south, east=east, north=north), metadata, width, height)
    except CRSError:
        raise ValueError("The source CRS could not be resolved. Check the EPSG code.") from None
    except RasterioError as error:
        raise ValueError("Could not decode or reproject this raster. Use a GeoTIFF or a PNG or JPEG with a world file.") from error
