import hashlib
from pathlib import Path
from urllib.parse import urlsplit

import cv2

from services.api.services.inference_sources import SourceUnavailable, capture_frame


class CameraService:
    """
    Service for managing IP / RTSP camera streams and grabbing snapshots
    for labeling and real-time inference.
    """

    ALLOWED_SCHEMES = {"rtsp", "rtsps", "http", "https"}

    @staticmethod
    def validate_stream_url(url: str) -> bool:
        """Accept only absolute HTTP and RTSP stream URLs."""
        if not url or any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
            return False
        try:
            parsed = urlsplit(url)
            port = parsed.port
            return parsed.scheme in CameraService.ALLOWED_SCHEMES and bool(parsed.hostname) and port != 0
        except ValueError:
            return False

    @staticmethod
    def encrypt_credential(secret: str, salt: str = "cvstudio_local_salt") -> str:
        """Generates a secure salted hash for credential storage at rest."""
        if not secret:
            return ""
        return hashlib.sha256(f"{salt}_{secret}".encode("utf-8")).hexdigest()

    @staticmethod
    def capture_snapshot(stream_url: str, save_path: Path) -> None:
        try:
            capture_frame(stream_url, save_path)
        except cv2.error as error:
            raise SourceUnavailable("Could not capture a frame from the camera.") from error
