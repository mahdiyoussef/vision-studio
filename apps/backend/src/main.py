from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import inspect, text
from apps.backend.src.config.settings import settings
from apps.backend.src.database.session import engine, Base
from apps.backend.src.database.schema_compat import LINT_COLUMNS, TRAINING_JOB_COLUMNS, WORKFLOW_COLUMNS
from apps.backend.src.shared.errors import RequestErrors, http_exception, validation_exception
from apps.backend.src.modules.training.application.training_service import training_queue
from apps.backend.src.modules.projects.interface import projects_router as projects
from apps.backend.src.modules.media.interface import media_router as media
from apps.backend.src.modules.augmentation.interface import augmentation_router as augmentation
from apps.backend.src.modules.training.interface import training_router as training
from apps.backend.src.modules.datasets.interface import datasets_router as datasets
from apps.backend.src.modules.mlops.interface import router as registry
from apps.backend.src.modules.labeling.interface import auto_label_router as auto_label
from apps.backend.src.modules.system.interface import health_router as health
from apps.backend.src.modules.inference.interface import inference_router as inference
from apps.backend.src.modules.datasets.interface import exports_router as exports
from apps.backend.src.modules.system.interface import system_router as system
from apps.backend.src.modules.labeling.interface import cvat_router as cvat
from apps.backend.src.modules.media.interface import imports_router as imports
from apps.backend.src.modules.media.interface import coco_import_router as coco_import
from apps.backend.src.modules.datasets.interface import dataset_doctor_router as dataset_doctor
from apps.backend.src.modules.geoai.interface import geoai_router as geoai
from apps.backend.src.modules.inference.interface import inference_jobs_router as inference_jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure database tables exist on startup
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(ensure_training_execution_mode)
        await conn.run_sync(ensure_training_job_columns)
        await conn.run_sync(ensure_capture_group_column)
        await conn.run_sync(ensure_media_lineage_column)
        await conn.run_sync(ensure_lint_columns)
        await conn.run_sync(ensure_workflow_columns)
    async with training_queue():
        yield


def ensure_training_execution_mode(connection):
    # Existing Electron installs may have been created without Alembic.
    columns = inspect(connection).get_columns("training_runs")
    if not any(column["name"] == "execution_mode" for column in columns):
        connection.execute(text(
            "ALTER TABLE training_runs ADD COLUMN execution_mode VARCHAR(10) DEFAULT 'unknown' NOT NULL"
        ))


def ensure_training_job_columns(connection):
    columns = {column["name"] for column in inspect(connection).get_columns("training_runs")}
    for name, definition in TRAINING_JOB_COLUMNS.items():
        if name not in columns:
            connection.execute(text(f"ALTER TABLE training_runs ADD COLUMN {name} {definition}"))


def ensure_capture_group_column(connection):
    if "capture_group" not in {column["name"] for column in inspect(connection).get_columns("media_assets")}:
        connection.execute(text("ALTER TABLE media_assets ADD COLUMN capture_group VARCHAR(100)"))


def ensure_media_lineage_column(connection):
    if "source_lineage" not in {column["name"] for column in inspect(connection).get_columns("media_assets")}:
        connection.execute(text("ALTER TABLE media_assets ADD COLUMN source_lineage JSON"))


def ensure_lint_columns(connection):
    columns = {column["name"] for column in inspect(connection).get_columns("lint_flags")}
    for name, definition in LINT_COLUMNS.items():
        if name not in columns:
            connection.execute(text(f"ALTER TABLE lint_flags ADD COLUMN {name} {definition}"))


def ensure_workflow_columns(connection):
    inspector = inspect(connection)
    for table, (name, definition) in WORKFLOW_COLUMNS.items():
        if name not in {column["name"] for column in inspector.get_columns(table)}:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_exception_handler(StarletteHTTPException, http_exception)
app.add_exception_handler(RequestValidationError, validation_exception)
app.add_middleware(RequestErrors)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["ETag", "X-Request-ID"],
)

app.include_router(projects.router)
app.include_router(media.router)
app.include_router(augmentation.router)
app.include_router(training.router)
app.include_router(datasets.router)
app.include_router(registry.router)
app.include_router(auto_label.router)
app.include_router(health.router)
app.include_router(inference.router)
app.include_router(exports.router)
app.include_router(system.router)
app.include_router(cvat.router)
app.include_router(imports.router)
app.include_router(coco_import.router)
app.include_router(inference_jobs.router)
app.include_router(geoai.router)
app.include_router(dataset_doctor.router)


@app.get("/health", tags=["System"])
async def health_check():
    return {
        "status": "ok",
        "version": settings.VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.API_HOST, port=settings.API_PORT)
