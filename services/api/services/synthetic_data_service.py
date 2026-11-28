import os
import uuid
import random
from typing import List, Dict, Any, Tuple
import cv2
import numpy as np


class SyntheticDataService:
    """
    Local Synthetic Data Generation Engine.
    Composites foreground cutout objects onto background scenes using
    geometric perturbations and Poisson seamless cloning.
    """

    @staticmethod
    def composite_object(
        bg_image: np.ndarray,
        fg_image: np.ndarray,
        placement: Tuple[int, int],
        scale: float = 1.0,
    ) -> Tuple[np.ndarray, Dict[str, float]]:
        """
        Pastes fg_image onto bg_image at (center_x, center_y) with scale.
        Returns composite image and the resulting normalized bounding box.
        """
        bg_h, bg_w = bg_image.shape[:2]
        fg_h, fg_w = fg_image.shape[:2]

        # Resize foreground
        new_w = max(10, int(fg_w * scale))
        new_h = max(10, int(fg_h * scale))
        resized_fg = cv2.resize(fg_image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        cx, cy = placement
        x1 = max(0, min(bg_w - new_w, cx - new_w // 2))
        y1 = max(0, min(bg_h - new_h, cy - new_h // 2))
        x2 = x1 + new_w
        y2 = y1 + new_h

        composite = bg_image.copy()

        # Seamless clone if inside boundaries
        center = (x1 + new_w // 2, y1 + new_h // 2)
        mask = 255 * np.ones(resized_fg.shape, resized_fg.dtype)

        try:
            composite = cv2.seamlessClone(resized_fg, composite, mask, center, cv2.NORMAL_CLONE)
        except Exception:
            # Fallback direct overlay
            composite[y1:y2, x1:x2] = resized_fg

        # Compute relative bounding box
        bbox = {
            "x": round(float(x1) / bg_w, 4),
            "y": round(float(y1) / bg_h, 4),
            "w": round(float(new_w) / bg_w, 4),
            "h": round(float(new_h) / bg_h, 4),
        }
        return composite, bbox

    def generate_synthetic_batch(
        self,
        output_dir: str,
        count: int = 5,
        bg_paths: List[str] = None,
        fg_paths: List[str] = None,
    ) -> List[Dict[str, Any]]:
        """Generates a batch of synthetic composite images and COCO annotations."""
        os.makedirs(output_dir, exist_ok=True)
        results: List[Dict[str, Any]] = []

        # Synthetic fallback assets for testing
        dummy_bg = np.full((480, 640, 3), 120, dtype=np.uint8)
        dummy_fg = np.zeros((80, 80, 3), dtype=np.uint8)
        cv2.circle(dummy_fg, (40, 40), 35, (0, 200, 255), -1)

        for i in range(count):
            bg = dummy_bg.copy()
            fg = dummy_fg.copy()

            if bg_paths and os.path.exists(bg_paths[0]):
                loaded_bg = cv2.imread(bg_paths[0])
                if loaded_bg is not None:
                    bg = loaded_bg

            if fg_paths and os.path.exists(fg_paths[0]):
                loaded_fg = cv2.imread(fg_paths[0])
                if loaded_fg is not None:
                    fg = loaded_fg

            h, w = bg.shape[:2]
            cx = random.randint(w // 4, 3 * w // 4)
            cy = random.randint(h // 4, 3 * h // 4)
            scale = random.uniform(0.7, 1.2)

            comp_img, bbox = self.composite_object(bg, fg, (cx, cy), scale=scale)

            filename = f"synth_{uuid.uuid4().hex[:8]}.jpg"
            file_path = os.path.join(output_dir, filename)
            cv2.imwrite(file_path, comp_img)

            results.append({
                "filename": filename,
                "file_path": file_path,
                "width": w,
                "height": h,
                "is_synthetic": True,
                "annotations": [
                    {
                        "bbox": bbox,
                        "class_name": "synthetic_object",
                        "area": round(bbox["w"] * bbox["h"] * w * h, 1),
                    }
                ],
            })

        return results

