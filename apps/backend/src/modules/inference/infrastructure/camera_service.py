import hashlib
from pathlib import Path
from urllib.parse import urlsplit

import cv2

from apps.backend.src.modules.inference.application.inference_sources import SourceUnavailable, capture_frame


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
    def mask_stream_url(url: str) -> str:
        """Strip embedded userinfo credentials from a stream URL before logging or diagnostics."""
        if not url:
            return ""
        try:
            parsed = urlsplit(url)
            if not parsed.hostname:
                return url
            host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
            netloc = f"{host}:{parsed.port}" if parsed.port else host
            return parsed._replace(netloc=netloc).geturl()
        except ValueError:
            return "<invalid-url>"

    @staticmethod
    def diagnose_camera(camera_id: str, name: str, stream_url: str, last_snapshot_at=None) -> dict:
        """Return a credential-safe connectivity and readiness diagnostic for a camera."""
        from datetime import datetime, timezone

        valid_url = CameraService.validate_stream_url(stream_url)
        masked_url = CameraService.mask_stream_url(stream_url)
        return {
            "camera_id": camera_id,
            "name": name,
            "masked_url": masked_url,
            "url_valid": valid_url,
            "status": "ready" if valid_url else "invalid_url",
            "last_snapshot_at": last_snapshot_at.isoformat() if last_snapshot_at else None,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    @staticmethod
    def capture_snapshot(stream_url: str, save_path: Path) -> None:
        try:
            capture_frame(stream_url, save_path)
        except cv2.error as error:
            raise SourceUnavailable("Could not capture a frame from the camera.") from error
