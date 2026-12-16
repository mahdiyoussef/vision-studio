import logging
import os
import uuid
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

class ActiveLearningService:
    """
    Handles MLOps Active Learning by saving low-confidence images locally
    so they can be labeled and used in the next training loop.
    """
    def __init__(self, queue_dir: Optional[str] = None):
        self.queue_dir = Path(queue_dir or os.environ.get("ACTIVE_LEARNING_QUEUE_DIR", "data/active_learning_queue"))
        try:
            self.queue_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.error(f"Failed to create active learning directory: {e}")

    def collect_if_uncertain(self, frame: np.ndarray, detections: list, threshold: float = 0.6) -> bool:
        """
        If any detection has a confidence lower than the threshold,
        save the image to the local queue for manual review and retraining.
        """
        is_uncertain = any(d.confidence < threshold for d in detections)
        if not is_uncertain:
            return False

        filename = f"review_{uuid.uuid4().hex}.jpg"
        target_path = self.queue_dir / filename

        try:
            if not cv2.imwrite(str(target_path), frame):
                logger.error("Active learning could not write %s.", filename)
                return False
            logger.info(f"Active Learning: Saved {filename} to local queue due to low confidence.")
            return True
        except Exception as e:
            logger.error(f"Active Learning local save failed: {e}")
            return False
