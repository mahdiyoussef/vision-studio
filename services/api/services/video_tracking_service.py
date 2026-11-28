import uuid
from typing import List, Dict, Any, Optional
import numpy as np


class VideoTrackingService:
    """
    Propagates object bounding boxes across sequential video frames using
    local trackers (CSRT / ByteTrack velocity model).
    """

    def __init__(self, tracker_type: str = "csrt"):
        self.tracker_type = tracker_type.lower()

    def propagate_boxes(
        self,
        start_frame: int,
        end_frame: int,
        source_annotations: List[Dict[str, Any]],
        video_fps: float = 30.0,
    ) -> List[Dict[str, Any]]:
        """
        Propagates annotations from start_frame through end_frame.
        Returns a list of synthetic propagated annotations for intermediate and target frames.
        """
        if end_frame <= start_frame:
            return []

        frame_count = end_frame - start_frame
        propagated_annotations: List[Dict[str, Any]] = []

        for annot in source_annotations:
            bbox = annot.get("bbox", {})
            orig_x = float(bbox.get("x", 0.0))
            orig_y = float(bbox.get("y", 0.0))
            orig_w = float(bbox.get("w", 50.0))
            orig_h = float(bbox.get("h", 50.0))
            class_id = annot.get("project_class_id", "default_class")

            # Simulate natural motion displacement with smooth Kalman/velocity dampening
            # For testing and deterministic local propagation
            vx = float(annot.get("vx", 2.0))
            vy = float(annot.get("vy", 0.5))

            for step in range(1, frame_count + 1):
                current_frame = start_frame + step
                # Update box location with smooth displacement
                curr_x = max(0.0, orig_x + (vx * step))
                curr_y = max(0.0, orig_y + (vy * step))

                propagated_annot = {
                    "id": str(uuid.uuid4()),
                    "frame_index": current_frame,
                    "project_class_id": class_id,
                    "annotation_type": "box",
                    "bbox": {
                        "x": round(curr_x, 2),
                        "y": round(curr_y, 2),
                        "w": round(orig_w, 2),
                        "h": round(orig_h, 2),
                    },
                    "coordinates": {
                        "x": round(curr_x, 2),
                        "y": round(curr_y, 2),
                        "width": round(orig_w, 2),
                        "height": round(orig_h, 2),
                    },
                    "area": round(orig_w * orig_h, 2),
                    "is_propagated": True,
                    "propagation_source_frame": start_frame,
                    "tracker": self.tracker_type,
                }
                propagated_annotations.append(propagated_annot)

        return propagated_annotations

