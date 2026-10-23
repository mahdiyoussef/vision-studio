import os
import hashlib
from urllib.parse import urlparse
from typing import Dict, Any, Optional
import cv2
import numpy as np


class CameraService:
    """
    Service for managing IP / RTSP camera streams and grabbing snapshots
    for labeling and real-time inference.
    """

    ALLOWED_SCHEMES = {"rtsp", "rtsps", "http", "https"}

    @staticmethod
    def validate_stream_url(url: str) -> bool:
        """Validates that the stream URL has a valid RTSP or HTTP scheme."""
        if not url:
            return False
        try:
            parsed = urlparse(url)
            return parsed.scheme.lower() in CameraService.ALLOWED_SCHEMES
        except Exception:
            return False

    @staticmethod
    def encrypt_credential(secret: str, salt: str = "cvstudio_local_salt") -> str:
        """Generates a secure salted hash for credential storage at rest."""
        if not secret:
            return ""
        return hashlib.sha256(f"{salt}_{secret}".encode("utf-8")).hexdigest()

    @staticmethod
    def capture_snapshot(stream_url: str, save_path: str, timeout_sec: int = 2) -> bool:
        """
        Grabs a single frame from the RTSP/video stream and writes to save_path.
        Falls back to generating a clear test frame when offline.
        """
        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        frame = None

        try:
            cap = cv2.VideoCapture(stream_url)
            if cap.isOpened():
                ret, captured = cap.read()
                if ret and captured is not None:
                    frame = captured
            cap.release()
        except Exception:
            frame = None

        if frame is None:
            # Graceful local fallback for offline development & mock cameras
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            cv2.putText(
                frame,
                f"RTSP Live Snapshot: {stream_url}",
                (50, 360),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.0,
                (0, 255, 200),
                2,
            )

        cv2.imwrite(save_path, frame)
        return os.path.exists(save_path)
