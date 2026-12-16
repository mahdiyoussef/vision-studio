from datetime import datetime, timezone
import uuid
from typing import List, Optional
from sqlalchemy import CheckConstraint, String, DateTime, ForeignKey, Text, UniqueConstraint, JSON, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from apps.backend.src.database.session import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    projects: Mapped[List["Project"]] = relationship("Project", back_populates="owner", cascade="all, delete-orphan", lazy="selectin")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    task_type: Mapped[str] = mapped_column(String(50), nullable=False, default="detection")
    recipe_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    release_policy: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_project_user_name"),
    )

    owner: Mapped["User"] = relationship("User", back_populates="projects", lazy="selectin")
    classes: Mapped[List["ProjectClass"]] = relationship("ProjectClass", back_populates="project", cascade="all, delete-orphan", lazy="selectin")
    media_assets: Mapped[List["MediaAsset"]] = relationship("MediaAsset", back_populates="project", cascade="all, delete-orphan", lazy="selectin")


class ProjectClass(Base):
    __tablename__ = "project_classes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[str] = mapped_column(String(30), nullable=False, default="#3B82F6")

    project: Mapped["Project"] = relationship("Project", back_populates="classes", lazy="selectin")
    annotations: Mapped[List["Annotation"]] = relationship("Annotation", back_populates="project_class", cascade="all, delete-orphan", lazy="selectin")


class ProjectClassRetirement(Base):
    __tablename__ = "project_class_retirements"

    source_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    destination_id: Mapped[Optional[str]] = mapped_column(String(36))
    destination_name: Mapped[Optional[str]] = mapped_column(String(100))
    annotation_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class MediaAsset(Base):
    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False, default="image/jpeg")
    width: Mapped[Optional[int]] = mapped_column(nullable=True)
    height: Mapped[Optional[int]] = mapped_column(nullable=True)
    capture_group: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_lineage: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    annotation_status: Mapped[str] = mapped_column(String(50), nullable=False, default="unannotated")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="media_assets", lazy="selectin")
    annotations: Mapped[List["Annotation"]] = relationship("Annotation", back_populates="media_asset", cascade="all, delete-orphan", lazy="selectin")
    geo_reference: Mapped[Optional["MediaGeoReference"]] = relationship(
        cascade="all, delete-orphan", lazy="raise",
    )


class MediaGeoReference(Base):
    __tablename__ = "media_geo_references"
    __table_args__ = (
        CheckConstraint("-180 <= west AND west < east AND east <= 180", name="ck_geo_longitudes"),
        CheckConstraint("-90 <= south AND south < north AND north <= 90", name="ck_geo_latitudes"),
    )

    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), primary_key=True)
    west: Mapped[float] = mapped_column()
    south: Mapped[float] = mapped_column()
    east: Mapped[float] = mapped_column()
    north: Mapped[float] = mapped_column()
    source_metadata: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class Annotation(Base):
    __tablename__ = "annotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False)
    project_class_id: Mapped[str] = mapped_column(String(36), ForeignKey("project_classes.id", ondelete="CASCADE"), nullable=False)
    annotation_type: Mapped[str] = mapped_column(String(50), nullable=False, default="box")
    coordinates: Mapped[dict] = mapped_column(JSON, nullable=False)  # JSON points list or box dict
    bbox: Mapped[dict] = mapped_column(JSON, nullable=False)  # {"x": float, "y": float, "w": float, "h": float}
    area: Mapped[float] = mapped_column(nullable=False, default=0.0)
    is_model_generated: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    media_asset: Mapped["MediaAsset"] = relationship("MediaAsset", back_populates="annotations", lazy="selectin")
    project_class: Mapped["ProjectClass"] = relationship("ProjectClass", back_populates="annotations", lazy="selectin")


class MediaImportSession(Base):
    __tablename__ = "media_import_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    entries: Mapped[list] = mapped_column(JSON, nullable=False)
    receipt: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class DatasetDoctorScan(Base):
    __tablename__ = "dataset_doctor_scans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    report: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class AugmentationRecipe(Base):
    __tablename__ = "augmentation_recipes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    pipeline_spec: Mapped[dict] = mapped_column(JSON, nullable=False)  # list of transform dicts
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    augmentation_recipe_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("augmentation_recipes.id", ondelete="SET NULL"), nullable=True)
    dataset_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("dataset_versions.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_variant: Mapped[str] = mapped_column(String(100), nullable=False, default="yolov8n.pt")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="queued")  # queued | running | completed | failed | cancelled
    config_yaml: Mapped[str] = mapped_column(Text, nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="unknown", server_default="unknown")
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    worker_token: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metrics_history: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # list of epoch metric dicts
    checkpoint_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, default=None)
    best_metric: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", lazy="selectin")
    augmentation_recipe: Mapped[Optional["AugmentationRecipe"]] = relationship("AugmentationRecipe", lazy="selectin")


class TrainingRecipeSnapshot(Base):
    __tablename__ = "training_recipe_snapshots"

    training_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), primary_key=True,
    )
    recipe: Mapped[dict] = mapped_column(JSON, nullable=False)


class TrainingEvent(Base):
    __tablename__ = "training_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    training_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), index=True, nullable=False,
    )
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class DatasetVersion(Base):
    """Immutable snapshot of a project's dataset (images + annotations + classes)."""

    __tablename__ = "dataset_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # COCO-style payload + file list
    manifest_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    image_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    annotation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    train_ratio: Mapped[float] = mapped_column(nullable=False, default=0.8)
    holdout_ratio: Mapped[float] = mapped_column(nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class DatasetSlice(Base):
    __tablename__ = "dataset_slices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("dataset_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    filters: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    media_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ModelVersion(Base):
    """Local model registry entry linked to a completed training run."""

    __tablename__ = "model_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    training_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, default=None)  # None | Staging | Production | Archived
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class BenchmarkResult(Base):
    __tablename__ = "benchmark_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    model_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("model_versions.id", ondelete="CASCADE"), nullable=True)
    training_run_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), nullable=True)
    format: Mapped[str] = mapped_column(String(50), nullable=False)  # onnx | openvino | torchscript | tflite ...
    map50: Mapped[float] = mapped_column(nullable=False, default=0.0)
    map50_95: Mapped[float] = mapped_column(nullable=False, default=0.0)
    latency_ms: Mapped[float] = mapped_column(nullable=False, default=0.0)
    size_mb: Mapped[float] = mapped_column(nullable=False, default=0.0)
    device: Mapped[str] = mapped_column(String(50), nullable=False, default="cpu")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ExternalModelArtifact(Base):
    __tablename__ = "external_model_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(32), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="verified")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ModelEvaluation(Base):
    __tablename__ = "model_evaluations"

    benchmark_id: Mapped[str] = mapped_column(ForeignKey("benchmark_results.id", ondelete="CASCADE"), primary_key=True)
    dataset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    checkpoint_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_path: Mapped[str] = mapped_column(Text, nullable=False)
    report: Mapped[dict] = mapped_column(JSON, nullable=False)


class ModelStageChange(Base):
    __tablename__ = "model_stage_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("model_versions.id", ondelete="CASCADE"), index=True)
    replaced_model_id: Mapped[Optional[str]] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"))
    evaluation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("model_evaluations.benchmark_id", ondelete="SET NULL"))
    release_evidence: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    from_stage: Mapped[Optional[str]] = mapped_column(String(50))
    to_stage: Mapped[Optional[str]] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class InferenceJob(Base):
    __tablename__ = "inference_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    inputs: Mapped[dict] = mapped_column(JSON, nullable=False)
    model: Mapped[dict] = mapped_column(JSON, nullable=False)
    cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    results: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class InferenceLog(Base):
    __tablename__ = "inference_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    model_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    training_run_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="SET NULL"), nullable=True)
    latency_ms: Mapped[float] = mapped_column(nullable=False, default=0.0)
    num_detections: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conf_mean: Mapped[float] = mapped_column(nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class LintFlagRecord(Base):
    __tablename__ = "lint_flags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False)
    annotation_id: Mapped[str] = mapped_column(String(36), ForeignKey("annotations.id", ondelete="CASCADE"), nullable=False)
    rule: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="warning")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    dismissed: Mapped[bool] = mapped_column(default=False, nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    issue_signature: Mapped[Optional[str]] = mapped_column(String(64))
    dismissal_reason: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ConfusionMatrixRecord(Base):
    __tablename__ = "confusion_matrices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    training_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    classes: Mapped[list] = mapped_column(JSON, nullable=False)
    matrix: Mapped[list] = mapped_column(JSON, nullable=False)
    background_row: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    background_col: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ReproducibilityRecord(Base):
    __tablename__ = "reproducibility_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    training_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    snapshot_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class EnsembleRecord(Base):
    __tablename__ = "model_ensembles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    weights: Mapped[list] = mapped_column(JSON, nullable=False)
    iou_threshold: Mapped[float] = mapped_column(nullable=False, default=0.55)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class ReviewRecord(Base):
    __tablename__ = "annotation_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")  # pending | approved | changes_requested
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False, default="Lead Reviewer")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class AnnotationReviewDecision(Base):
    __tablename__ = "annotation_review_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    annotation_revision: Mapped[str] = mapped_column(String(66), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class AnnotationReviewAssignment(Base):
    __tablename__ = "annotation_review_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    base_revision: Mapped[str] = mapped_column(String(66), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="assigned")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class AnnotationReviewSubmission(Base):
    __tablename__ = "annotation_review_submissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    assignment_id: Mapped[str] = mapped_column(String(36), ForeignKey("annotation_review_assignments.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    annotation_revision: Mapped[str] = mapped_column(String(66), nullable=False)
    annotations: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class AnnotationAdjudication(Base):
    __tablename__ = "annotation_adjudications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    chosen_submission_id: Mapped[str] = mapped_column(String(36), ForeignKey("annotation_review_submissions.id", ondelete="SET NULL"), nullable=True)
    annotation_revision: Mapped[str] = mapped_column(String(66), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class CameraRecord(Base):
    __tablename__ = "cameras"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    rtsp_url: Mapped[str] = mapped_column(String(512), nullable=False)
    username_enc: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    password_enc: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_snapshot_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)


class HyperparameterStudy(Base):
    __tablename__ = "hyperparameter_studies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    search_space: Mapped[dict] = mapped_column(JSON, nullable=False)
    n_trials: Mapped[int] = mapped_column(nullable=False, default=10)
    maximize_metric: Mapped[str] = mapped_column(String(100), nullable=False, default="val/mAP50")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")  # running | completed
    backend: Mapped[str] = mapped_column(String(32), nullable=False, default="random")  # optuna | random
    best_trial_id: Mapped[Optional[int]] = mapped_column(nullable=True)
    best_params: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    best_value: Mapped[Optional[float]] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class HyperparameterTrial(Base):
    __tablename__ = "hyperparameter_trials"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    study_id: Mapped[str] = mapped_column(String(36), ForeignKey("hyperparameter_studies.id", ondelete="CASCADE"), nullable=False, index=True)
    trial_id: Mapped[int] = mapped_column(nullable=False)
    params: Mapped[dict] = mapped_column(JSON, nullable=False)
    value: Mapped[float] = mapped_column(nullable=False)
    epoch: Mapped[int] = mapped_column(nullable=False, default=10)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    training_run_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("training_runs.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)






