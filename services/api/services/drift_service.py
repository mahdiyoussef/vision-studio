"""Privacy-aware deployment drift monitoring against a reviewed baseline."""

from __future__ import annotations

import math
from typing import Any


def compute_psi(baseline_counts: dict[str, int], current_counts: dict[str, int], eps: float = 1e-4) -> float:
    """Compute Population Stability Index (PSI) across categorical/confidence bins."""
    keys = sorted(set(baseline_counts) | set(current_counts))
    if not keys:
        return 0.0
    base_total = sum(baseline_counts.values()) or 1
    curr_total = sum(current_counts.values()) or 1
    psi = 0.0
    for key in keys:
        p = max(eps, baseline_counts.get(key, 0) / base_total)
        q = max(eps, current_counts.get(key, 0) / curr_total)
        psi += (q - p) * math.log(q / p)
    return round(psi, 4)


def evaluate_deployment_drift(
    baseline: dict[str, Any],
    current: dict[str, Any],
    *,
    psi_threshold: float = 0.2,
    confidence_shift_threshold: float = 0.15,
) -> dict[str, Any]:
    """Compare a current deployment window summary against a fixed baseline."""
    base_conf = float(baseline.get("mean_confidence", 0.0))
    curr_conf = float(current.get("mean_confidence", 0.0))
    confidence_delta = round(curr_conf - base_conf, 4)

    class_psi = compute_psi(
        baseline.get("class_counts", {}),
        current.get("class_counts", {}),
    )
    bin_psi = compute_psi(
        baseline.get("confidence_bins", {}),
        current.get("confidence_bins", {}),
    )
    max_psi = max(class_psi, bin_psi)

    alerts = []
    if max_psi >= psi_threshold:
        alerts.append({
            "type": "distribution_shift",
            "severity": "high" if max_psi >= psi_threshold * 1.5 else "medium",
            "metric": "psi",
            "value": max_psi,
            "threshold": psi_threshold,
            "message": f"Distribution PSI ({max_psi:.4f}) exceeded threshold ({psi_threshold:.4f}).",
        })
    if abs(confidence_delta) >= confidence_shift_threshold:
        alerts.append({
            "type": "confidence_shift",
            "severity": "medium",
            "metric": "mean_confidence_delta",
            "value": confidence_delta,
            "threshold": confidence_shift_threshold,
            "message": f"Mean confidence shifted by {confidence_delta:+.4f}.",
        })

    return {
        "model_version_id": current.get("model_version_id") or baseline.get("model_version_id"),
        "window_id": current.get("window_id"),
        "drift_detected": len(alerts) > 0,
        "class_psi": class_psi,
        "confidence_bin_psi": bin_psi,
        "max_psi": max_psi,
        "confidence_delta": confidence_delta,
        "alerts": alerts,
        "review_sample_ids": current.get("sample_media_ids", [])[:20],
    }
