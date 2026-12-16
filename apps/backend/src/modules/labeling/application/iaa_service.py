from typing import List, Dict, Any, Optional
import numpy as np

from apps.backend.src.modules.labeling.domain.annotation_linter import compute_box_iou


class IAAService:
    """
    Computes Inter-Annotator Agreement (IAA) metrics:
    - Cohen's Kappa for classification agreement
    - Pairwise mean bounding box IoU agreement
    - Identification of most contested/discrepant media assets
    """

    @staticmethod
    def compute_cohens_kappa(rater1: List[str], rater2: List[str]) -> float:
        """
        Calculates Cohen's Kappa between two raters.
        Kappa = (P_o - P_e) / (1 - P_e)
        """
        if not rater1 or len(rater1) != len(rater2):
            return 1.0

        n = len(rater1)
        classes = sorted(list(set(rater1) | set(rater2)))
        if len(classes) <= 1:
            return 1.0

        # Observed agreement P_o
        agree_count = sum(1 for a, b in zip(rater1, rater2) if a == b)
        po = agree_count / n

        # Expected chance agreement P_e
        pe = 0.0
        for c in classes:
            p1 = sum(1 for x in rater1 if x == c) / n
            p2 = sum(1 for x in rater2 if x == c) / n
            pe += p1 * p2

        if pe >= 1.0 or (1.0 - pe) == 0:
            return 1.0

        kappa = (po - pe) / (1.0 - pe)
        return round(float(kappa), 4)

    def compute_pairwise_detection_agreement(
        self,
        set_a: List[Dict[str, Any]],
        set_b: List[Dict[str, Any]],
        iou_threshold: float = 0.5,
    ) -> Dict[str, Any]:
        """Calculates mean IoU and matching rate between two annotation sets."""
        if not set_a and not set_b:
            return {"mean_iou": 1.0, "match_rate": 1.0, "matched_pairs": 0}
        if not set_a or not set_b:
            return {"mean_iou": 0.0, "match_rate": 0.0, "matched_pairs": 0}

        matched_ious = []
        unmatched_a = set(range(len(set_a)))
        unmatched_b = set(range(len(set_b)))

        for i, box_a in enumerate(set_a):
            best_iou = 0.0
            best_j = -1
            for j in list(unmatched_b):
                box_b = set_b[j]
                # Compare same class or general overlap
                iou = compute_box_iou(box_a.get("bbox", {}), box_b.get("bbox", {}))
                if iou > best_iou:
                    best_iou = iou
                    best_j = j

            if best_iou >= iou_threshold and best_j != -1:
                matched_ious.append(best_iou)
                unmatched_a.discard(i)
                unmatched_b.discard(best_j)

        matched_count = len(matched_ious)
        total_boxes = max(len(set_a), len(set_b))
        mean_iou = sum(matched_ious) / matched_count if matched_count > 0 else 0.0
        match_rate = matched_count / total_boxes if total_boxes > 0 else 1.0

        return {
            "mean_iou": round(float(mean_iou), 4),
            "match_rate": round(float(match_rate), 4),
            "matched_pairs": matched_count,
            "unmatched_a": len(unmatched_a),
            "unmatched_b": len(unmatched_b),
        }

