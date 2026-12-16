from typing import List
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import asyncio

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import BenchmarkResult, DatasetVersion, ModelEvaluation, Project, TrainingRun
from apps.backend.src.modules.inference.infrastructure.checkpoint_catalog import resolve_checkpoint
from apps.backend.src.shared.schemas import (
    ExportRequestModel, ExportRecordResponse, BenchmarkRunRequest, BenchmarkResultResponse,
)
from apps.backend.src.modules.mlops.application.export_benchmark_service import export_model
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable
from apps.backend.src.modules.mlops.application.model_evaluation import artifacts_match, benchmark_response, evaluate_checkpoint

router = APIRouter(tags=["Export & Benchmark"])


@router.post("/projects/{project_id}/exports", response_model=List[ExportRecordResponse])
async def export_matrix(project_id: str, body: ExportRequestModel, model_version_id: str = None, training_run_id: str = None, db: AsyncSession = Depends(get_db)):
    if [fmt.lower() for fmt in body.formats] != ["onnx"]:
        raise HTTPException(status_code=400, detail="Validated export currently supports one format, ONNX.")
    checkpoint, _, model_id, run_id = await resolve_checkpoint(project_id, model_version_id, training_run_id, db)
    try:
        record = await asyncio.to_thread(export_model, checkpoint, model_id or run_id, "onnx")
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return [ExportRecordResponse(**record)]


@router.post("/projects/{project_id}/benchmark", response_model=List[BenchmarkResultResponse])
async def run_benchmark(project_id: str, body: BenchmarkRunRequest, training_run_id: str = None, db: AsyncSession = Depends(get_db)):
    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if [fmt.lower() for fmt in body.formats] != ["onnx"]:
        raise HTTPException(status_code=400, detail="Measured benchmarks support ONNX on CPU.")
    if body.model_version_id and training_run_id:
        raise HTTPException(status_code=400, detail="Choose either a registered model or a training run.")
    checkpoint, _, model_id, run_id = await resolve_checkpoint(project_id, body.model_version_id, training_run_id, db)
    run = await db.get(TrainingRun, run_id)
    dataset_id = run.dataset_version_id
    snapshot = await db.get(DatasetVersion, dataset_id) if dataset_id else None
    if snapshot is None or snapshot.project_id != project_id:
        raise HTTPException(status_code=409, detail="The training run needs a frozen dataset version.")
    manifest, digest = snapshot.manifest, snapshot.sha256
    if body.evaluation_split == "holdout" and not manifest.get("holdout_ratio", 0):
        raise HTTPException(
            status_code=409,
            detail="This run has no reserved holdout. Create a holdout snapshot and retrain before release evaluation.",
        )
    await db.rollback()
    benchmark_id = str(uuid4())
    try:
        data = await asyncio.to_thread(
            evaluate_checkpoint, checkpoint, manifest, digest, benchmark_id, body.evaluation_split,
        )
        data["report"]["dataset_version_id"] = dataset_id
        data["report"]["dataset_sha256"] = digest
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except OSError as error:
        raise HTTPException(status_code=503, detail="The benchmark inputs or output could not be accessed.") from error

    evaluation = ModelEvaluation(benchmark_id=benchmark_id, **data)
    try:
        current, _, _, _ = await resolve_checkpoint(project_id, model_id, None if model_id else run_id, db)
        run = await db.get(TrainingRun, run_id)
        snapshot = await db.get(DatasetVersion, dataset_id)
        if (
            run is None or run.dataset_version_id != dataset_id or snapshot is None or snapshot.sha256 != digest
            or not await asyncio.to_thread(artifacts_match, current, evaluation)
        ):
            raise HTTPException(status_code=409, detail="The evaluation inputs changed. Run the benchmark again.")
        report = evaluation.report
        result = BenchmarkResult(
            id=benchmark_id, project_id=project_id, model_version_id=model_id, training_run_id=run_id,
            format="onnx", device="cpu", map50=report["map50"], map50_95=report["map50_95"],
            latency_ms=report["latency_ms"], size_mb=report["size_mb"],
        )
        db.add(result)
        await db.flush()
        db.add(evaluation)
        await db.commit()
    except Exception:
        Path(evaluation.artifact_path).unlink(missing_ok=True)
        raise
    await db.refresh(result)
    await db.refresh(evaluation)
    return [benchmark_response(result, evaluation)]


@router.get("/projects/{project_id}/benchmarks", response_model=List[BenchmarkResultResponse])
async def list_benchmarks(project_id: str, db: AsyncSession = Depends(get_db)):
    rows = await db.execute(
        select(BenchmarkResult, ModelEvaluation).outerjoin(ModelEvaluation)
        .where(BenchmarkResult.project_id == project_id).order_by(BenchmarkResult.created_at.desc()),
    )
    return [benchmark_response(result, evaluation) for result, evaluation in rows]
