import uuid
import random
from typing import Dict, Any, List, Optional


class LocalHyperparameterSearchService:
    """
    Manages local Bayesian / multi-trial hyperparameter optimization studies.
    Generates bounded parameter configurations, tracks trial metrics,
    and identifies the Pareto-optimal parameter set.
    """

    def __init__(self):
        # In-memory studies cache (can be persisted to SQLite)
        self.studies: Dict[str, Dict[str, Any]] = {}

    def create_study(
        self,
        project_id: str,
        search_space: Dict[str, Any],
        n_trials: int = 10,
        maximize_metric: str = "val/mAP50",
    ) -> str:
        search_id = str(uuid.uuid4())
        self.studies[search_id] = {
            "search_id": search_id,
            "project_id": project_id,
            "search_space": search_space,
            "n_trials": n_trials,
            "maximize_metric": maximize_metric,
            "trials": [],
            "status": "running",
            "best_trial": None,
        }
        return search_id

    def sample_parameters(self, search_space: Dict[str, Any]) -> Dict[str, Any]:
        """Samples a hyperparameter configuration respecting bounds."""
        params: Dict[str, Any] = {}
        for key, bounds in search_space.items():
            if isinstance(bounds, list):
                if len(bounds) == 2 and all(isinstance(x, (int, float)) for x in bounds):
                    low, high = float(bounds[0]), float(bounds[1])
                    if low > 0 and high / low > 100:  # log scale
                        val = 10 ** random.uniform(math_log10(low), math_log10(high))
                    else:
                        val = random.uniform(low, high)
                    params[key] = round(val, 6)
                elif all(isinstance(x, (int, str)) for x in bounds):  # categorical
                    params[key] = random.choice(bounds)
                else:
                    params[key] = bounds[0]
            else:
                params[key] = bounds
        return params

    def record_trial(
        self,
        search_id: str,
        params: Dict[str, Any],
        metric_value: float,
        epoch: int = 10,
    ) -> Dict[str, Any]:
        study = self.studies.get(search_id)
        if not study:
            raise KeyError(f"Study {search_id} not found")

        trial_id = len(study["trials"]) + 1
        trial_data = {
            "trial_id": trial_id,
            "params": params,
            "value": round(float(metric_value), 4),
            "epoch": epoch,
            "state": "COMPLETED",
        }
        study["trials"].append(trial_data)

        # Update best trial
        current_best = study.get("best_trial")
        if current_best is None or trial_data["value"] > current_best["value"]:
            study["best_trial"] = trial_data

        if len(study["trials"]) >= study["n_trials"]:
            study["status"] = "completed"

        return trial_data

    def get_study_status(self, search_id: str) -> Dict[str, Any]:
        study = self.studies.get(search_id)
        if not study:
            raise KeyError(f"Study {search_id} not found")

        trials = study["trials"]
        best_trial = study.get("best_trial")

        return {
            "search_id": search_id,
            "project_id": study["project_id"],
            "status": study["status"],
            "completed_trials": len(trials),
            "total_trials": study["n_trials"],
            "maximize_metric": study["maximize_metric"],
            "best_params": best_trial["params"] if best_trial else None,
            "best_value": best_trial["value"] if best_trial else None,
            "trials": trials,
        }


def math_log10(x: float) -> float:
    import math
    return math.log10(max(1e-9, x))


# Singleton instance
hp_service = LocalHyperparameterSearchService()

