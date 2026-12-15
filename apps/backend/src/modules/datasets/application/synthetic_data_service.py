import hashlib
import json
import os
import random
import uuid
from typing import Any, Dict, List, Optional, Tuple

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
        bg_paths: Optional[List[str]] = None,
        fg_paths: Optional[List[str]] = None,
        seed: Optional[int] = None,
        scale_range: Tuple[float, float] = (0.7, 1.2),
        class_name: str = "synthetic_object",
    ) -> List[Dict[str, Any]]:
        """Generates a seeded batch of synthetic composite images, labels, hashes, and provenance."""
        os.makedirs(output_dir, exist_ok=True)
        rng = random.Random(seed)
        results: List[Dict[str, Any]] = []

        # Synthetic fallback assets when caller provides no disk paths
        dummy_bg = np.full((480, 640, 3), 120, dtype=np.uint8)
        dummy_fg = np.zeros((80, 80, 3), dtype=np.uint8)
        cv2.circle(dummy_fg, (40, 40), 35, (0, 200, 255), -1)

        valid_bgs = [p for p in (bg_paths or []) if os.path.exists(p)]
        valid_fgs = [p for p in (fg_paths or []) if os.path.exists(p)]

        for i in range(count):
            bg = dummy_bg.copy()
            fg = dummy_fg.copy()
            bg_source = "synthetic_fallback"
            fg_source = "synthetic_fallback"

            if valid_bgs:
                chosen_bg = valid_bgs[rng.randrange(len(valid_bgs))]
                loaded_bg = cv2.imread(chosen_bg)
                if loaded_bg is not None:
                    bg = loaded_bg
                    bg_source = chosen_bg

            if valid_fgs:
                chosen_fg = valid_fgs[rng.randrange(len(valid_fgs))]
                loaded_fg = cv2.imread(chosen_fg)
                if loaded_fg is not None:
                    fg = loaded_fg
                    fg_source = chosen_fg

            h, w = bg.shape[:2]
            cx = rng.randint(w // 4, 3 * w // 4)
            cy = rng.randint(h // 4, 3 * h // 4)
            scale = round(rng.uniform(scale_range[0], scale_range[1]), 4)

            comp_img, bbox = self.composite_object(bg, fg, (cx, cy), scale=scale)

            ext = ".png" if seed is not None else ".jpg"
            stem = f"synth_{seed}_{i:04d}" if seed is not None else f"synth_{uuid.uuid4().hex[:8]}"
            filename = f"{stem}{ext}"
            file_path = os.path.join(output_dir, filename)
            cv2.imwrite(file_path, comp_img)

            with open(file_path, "rb") as fh:
                image_sha256 = hashlib.sha256(fh.read()).hexdigest()

            annotations = [
                {
                    "bbox": bbox,
                    "class_name": class_name,
                    "area": round(bbox["w"] * bbox["h"] * w * h, 1),
                }
            ]
            label_hash = hashlib.sha256(
                json.dumps(annotations, sort_keys=True).encode("utf-8")
            ).hexdigest()

            provenance = {
                "is_synthetic": True,
                "seed": seed,
                "index": i,
                "bg_source": bg_source,
                "fg_source": fg_source,
                "placement": [cx, cy],
                "scale": scale,
                "image_sha256": image_sha256,
                "label_hash": label_hash,
            }

            results.append({
                "filename": filename,
                "file_path": file_path,
                "width": w,
                "height": h,
                "is_synthetic": True,
                "image_sha256": image_sha256,
                "label_hash": label_hash,
                "provenance": provenance,
                "annotations": annotations,
            })

        return results

