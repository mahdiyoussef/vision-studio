from typing import List

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.mlops.application.model_evaluation import (
    compare_evaluations,
    evaluations_for_run,
)
from apps.backend.src.shared.models import (
    ModelEvaluation,
    ModelVersion,
    Project,
)
from apps.backend.src.shared.schemas import (
    HPSearchCreate,
    HPSearchResponse,
    PluginInfoResponse,
)
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Model Registry"])


@router.post("/projects/{project_id}/hp-searches", response_model=HPSearchResponse, status_code=status.HTTP_201_CREATED)
async def start_hyperparameter_search(
    project_id: str,
    body: HPSearchCreate,
    db: AsyncSession = Depends(get_db)
):
    """Initiates a durable hyperparameter optimization study.

    Trials are persisted to the database. Only validation metrics drive
    selection; holdout splits are never used.
    """
    from apps.backend.src.modules.training.infrastructure.optuna_service import hp_service

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    search_id = await hp_service.create_study(
        db=db,
        project_id=project_id,
        search_space=body.search_space,
        n_trials=body.n_trials,
        maximize_metric=body.maximize_metric,
    )

    status_data = await hp_service.get_study_status(db, search_id)
    return HPSearchResponse(**status_data)


@router.get("/hp-searches/{search_id}/status", response_model=HPSearchResponse)
async def get_hp_search_status(
    search_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Fetches durable status and trials for a hyperparameter study."""
    from apps.backend.src.modules.training.infrastructure.optuna_service import hp_service
    try:
        status_data = await hp_service.get_study_status(db, search_id)
        return HPSearchResponse(**status_data)
    except KeyError:
        raise HTTPException(status_code=404, detail="Hyperparameter search study not found")


@router.get("/projects/{project_id}/models/compare")
async def compare_project_models(
    project_id: str,
    baseline_id: str,
    candidate_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Compare two measured model evaluations on identical frozen inputs."""
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")

    async def _resolve_evaluation(identifier: str) -> ModelEvaluation:
        direct = await db.get(ModelEvaluation, identifier)
        if direct is not None:
            return direct
        model = await db.get(ModelVersion, identifier)
        if model is None or model.project_id != project_id:
            raise HTTPException(404, f"Evaluation or model '{identifier}' not found in project.")
        if model.training_run_id:
            evals = await evaluations_for_run(db, model.training_run_id)
            for _bench, ev in evals:
                if ev is not None:
                    return ev
        raise HTTPException(422, f"Model '{identifier}' has no measured evaluation.")

    baseline_eval = await _resolve_evaluation(baseline_id)
    candidate_eval = await _resolve_evaluation(candidate_id)
    try:
        return compare_evaluations(baseline_eval, candidate_eval)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/projects/{project_id}/drift/evaluate")
async def evaluate_project_drift(
    project_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Evaluate deployment window drift against a reviewed baseline without exposing raw media."""
    from apps.backend.src.modules.mlops.application.drift_service import evaluate_deployment_drift

    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")
    baseline = body.get("baseline")
    current = body.get("current")
    if not isinstance(baseline, dict) or not isinstance(current, dict):
        raise HTTPException(422, "Provide 'baseline' and 'current' summary objects.")
    psi_threshold = float(body.get("psi_threshold", 0.2))
    conf_threshold = float(body.get("confidence_shift_threshold", 0.15))
    return evaluate_deployment_drift(
        baseline,
        current,
        psi_threshold=psi_threshold,
        confidence_shift_threshold=conf_threshold,
    )


# --- F18: Custom Model Adapter Plugins ---

@router.get("/plugins", response_model=List[PluginInfoResponse])
async def list_model_plugins():
    """Lists registered custom model plugins (e.g. RT-DETR, custom detectors)."""
    from apps.backend.src.modules.system.application.plugin_adapter_service import plugin_manager
    plugins = plugin_manager.list_plugins()
    return [
        PluginInfoResponse(
            plugin_name=p["plugin_name"],
            plugin_class=p["class"],
            status=p["status"],
        )
        for p in plugins
    ]
