from copy import deepcopy
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
import asyncio
import math

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import Project, AugmentationRecipe, DatasetVersion, TrainingRecipeSnapshot, TrainingRun
from apps.backend.src.modules.datasets.application.dataset_version_service import create_dataset_version
from apps.backend.src.modules.datasets.domain.frozen_dataset import validate_training_snapshot
from apps.backend.src.modules.training.infrastructure.ml_execution import training_mode
from apps.backend.src.modules.mlops.application.model_evaluation import evaluations_for_run
from apps.backend.src.shared.schemas import (
    ConfusionMatrixResponse,
    EvaluationErrorsResponse,
    PRCurveResponse,
    TrainingRunCreate,
    TrainingRunResponse,
    TrainingRunCancelResponse,
    TrainingJobEnvelope,
    TrainingJobListEnvelope,
    TrainingJobEventBatch,
    TrainingJobCancelEnvelope,
    DistillationCreate,
    DistillationResponse,
)
from apps.backend.src.modules.training.application.training_jobs import (
    TERMINAL_STATUSES,
    cancel_training_job,
    enqueue_training_run,
    training_events_after,
    training_stream_snapshot,
)
from apps.backend.src.modules.training.application.training_service import PRESET_CONFIGS, interrupt_local_training, validate_training_yaml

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
        config = validate_training_yaml(run_in.config_yaml)
    except ValueError as val_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))

    rec_id = (run_in.augmentation_recipe_id or "").strip() or None
    ds_id = (run_in.dataset_version_id or "").strip() or None
    mode = training_mode(run_in.demo_mode)
    pinned_recipe = None
    if rec_id:
        recipe = await db.scalar(select(AugmentationRecipe).where(
            AugmentationRecipe.id == rec_id, AugmentationRecipe.project_id == project_id,
        ))
        if recipe is None:
            raise HTTPException(status_code=404, detail="Augmentation recipe not found in this project.")

        if mode == "real":
            from albumentations import __version__ as augmentation_version
            from apps.backend.src.modules.augmentation.application.augmentation_service import build_albumentations_pipeline

            spec = deepcopy(recipe.pipeline_spec)
            seed = config.get("seed", 0)
            try:
                build_albumentations_pipeline(spec, seed=seed, strict=True)
            except (TypeError, ValueError) as error:
                raise HTTPException(status_code=422, detail=f"Invalid augmentation recipe. {error}") from error
            pinned_recipe = {
                "id": recipe.id, "name": recipe.name, "version": recipe.version,
                "pipeline_spec": spec, "seed": seed, "albumentations_version": augmentation_version,
            }

    if ds_id:
        snapshot = await db.scalar(select(DatasetVersion).where(
            DatasetVersion.id == ds_id, DatasetVersion.project_id == project_id,
        ))
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Dataset version not found in this project.")
        if mode == "real":
            try:
                validate_training_snapshot(snapshot.manifest, snapshot.sha256)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
    elif mode == "real":
        try:
            snapshot = await create_dataset_version(project_id, "Captured at training submission", 0.8, db)
            ds_id = snapshot.id
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    run = TrainingRun(
        project_id=project_id,
        augmentation_recipe_id=rec_id,
        dataset_version_id=ds_id,
        name=run_in.name,
        model_variant=run_in.model_variant,
        status="queued",
        config_yaml=run_in.config_yaml,
        execution_mode=mode,
        metrics_history=[]
    )


    await enqueue_training_run(db, run, pinned_recipe)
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

    if run.status in TERMINAL_STATUSES:
        return TrainingRunCancelResponse(
            id=run.id,
            status=run.status,
            message=f"Training run is already in terminal state '{run.status}'"
        )

    if not await cancel_training_job(db, run_id):
        await db.refresh(run)
        return TrainingRunCancelResponse(id=run.id, status=run.status, message="Training run reached a terminal state.")
    interrupt_local_training(run_id)

    return TrainingRunCancelResponse(
        id=run.id,
        status="cancelled",
        message="Training run requested cancellation"
    )


@router.post(
    "/v1/projects/{project_id}/training-jobs",
    response_model=TrainingJobEnvelope,
    status_code=status.HTTP_201_CREATED,
)
async def submit_versioned_training_job(
    project_id: str,
    run_in: TrainingRunCreate,
    db: AsyncSession = Depends(get_db),
):
    job = await create_training_run(project_id, run_in, db)
    return TrainingJobEnvelope(job=job)


@router.get(
    "/v1/projects/{project_id}/training-jobs",
    response_model=TrainingJobListEnvelope,
)
async def list_versioned_training_jobs(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    jobs = await list_training_runs(project_id, db)
    return TrainingJobListEnvelope(jobs=jobs)


@router.get("/v1/training-jobs/{run_id}", response_model=TrainingJobEnvelope)
async def get_versioned_training_job(run_id: str, db: AsyncSession = Depends(get_db)):
    job = await get_training_run(run_id, db)
    return TrainingJobEnvelope(job=job)


@router.post("/v1/training-jobs/{run_id}/cancel", response_model=TrainingJobCancelEnvelope)
async def cancel_versioned_training_job(run_id: str, db: AsyncSession = Depends(get_db)):
    job = await cancel_run_endpoint(run_id, db)
    return TrainingJobCancelEnvelope(job=job)


@router.get("/v1/training-jobs/{run_id}/events", response_model=TrainingJobEventBatch)
async def get_versioned_training_job_events(
    run_id: str,
    after: int = Query(default=0, ge=0, le=9007199254740991),
    db: AsyncSession = Depends(get_db),
):
    snapshot = await training_stream_snapshot(db, run_id)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training run not found")
    if after > snapshot["cursor"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The event cursor is ahead of this job. Reconnect from cursor 0.",
        )
    events = await training_events_after(db, run_id, after)
    return TrainingJobEventBatch(
        snapshot=snapshot,
        events=events,
        next_cursor=events[-1]["cursor"] if events else after,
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
        final = (
            {key: value for key, value in r.metrics_history[-1].items()
             if type(value) in (int, float) and math.isfinite(value)}
            if r.execution_mode == "real" and r.metrics_history else {}
        )
        metric_keys.update(final.keys())
        run_dicts.append({
            "id": r.id,
            "name": r.name,
            "model_variant": r.model_variant,
            "status": r.status,
            "execution_mode": r.execution_mode,
            "params": cfg,
            "final_metrics": final,
            "dataset_version_id": getattr(r, "dataset_version_id", None),
            "checkpoint_path": r.checkpoint_path,
        })
    return {"runs": run_dicts, "param_keys": sorted(param_keys), "metric_keys": sorted(metric_keys)}


@router.websocket("/ws/training-runs/{run_id}")
async def websocket_training_metrics(
    websocket: WebSocket,
    run_id: str,
    after: int | None = Query(default=None, ge=0, le=9007199254740991),
    db: AsyncSession = Depends(get_db),
):
    await websocket.accept()
    snapshot = await training_stream_snapshot(db, run_id)
    if snapshot is None:
        await websocket.close(code=1008, reason="Training run not found")
        return

    try:
        latest = snapshot["cursor"]
        if after is None or after > latest or (after == latest and snapshot["status"] in TERMINAL_STATUSES):
            await websocket.send_json(snapshot)
            if after is None:
                # Existing consumers receive the current history as metric messages.
                for point in snapshot["metrics_history"]:
                    await websocket.send_json({"type": "metric", "data": point, "attempt": snapshot["attempt"]})
            if snapshot["status"] in TERMINAL_STATUSES:
                await websocket.close()
                return
            cursor = latest
        else:
            cursor = after

        while True:
            events = await training_events_after(db, run_id, cursor)
            if events:
                for event in events:
                    await websocket.send_json(event)
                    cursor = event["cursor"]
                    if event.get("status") in TERMINAL_STATUSES:
                        await websocket.close()
                        return
                continue
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=0.3)
                if message["type"] == "websocket.disconnect":
                    return
            except TimeoutError:
                continue
    except WebSocketDisconnect:
        return


async def measured_report(run_id: str, db: AsyncSession):
    if await db.get(TrainingRun, run_id) is None:
        raise HTTPException(status_code=404, detail="Training run not found")
    rows = await evaluations_for_run(db, run_id)
    if not rows:
        raise HTTPException(status_code=409, detail="Run a measured ONNX benchmark to review this evaluation.")
    return rows[0][1].report


def evaluation_context(report):
    return {
        "evaluation_split": report.get("evaluation_split", "val"),
        "dataset_version_id": report.get("dataset_version_id"),
        "dataset_sha256": report.get("dataset_sha256"),
    }


@router.get("/training-runs/{run_id}/metrics/confusion-matrix", response_model=ConfusionMatrixResponse)
async def get_run_confusion_matrix(run_id: str, db: AsyncSession = Depends(get_db)):
    report = await measured_report(run_id, db)
    return ConfusionMatrixResponse(
        training_run_id=run_id, curve_classes=list(report["curves"]),
        **evaluation_context(report), **report["confusion"],
    )


@router.get("/training-runs/{run_id}/metrics/pr-curves/{class_name:path}", response_model=PRCurveResponse)
async def get_run_pr_curve(run_id: str, class_name: str, db: AsyncSession = Depends(get_db)):
    report = await measured_report(run_id, db)
    curve = report["curves"].get(class_name)
    if curve is None:
        raise HTTPException(status_code=404, detail="This class has no labeled objects in the evaluated split.")
    return PRCurveResponse(
        training_run_id=run_id, class_name=class_name, **evaluation_context(report), **curve,
    )


@router.get("/training-runs/{run_id}/metrics/prediction-errors", response_model=EvaluationErrorsResponse)
async def get_prediction_errors(run_id: str, db: AsyncSession = Depends(get_db)):
    report = await measured_report(run_id, db)
    return EvaluationErrorsResponse(
        images=report["errors"], confidence_threshold=report["confidence_threshold"],
        iou_threshold=report["iou_threshold"], **evaluation_context(report),
    )


@router.get("/training-runs/{run_id}/snapshot")
async def get_run_reproducibility_snapshot(run_id: str, db: AsyncSession = Depends(get_db)):
    """Audits and retrieves the exact environment & dataset snapshot for this experiment."""
    from apps.backend.src.modules.training.application.reproducibility_service import get_training_snapshot
    return await get_training_snapshot(run_id, db)


@router.get("/training-runs/{run_id}/environment-drift")
async def get_training_environment_drift(run_id: str, db: AsyncSession = Depends(get_db)):
    from apps.backend.src.modules.training.application.reproducibility_service import environment_drift, get_training_snapshot

    snapshot = await get_training_snapshot(run_id, db)
    return environment_drift(snapshot["snapshot_data"])


@router.post("/projects/{project_id}/training-preflight")
async def training_preflight(project_id: str, body: TrainingRunCreate, db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    try:
        config = validate_training_yaml(body.config_yaml)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    issues = []
    snapshot = None
    if body.dataset_version_id:
        snapshot = await db.get(DatasetVersion, body.dataset_version_id)
        if snapshot is None or snapshot.project_id != project_id:
            issues.append({"code": "dataset_missing", "message": "The selected dataset snapshot is unavailable."})
        else:
            try:
                validate_training_snapshot(snapshot.manifest, snapshot.sha256)
            except ValueError as error:
                issues.append({"code": "dataset_invalid", "message": str(error)})

    from apps.backend.src.modules.training.infrastructure.yolo_runner import detect_device, is_ultralytics_available

    if not body.demo_mode:
        if not is_ultralytics_available():
            issues.append({
                "code": "runtime_missing",
                "message": "Install Ultralytics and PyTorch, or launch a demo run.",
            })
        device = detect_device(config.get("device", "auto"))
        if device == "unavailable":
            issues.append({"code": "device_unavailable", "message": "No supported CPU or accelerator runtime was detected."})

    image_count = len(snapshot.manifest.get("images", [])) if snapshot else 0
    split_counts = {}
    if snapshot:
        split_counts = {
            split: sum(image.get("split") == split for image in snapshot.manifest.get("images", []))
            for split in ("train", "val", "holdout")
        }
    return {
        "project_id": project_id,
        "mode": "demo" if body.demo_mode else "real",
        "model_variant": body.model_variant,
        "resolved_config": config,
        "dataset_version_id": body.dataset_version_id,
        "split_counts": split_counts,
        "image_count": image_count,
        "estimated_memory_mb": max(512, int(config.get("batch", 8)) * int(config.get("imgsz", 640)) * 2),
        "assumptions": "Memory estimate is heuristic and not a hardware guarantee.",
        "issues": issues,
        "ready": not issues,
    }


@router.post("/training-runs/{run_id}/re-run", response_model=TrainingRunResponse, status_code=status.HTTP_201_CREATED)
async def rerun_from_snapshot(run_id: str, db: AsyncSession = Depends(get_db)):
    """Exact experiment replay using captured configuration snapshot."""
    orig_run = await db.get(TrainingRun, run_id)
    if not orig_run:
        raise HTTPException(status_code=404, detail="Original run not found")

    pinned_recipe = await db.get(TrainingRecipeSnapshot, run_id)
    if orig_run.execution_mode != "demo":
        dataset = await db.get(DatasetVersion, orig_run.dataset_version_id) if orig_run.dataset_version_id else None
        if dataset is None or dataset.project_id != orig_run.project_id:
            raise HTTPException(status_code=409, detail="This run has no frozen dataset to replay.")
        try:
            validate_training_snapshot(dataset.manifest, dataset.sha256)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        if orig_run.augmentation_recipe_id and pinned_recipe is None:
            raise HTTPException(status_code=409, detail="This run has no frozen augmentation recipe to replay.")

    re_run = TrainingRun(
        project_id=orig_run.project_id,
        augmentation_recipe_id=orig_run.augmentation_recipe_id,
        dataset_version_id=orig_run.dataset_version_id,
        name=f"Replay: {orig_run.name}"[:100],
        model_variant=orig_run.model_variant,
        config_yaml=orig_run.config_yaml,
        execution_mode=training_mode(orig_run.execution_mode == "demo"),
        status="queued",
        metrics_history=[],
    )
    await enqueue_training_run(db, re_run, deepcopy(pinned_recipe.recipe) if pinned_recipe else None)
    return re_run


# --- F13: Model Distillation Pipeline ---

@router.post("/projects/{project_id}/distillation-runs", response_model=DistillationResponse, status_code=status.HTTP_201_CREATED)
async def create_distillation_run(
    project_id: str,
    body: DistillationCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Initiates a local Knowledge Distillation training job, compressing a large teacher model
    into a lightweight edge student variant using temperature-scaled KL loss.
    """
    from apps.backend.src.modules.mlops.application.distillation_service import DistillationService

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    plan = DistillationService.configure_distillation_run(
        project_id=project_id,
        teacher_model_id=body.teacher_model_id,
        student_variant=body.student_variant,
        epochs=body.epochs,
        temperature=body.temperature,
        alpha=body.alpha,
    )
    return DistillationResponse(**plan)



