"""Read bounded, real image samples for resumable jobs."""

from contextlib import contextmanager
from math import isfinite
from pathlib import Path

import cv2

MAX_VIDEO_BYTES = 128 * 1024**2
MAX_VIDEO_SAMPLES = 250
VIDEO_SUFFIXES = {".mp4", ".m4v", ".mov", ".avi", ".webm", ".mkv"}


class SourceUnavailable(ValueError):
    pass


def save_video(source, target):
    written = 0
    with target.open("xb") as output:
        while chunk := source.read(1024**2):
            written += len(chunk)
            if written > MAX_VIDEO_BYTES:
                raise ValueError("Choose a video under 128 MiB.")
            output.write(chunk)


@contextmanager
def video_capture(source):
    capture = cv2.VideoCapture(
        str(source), cv2.CAP_FFMPEG,
        [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000],
    )
    try:
        if not capture.isOpened():
            raise SourceUnavailable("Could not open the video or camera stream.")
        yield capture
    finally:
        capture.release()


def video_samples(path: Path, every_seconds: float):
    with video_capture(path) as capture:
        fps = capture.get(cv2.CAP_PROP_FPS)
        frames = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if not isfinite(fps) or fps <= 0 or not isfinite(frames) or frames < 1:
            raise ValueError("The video does not report a frame rate and length.")
        step = max(1, round(every_seconds * fps))
        indices = range(0, int(frames), step)
        if len(indices) > MAX_VIDEO_SAMPLES:
            raise ValueError("Increase the sampling interval to process at most 250 frames.")
        return {"fps": fps, "frames": list(indices)}


def capture_frame(source: Path | str, target: Path, frame_index: int | None = None):
    with video_capture(source) as capture:
        if frame_index and not capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index):
            raise SourceUnavailable(f"Could not seek to video frame {frame_index}.")
        available, frame = capture.read()
        if not available or frame is None:
            raise SourceUnavailable("Could not read a frame from this source.")
    if not cv2.imwrite(str(target), frame):
        raise OSError("Could not save the captured inference frame.")
