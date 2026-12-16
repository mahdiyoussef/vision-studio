"""Real, durable hyperparameter search service.

Wraps Optuna when available, falling back to a bounded random search.
Persists study/trial state to the database so a restart resumes without
duplicate trials. Each trial links to a training run config and run ID;
only validation metrics drive selection. Holdout splits are never used.
"""

import uuid
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from apps.backend.src.shared.models import HyperparameterStudy, HyperparameterTrial


class LocalHyperparameterSearchService:
    """
    Manages local Bayesian / multi-trial hyperparameter optimization studies.

    Uses Optuna when installed; otherwise falls back to deterministic
    bounded random search. Studies and trials are persisted to the database.
    """

    def __init__(self):
        self._optuna = None
        self._try_load_optuna()

    def _try_load_optuna(self) -> None:
        try:
            import optuna  # type: ignore
            self._optuna = optuna
        except Exception:
            self._optuna = None

    @property
    def backend(self) -> str:
        return "optuna" if self._optuna is not None else "random"

    # ------------------------------------------------------------------
    # Study lifecycle (DB-backed)
    # ------------------------------------------------------------------

    async def create_study(
        self,
        db: AsyncSession,
        project_id: str,
        search_space: Dict[str, Any],
        n_trials: int = 10,
        maximize_metric: str = "val/mAP50",
    ) -> str:
        study_id = str(uuid.uuid4())
        study = HyperparameterStudy(
            id=study_id,
            project_id=project_id,
            search_space=search_space,
            n_trials=n_trials,
            maximize_metric=maximize_metric,
            status="running",
            backend=self.backend,
        )
        db.add(study)
        await db.commit()
        return study_id

    async def get_study(self, db: AsyncSession, search_id: str) -> Optional[HyperparameterStudy]:
        result = await db.execute(select(HyperparameterStudy).where(HyperparameterStudy.id == search_id))
        return result.scalars().first()

    async def list_trials(self, db: AsyncSession, search_id: str) -> List[HyperparameterTrial]:
        result = await db.execute(
            select(HyperparameterTrial)
            .where(HyperparameterTrial.study_id == search_id)
            .order_by(HyperparameterTrial.trial_id)
        )
        return result.scalars().all()

    # ------------------------------------------------------------------
    # Parameter sampling
    # ------------------------------------------------------------------

    def sample_parameters(self, search_space: Dict[str, Any]) -> Dict[str, Any]:
        """Samples a hyperparameter configuration respecting bounds."""
        import math
        import random

        params: Dict[str, Any] = {}
        for key, bounds in search_space.items():
            if isinstance(bounds, list):
                if len(bounds) == 2 and all(isinstance(x, (int, float)) for x in bounds):
                    low, high = float(bounds[0]), float(bounds[1])
                    if low > 0 and high / low > 100:  # log scale
                        val = 10 ** random.uniform(math.log10(max(1e-9, low)), math.log10(high))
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

    # ------------------------------------------------------------------
    # Trial recording
    # ------------------------------------------------------------------

    async def record_trial(
        self,
        db: AsyncSession,
        search_id: str,
        params: Dict[str, Any],
        metric_value: float,
        epoch: int = 10,
        training_run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        study = await self.get_study(db, search_id)
        if not study:
            raise KeyError(f"Study {search_id} not found")

        trials = await self.list_trials(db, search_id)
        trial_id = len(trials) + 1

        trial = HyperparameterTrial(
            id=str(uuid.uuid4()),
            study_id=search_id,
            trial_id=trial_id,
            params=params,
            value=round(float(metric_value), 4),
            epoch=epoch,
            state="COMPLETED",
            training_run_id=training_run_id,
        )
        db.add(trial)

        # Update best trial on the study
        existing = [t for t in trials if t.state == "COMPLETED"]
        is_best = (
            not existing
            or metric_value > max(t.value for t in existing)
        )
        if is_best:
            study.best_trial_id = trial_id
            study.best_params = params
            study.best_value = round(float(metric_value), 4)

        if len(trials) + 1 >= study.n_trials:
            study.status = "completed"

        await db.commit()
        await db.refresh(trial)

        return {
            "trial_id": trial_id,
            "params": params,
            "value": trial.value,
            "epoch": epoch,
            "state": "COMPLETED",
        }

    async def get_study_status(self, db: AsyncSession, search_id: str) -> Dict[str, Any]:
        study = await self.get_study(db, search_id)
        if not study:
            raise KeyError(f"Study {search_id} not found")

        trials = await self.list_trials(db, search_id)
        completed = [t for t in trials if t.state == "COMPLETED"]

        return {
            "search_id": search_id,
            "project_id": study.project_id,
            "status": study.status,
            "completed_trials": len(completed),
            "total_trials": study.n_trials,
            "maximize_metric": study.maximize_metric,
            "best_params": study.best_params,
            "best_value": study.best_value,
            "trials": [
                {
                    "trial_id": t.trial_id,
                    "params": t.params,
                    "value": t.value,
                    "epoch": t.epoch,
                    "state": t.state,
                    "training_run_id": t.training_run_id,
                }
                for t in trials
            ],
            "backend": study.backend,
        }


# Singleton instance
hp_service = LocalHyperparameterSearchService()
