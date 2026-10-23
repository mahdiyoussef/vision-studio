from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
import asyncio

from services.api.database import get_db
from services.api.models import Project, AugmentationRecipe, TrainingRun
from services.api.schemas import (
    TrainingRunCreate,
    TrainingRunResponse,
    TrainingRunCancelResponse,
)
from services.api.services.training_service import (
    validate_training_yaml,
    run_training_job_background,
    cancel_training_run,
    register_metric_queue,
    unregister_metric_queue,
    PRESET_CONFIGS,
)

router = APIRouter(tags=["Training Console"])


@router.post("/projects/{project_id}/training-runs", response_model=TrainingRunResponse, status_code=status.HTTP_201_CREATED)
async def create_training_run(
    project_id: str,
    run_in: TrainingRunCreate,
    db: AsyncSession = Depends(get_db)
):
    # Verify project exists
    stmt = select(Project).where(Project.id == project_id)
    res = await db.execute(stmt)
    project = res.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    # Validate YAML hyperparameter syntax & schema
    try:
        validate_training_yaml(run_in.config_yaml)
    except ValueError as val_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))

    # Verify augmentation recipe if passed
    if run_in.augmentation_recipe_id and run_in.augmentation_recipe_id.strip():
        recipe_stmt = select(AugmentationRecipe).where(AugmentationRecipe.id == run_in.augmentation_recipe_id)
        recipe_res = await db.execute(recipe_stmt)
        if not recipe_res.scalars().first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Augmentation recipe not found")


    rec_id = run_in.augmentation_recipe_id if (run_in.augmentation_recipe_id and run_in.augmentation_recipe_id.strip()) else None
    ds_id = run_in.dataset_version_id if (run_in.dataset_version_id and run_in.dataset_version_id.strip()) else None

    if ds_id:
        from services.api.models import DatasetVersion
        dv_stmt = select(DatasetVersion).where(DatasetVersion.id == ds_id)
        dv_res = await db.execute(dv_stmt)
        if not dv_res.scalars().first():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset version not found")

    run = TrainingRun(
        project_id=project_id,
        augmentation_recipe_id=rec_id,
        dataset_version_id=ds_id,
        name=run_in.name,
        model_variant=run_in.model_variant,
        status="queued",
        config_yaml=run_in.config_yaml,
        metrics_history=[]
    )


    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Launch background job
    asyncio.create_task(run_training_job_background(run.id))

    return TrainingRunResponse.model_validate(run)


@router.get("/projects/{project_id}/training-runs", response_model=List[TrainingRunResponse])
async def list_training_runs(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(TrainingRun).where(TrainingRun.project_id == project_id).order_by(TrainingRun.created_at.desc())
    res = await db.execute(stmt)
    runs = res.scalars().all()
    return [TrainingRunResponse.model_validate(r) for r in runs]


@router.get("/training-runs/{run_id}", response_model=TrainingRunResponse)
async def get_training_run(run_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(TrainingRun).where(TrainingRun.id == run_id)
    res = await db.execute(stmt)
    run = res.scalars().first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training run not found")
    return TrainingRunResponse.model_validate(run)


@router.post("/training-runs/{run_id}/cancel", response_model=TrainingRunCancelResponse)
async def cancel_run_endpoint(run_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(TrainingRun).where(TrainingRun.id == run_id)
    res = await db.execute(stmt)
    run = res.scalars().first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training run not found")

    if run.status in ["completed", "failed", "cancelled"]:
        return TrainingRunCancelResponse(
            id=run.id,
            status=run.status,
            message=f"Training run is already in terminal state '{run.status}'"
        )

    # Trigger cancellation
    was_active = cancel_training_run(run.id)

    # Direct database update fallback
    run.status = "cancelled"
    await db.commit()

    return TrainingRunCancelResponse(
        id=run.id,
        status="cancelled",
        message="Training run requested cancellation"
    )


@router.get("/training/presets", tags=["Training Console"])
async def list_training_presets():
    import yaml as _yaml
    out = []
    for name, cfg in PRESET_CONFIGS.items():
        out.append({"name": name, "config": dict(cfg), "yaml": _yaml.safe_dump(cfg, sort_keys=False)})
    return out


@router.get("/training-runs-compare", tags=["Training Console"])
async def compare_training_runs(ids: str, db: AsyncSession = Depends(get_db)):
    """Side-by-side diff of hyperparameters + final metrics for 2-4 runs."""
    import yaml as _yaml
    run_ids = [r.strip() for r in ids.split(",") if r.strip()][:4]
    if len(run_ids) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide at least 2 run ids")
    stmt = select(TrainingRun).where(TrainingRun.id.in_(run_ids))
    res = await db.execute(stmt)
    runs = res.scalars().all()
    if not runs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No runs found")
    param_keys: set = set()
    metric_keys: set = set()
    run_dicts = []
    for r in runs:
        try:
            cfg = _yaml.safe_load(r.config_yaml) or {}
        except Exception:
            cfg = {}
        param_keys.update(cfg.keys())
        final = (r.metrics_history or [{}])[-1] if r.metrics_history else {}
        metric_keys.update(final.keys())
        run_dicts.append({
            "id": r.id,
            "name": r.name,
            "model_variant": r.model_variant,
            "status": r.status,
            "params": cfg,
            "final_metrics": final,
            "dataset_version_id": getattr(r, "dataset_version_id", None),
            "checkpoint_path": r.checkpoint_path,
        })
    return {"runs": run_dicts, "param_keys": sorted(param_keys), "metric_keys": sorted(metric_keys)}


@router.websocket("/ws/training-runs/{run_id}")
async def websocket_training_metrics(websocket: WebSocket, run_id: str, db: AsyncSession = Depends(get_db)):
    await websocket.accept()

    # Fetch existing run metrics history if available
    stmt = select(TrainingRun).where(TrainingRun.id == run_id)
    res = await db.execute(stmt)
    run = res.scalars().first()
    if run and run.metrics_history:
        for point in run.metrics_history:
            await websocket.send_json({"type": "metric", "data": point})

    queue = await register_metric_queue(run_id)
    try:
        while True:
            msg = await queue.get()
            await websocket.send_json(msg)
    except WebSocketDisconnect:
        pass
    finally:
        unregister_metric_queue(run_id, queue)

