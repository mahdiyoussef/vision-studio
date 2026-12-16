"""Model Ensemble & Weighted Box Fusion (WBF) Service.

Combines detection outputs from multiple models:
- Clusters overlapping detections across models
- Fuses bounding box coordinates via confidence weighting:
    x_fused = sum(c_i * x_i) / sum(c_i)
- Boosts consensus detections and penalizes single-model hallucination
"""
from typing import List, Dict, Any, Tuple
import numpy as np
from apps.backend.src.modules.labeling.domain.annotation_linter import compute_box_iou


def weighted_box_fusion(
    model_predictions: List[List[Dict[str, Any]]],
    weights: List[float] = None,
    iou_threshold: float = 0.55,
    skip_box_threshold: float = 0.05,
) -> List[Dict[str, Any]]:
    """Applies Weighted Box Fusion to a list of model detection sets.

    model_predictions: list of lists, where each inner list contains detections from one model:
        [{'bbox': {'x': float, 'y': float, 'w': float, 'h': float}, 'confidence': float, 'class_name': str, 'class_id': str}]
    weights: optional list of model importance weights (defaults to 1.0 each)
    """
    num_models = len(model_predictions)
    if num_models == 0:
        return []
    if num_models == 1:
        return model_predictions[0]

    if weights is None or len(weights) != num_models:
        weights = [1.0] * num_models

    # Normalize weights so they sum to num_models
    weight_sum = sum(weights) or 1.0
    weights = [w / weight_sum * num_models for w in weights]

    # Collect all boxes grouped by class
    by_class: Dict[str, List[Dict[str, Any]]] = {}
    for m_idx, preds in enumerate(model_predictions):
        w = weights[m_idx]
        for p in preds:
            conf = p.get("confidence", 0.0)
            if conf < skip_box_threshold:
                continue
            item = {
                "bbox": p["bbox"],
                "confidence": conf,
                "weight": w,
                "class_name": p.get("class_name", "object"),
                "class_id": p.get("class_id", ""),
            }
            by_class.setdefault(item["class_name"], []).append(item)

    fused_results: List[Dict[str, Any]] = []

    for cls_name, boxes in by_class.items():
        # Sort by confidence descending
        boxes = sorted(boxes, key=lambda b: b["confidence"], reverse=True)
        clusters: List[List[Dict[str, Any]]] = []

        for b in boxes:
            matched = False
            for cluster in clusters:
                # Compare to first or average box in cluster
                iou = compute_box_iou(b["bbox"], cluster[0]["bbox"])
                if iou >= iou_threshold:
                    cluster.append(b)
                    matched = True
                    break
            if not matched:
                clusters.append([b])

        # Fuse each cluster
        for cluster in clusters:
            total_weight = sum(b["confidence"] * b["weight"] for b in cluster)
            if total_weight <= 0:
                continue

            f_x = sum(b["bbox"]["x"] * b["confidence"] * b["weight"] for b in cluster) / total_weight
            f_y = sum(b["bbox"]["y"] * b["confidence"] * b["weight"] for b in cluster) / total_weight
            f_w = sum(b["bbox"]["w"] * b["confidence"] * b["weight"] for b in cluster) / total_weight
            f_h = sum(b["bbox"]["h"] * b["confidence"] * b["weight"] for b in cluster) / total_weight

            # Fused confidence: average confidence of supporting models scaled by agreement
            avg_conf = sum(b["confidence"] for b in cluster) / len(cluster)
            model_coverage = min(1.0, len(cluster) / num_models)
            fused_conf = avg_conf * (0.8 + 0.2 * model_coverage)

            fused_results.append({
                "class_name": cls_name,
                "class_id": cluster[0]["class_id"],
                "confidence": round(float(fused_conf), 3),
                "bbox": {
                    "x": round(float(f_x), 4),
                    "y": round(float(f_y), 4),
                    "w": round(float(f_w), 4),
                    "h": round(float(f_h), 4),
                },
                "cluster_size": len(cluster),
            })

    return sorted(fused_results, key=lambda d: d["confidence"], reverse=True)

