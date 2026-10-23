from datetime import datetime, timezone
import uuid
from typing import List, Optional
from sqlalchemy import String, DateTime, ForeignKey, Text, UniqueConstraint, JSON, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from services.api.database import Base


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
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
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
    annotation_status: Mapped[str] = mapped_column(String(50), nullable=False, default="unannotated")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="media_assets", lazy="selectin")
    annotations: Mapped[List["Annotation"]] = relationship("Annotation", back_populates="media_asset", cascade="all, delete-orphan", lazy="selectin")


class Annotation(Base):
    __tablename__ = "annotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    media_id: Mapped[str] = mapped_column(String(36), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False)
    project_class_id: Mapped[str] = mapped_column(String(36), ForeignKey("project_classes.id", ondelete="CASCADE"), nullable=False)
    annotation_type: Mapped[str] = mapped_column(String(50), nullable=False, default="box")  # "box" | "polygon"
    coordinates: Mapped[dict] = mapped_column(JSON, nullable=False)  # JSON points list or box dict
    bbox: Mapped[dict] = mapped_column(JSON, nullable=False)  # {"x": float, "y": float, "w": float, "h": float}
    area: Mapped[float] = mapped_column(nullable=False, default=0.0)
    is_model_generated: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    media_asset: Mapped["MediaAsset"] = relationship("MediaAsset", back_populates="annotations", lazy="selectin")
    project_class: Mapped["ProjectClass"] = relationship("ProjectClass", back_populates="annotations", lazy="selectin")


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
    metrics_history: Mapped[list] = mapped_column(JSON, nullable=False, default=list)  # list of epoch metric dicts
    checkpoint_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, default=None)
    best_metric: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    project: Mapped["Project"] = relationship("Project", lazy="selectin")
    augmentation_recipe: Mapped[Optional["AugmentationRecipe"]] = relationship("AugmentationRecipe", lazy="selectin")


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






