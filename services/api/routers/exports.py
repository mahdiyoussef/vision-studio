from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from services.api.database import get_db
from services.api.models import BenchmarkResult, ModelVersion, TrainingRun
from services.api.schemas import (
    ExportRequestModel, ExportRecordResponse,
    BenchmarkRunRequest, BenchmarkResultResponse,
)
from services.api.services.export_benchmark_service import export_model, benchmark_format, SUPPORTED_FORMATS

router = APIRouter(tags=["Export & Benchmark"])


async def _resolve_ckpt(project_id: str, model_version_id=None, training_run_id=None, db=None):
    if model_version_id:
        mv = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_version_id))).scalars().first()
        if not mv:
            raise HTTPException(status_code=404, detail="Model version not found")
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == mv.training_run_id))).scalars().first()
        return (run.checkpoint_path if run else None), mv.project_id, mv.id, (run.id if run else None)
    if training_run_id:
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == training_run_id))).scalars().first()
        if not run:
            raise HTTPException(status_code=404, detail="Training run not found")
        return run.checkpoint_path, run.project_id, None, run.id
    # latest production or completed
    mv = (await db.execute(select(ModelVersion).where(ModelVersion.project_id == project_id, ModelVersion.stage == "Production").order_by(ModelVersion.version.desc()))).scalars().first()
    if mv:
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == mv.training_run_id))).scalars().first()
        return (run.checkpoint_path if run else None), project_id, mv.id, (run.id if run else None)
    runs = (await db.execute(select(TrainingRun).where(TrainingRun.project_id == project_id, TrainingRun.status == "completed").order_by(TrainingRun.created_at.desc()))).scalars().all()
    if runs:
        return runs[0].checkpoint_path, project_id, None, runs[0].id
    return None, project_id, None, None


@router.post("/projects/{project_id}/exports", response_model=List[ExportRecordResponse])
async def export_matrix(project_id: str, body: ExportRequestModel, model_version_id: str = None, training_run_id: str = None, db: AsyncSession = Depends(get_db)):
    ckpt, pid, mv_id, run_id = await _resolve_ckpt(project_id, model_version_id, training_run_id, db)
    key = mv_id or run_id or project_id
    out = []
    for fmt in body.formats:
        try:
            rec = export_model(ckpt, key, fmt)
            out.append(ExportRecordResponse(**rec))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return out


@router.post("/projects/{project_id}/benchmark", response_model=List[BenchmarkResultResponse])
async def run_benchmark(project_id: str, body: BenchmarkRunRequest, training_run_id: str = None, db: AsyncSession = Depends(get_db)):
    ckpt, pid, mv_id, run_id = await _resolve_ckpt(project_id, body.model_version_id, training_run_id, db)
    key = mv_id or run_id or project_id
    results = []
    for fmt in body.formats:
        if fmt.lower() not in SUPPORTED_FORMATS:
            raise HTTPException(status_code=400, detail=f"Unsupported format '{fmt}'")
        rec = export_model(ckpt, key, fmt)
        bench = benchmark_format(fmt.lower(), rec["size_mb"])
        row = BenchmarkResult(
            project_id=pid,
            model_version_id=mv_id,
            training_run_id=run_id,
            format=fmt.lower(),
            map50=bench["map50"],
            map50_95=bench["map50_95"],
            latency_ms=bench["latency_ms"],
            size_mb=bench["size_mb"],
            device="cpu",
        )
        db.add(row)
        results.append(row)
    await db.commit()
    for r in results:
        await db.refresh(r)
    return [BenchmarkResultResponse.model_validate(r) for r in results]


@router.get("/projects/{project_id}/benchmarks", response_model=List[BenchmarkResultResponse])
async def list_benchmarks(project_id: str, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(BenchmarkResult).where(BenchmarkResult.project_id == project_id).order_by(BenchmarkResult.created_at.desc()))).scalars().all()
    return [BenchmarkResultResponse.model_validate(r) for r in rows]
