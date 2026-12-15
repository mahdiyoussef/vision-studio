from datetime import datetime
from typing import Annotated, List, Optional, Any, Dict, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


LabelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
ResourceId = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]
ModelFilename = Annotated[str, StringConstraints(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.(pt|yaml|yml)$")]
UnitInterval = Annotated[float, Field(ge=0, le=1)]
Point = Annotated[list[float], Field(min_length=2, max_length=2)]


class ProjectClassCreate(InputModel):
    name: LabelName
    color: str = Field(default="#3B82F6", pattern=r"^#[a-fA-F0-9]{6}$")


class ProjectClassResponse(BaseModel):
    id: str
    project_id: str
    name: str
    color: str

    model_config = {"from_attributes": True}


class ProjectClassRename(InputModel):
    name: LabelName


class ClassRetirementRequest(InputModel):
    destination_id: str | None = Field(default=None, max_length=36)


class ClassRetirementApply(ClassRetirementRequest):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


class ClassRetirementPlan(BaseModel):
    source_id: str
    source_name: str
    destination_id: str | None
    destination_name: str | None
    annotation_count: int
    image_count: int
    revision: str


# --- v1.1 Feature Schemas ---


class LintFlagResponse(BaseModel):
    id: str
    media_id: str
    annotation_id: str
    rule: str
    severity: str
    message: str
    dismissed: bool = False
    rule_version: int = 1
    dismissal_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SimilarImagePair(BaseModel):
    first_media_id: str
    first_filename: str
    second_media_id: str
    second_filename: str
    distance: int


class LintDismissal(InputModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class LintReportResponse(BaseModel):
    project_id: str
    total_annotations_scanned: int
    total_flags: int
    flags: List[LintFlagResponse]
    similar_images: List[SimilarImagePair] = Field(default_factory=list)
    dismissed_count: int = 0


class ConfusionMatrixResponse(BaseModel):
    training_run_id: str
    evaluation_split: Literal["val", "holdout"] = "val"
    dataset_version_id: Optional[str] = None
    dataset_sha256: Optional[str] = None
    classes: List[str]
    matrix: List[List[int]]
    background_row: Optional[List[int]] = None
    background_col: Optional[List[int]] = None
    curve_classes: List[str] = Field(default_factory=list)


class PRCurvePointResponse(BaseModel):
    precision: float
    recall: float


class PRCurveResponse(BaseModel):
    training_run_id: str
    evaluation_split: Literal["val", "holdout"] = "val"
    dataset_version_id: Optional[str] = None
    dataset_sha256: Optional[str] = None
    class_name: str
    auc: float
    points: List[PRCurvePointResponse]


class ImportDatasetReportResponse(BaseModel):
    format: str
    imported_images: int
    imported_annotations: int
    classes_created: List[str]
    errors: List[str] = Field(default_factory=list)


class SahiConfigModel(InputModel):
    slice_height: int = Field(default=640, ge=128, le=4096)
    slice_width: int = Field(default=640, ge=128, le=4096)
    overlap_height_ratio: float = Field(default=0.2, ge=0, le=0.5)
    overlap_width_ratio: float = Field(default=0.2, ge=0, le=0.5)
    iou_threshold: UnitInterval = 0.5


class SlicedInferenceRequest(InputModel):
    media_id: str
    model_version_id: Optional[str] = None
    confidence_threshold: float = 0.25
    sahi: SahiConfigModel = Field(default_factory=SahiConfigModel)


class BatchAugSample(BaseModel):
    media_id: str
    filename: str
    before_url: str
    after_url: str
    original_boxes: int
    surviving_boxes: int
    survival_rate: float


class BatchAugmentationPreviewResponse(BaseModel):
    recipe_id: str
    total_samples: int
    overall_survival_rate: float
    samples: List[BatchAugSample]


class ReproducibilitySnapshotResponse(BaseModel):
    training_run_id: str
    snapshot_data: Dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}

# --- v1.1 Feature Schemas ---


ProjectRecipe = Literal["inspection", "detection", "segmentation", "aerial", "medical"]
RECIPE_TASKS = {
    "inspection": "detection", "detection": "detection", "segmentation": "segmentation", "aerial": "detection", "medical": "segmentation",
}


class ProjectCreate(InputModel):
    name: ProjectName
    task_type: Literal["detection", "segmentation", "classification", "pose", "obb"]
    recipe_id: ProjectRecipe | None = None
    description: Optional[str] = Field(default=None, max_length=10000)
    classes: List[ProjectClassCreate] = Field(min_length=1, max_length=1000)

    @field_validator("classes")
    @classmethod
    def unique_labels(cls, labels):
        if len({label.name.casefold() for label in labels}) != len(labels):
            raise ValueError("Provide unique label names.")
        return labels


class ProjectUpdate(InputModel):
    name: ProjectName | None = None
    description: Optional[str] = Field(default=None, max_length=10000)
    classes: Optional[List[ProjectClassCreate]] = Field(default=None, max_length=1000)
    force: bool = False


class ProjectResponse(BaseModel):
    id: str
    user_id: str
    name: str
    task_type: str
    recipe_id: ProjectRecipe | None = None
    description: Optional[str] = None
    classes: List[ProjectClassResponse] = []
    media_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class AnnotationCreate(InputModel):
    project_class_id: ResourceId
    annotation_type: Literal["box", "polygon", "point", "line", "polyline", "circle"] = "box"
    coordinates: Dict[str, Any]
    bbox: Dict[str, float]
    area: float = Field(default=0.0, ge=0)
    is_model_generated: bool = False


class AnnotationSave(AnnotationCreate):
    id: ResourceId | None = None


class AnnotationResponse(BaseModel):
    id: str
    media_id: str
    project_class_id: str
    annotation_type: str
    coordinates: Dict[str, Any]
    bbox: Dict[str, float]
    area: float
    is_model_generated: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class MediaAssetResponse(BaseModel):
    id: str
    project_id: str
    filename: str
    file_path: str
    thumbnail_path: Optional[str] = None
    mime_type: str
    width: Optional[int] = None
    height: Optional[int] = None
    capture_group: Optional[str] = None
    source_lineage: Optional[Dict[str, Any]] = None
    annotation_status: str
    annotations_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class CaptureGroupUpdate(InputModel):
    capture_group: str | None = Field(default=None, max_length=100)


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class BulkUploadReport(BaseModel):
    uploaded_count: int
    skipped_count: int
    skipped_files: List[Dict[str, str]]
    media_assets: List[MediaAssetResponse]


class ExportRequest(InputModel):
    format: str = Field(..., pattern="^(coco|yolo)$")
    train_ratio: float = Field(default=0.8, ge=0.1, le=0.95)


class TransformStepSpec(BaseModel):
    name: str  # e.g., "HorizontalFlip", "RandomBrightnessContrast", "RandomRotate90", "Blur", "CLAHE"
    params: Dict[str, Any] = Field(default_factory=dict)


class InputTransformSpec(InputModel):
    name: LabelName
    params: Dict[str, Any] = Field(default_factory=dict, max_length=16)


class AugmentationRecipeCreate(InputModel):
    name: LabelName
    pipeline_spec: List[InputTransformSpec] = Field(min_length=1, max_length=64)


class AugmentationRecipeResponse(BaseModel):
    id: str
    project_id: str
    name: str
    version: int
    pipeline_spec: List[TransformStepSpec]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class AugmentationPreviewRequest(InputModel):
    media_id: Optional[str] = None
    pipeline_spec: List[InputTransformSpec] = Field(max_length=64)
    sample_bbox: Optional[Dict[str, float]] = None  # {"x": 50, "y": 50, "w": 100, "h": 100}
    sample_polygon: Optional[List[Point]] = Field(default=None, min_length=3, max_length=512)


class TransformedAnnotation(BaseModel):
    annotation_type: str
    bbox: Dict[str, float]
    coordinates: Dict[str, Any]


class AugmentationPreviewResponse(BaseModel):
    transformed_image_base64: str
    original_image_base64: Optional[str] = None
    original_annotations: List[TransformedAnnotation] = Field(default_factory=list)
    transformed_annotations: List[TransformedAnnotation]


class TrainingMetricPoint(BaseModel):
    epoch: int
    box_loss: float = 0.0
    cls_loss: float = 0.0
    dfl_loss: float = 0.0
    map50: float = 0.0
    map50_95: float = 0.0
    precision: float = 0.0
    recall: float = 0.0


class TrainingRunCreate(InputModel):
    name: LabelName
    model_variant: ModelFilename = "yolov8n.pt"
    augmentation_recipe_id: ResourceId | None = None
    dataset_version_id: ResourceId | None = None
    config_yaml: str = Field(min_length=5, max_length=16384)
    demo_mode: bool = False


class TrainingRunResponse(BaseModel):
    id: str
    project_id: str
    augmentation_recipe_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    name: str
    model_variant: str
    status: str
    config_yaml: str
    execution_mode: Literal["unknown", "real", "demo"] = "unknown"
    attempt: int = 0
    metrics_history: List[Dict[str, Any]] = Field(default_factory=list)
    checkpoint_path: Optional[str] = None
    error_message: Optional[str] = None
    device: Optional[str] = None
    best_metric: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class TrainingRunCancelResponse(BaseModel):
    id: str
    status: str
    message: str


class TrainingJobEnvelope(BaseModel):
    protocol_version: Literal[1] = 1
    job: TrainingRunResponse


class TrainingJobListEnvelope(BaseModel):
    protocol_version: Literal[1] = 1
    jobs: List[TrainingRunResponse]


class TrainingJobEventBatch(BaseModel):
    protocol_version: Literal[1] = 1
    snapshot: Dict[str, Any]
    events: List[Dict[str, Any]]
    next_cursor: int


class TrainingJobCancelEnvelope(BaseModel):
    protocol_version: Literal[1] = 1
    job: TrainingRunCancelResponse


# --- Dataset versions ---


class DatasetVersionCreate(InputModel):
    description: Optional[str] = Field(default=None, max_length=10000)
    train_ratio: float = Field(default=0.8, ge=0.1, le=0.95)
    holdout_ratio: float = Field(default=0.0, ge=0, le=0.5)

    @model_validator(mode="after")
    def ratios_leave_validation_split(self):
        if self.train_ratio + self.holdout_ratio >= 1:
            raise ValueError("Training and holdout ratios must leave a non-empty validation split.")
        return self


class DatasetVersionResponse(BaseModel):
    id: str
    project_id: str
    version: int
    description: Optional[str] = None
    sha256: str
    image_count: int
    annotation_count: int
    train_ratio: float
    holdout_ratio: float
    created_at: datetime

    model_config = {"from_attributes": True}


class DatasetSliceCreate(InputModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    split: Literal["train", "val", "holdout"] | None = None
    capture_group: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    class_names: List[str] = Field(default_factory=list, max_length=100)
    object_size: Literal["small", "medium", "large"] | None = None


class DatasetSliceResponse(BaseModel):
    id: str
    project_id: str
    dataset_version_id: str
    name: str
    filters: Dict[str, Any]
    media_ids: List[str]
    sha256: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---


class ModelVersionCreate(InputModel):
    training_run_id: ResourceId
    notes: Optional[str] = Field(default=None, max_length=10000)


class ModelVersionResponse(BaseModel):
    id: str
    project_id: str
    training_run_id: str
    version: int
    stage: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class ModelStageUpdate(InputModel):
    stage: Optional[str] = Field(max_length=50)  # Stage transitions are checked by the registry.


class RunCompareResponse(BaseModel):
    runs: List[Dict[str, Any]]
    param_keys: List[str]
    metric_keys: List[str]


# --- Auto-label ---


class AutoLabelRequest(InputModel):
    model_variant: ModelFilename = "yolov8n.pt"
    confidence: float = Field(default=0.35, ge=0.05, le=0.95)
    target_class_id: Optional[str] = None


class SmartMaskRequest(InputModel):
    media_id: ResourceId
    click_x: float = Field(ge=0)
    click_y: float = Field(ge=0)
    target_class_id: ResourceId
    box_size: float = Field(default=120.0, ge=20.0, le=1000.0)


# --- Inference ---


class InferenceDetection(BaseModel):
    bbox: Dict[str, float]
    confidence: UnitInterval
    class_id: str
    class_name: str


class InferenceImageResponse(BaseModel):
    detections: List[InferenceDetection]
    latency_ms: float
    model_version_id: Optional[str] = None
    execution_mode: Literal["real", "demo"] = "real"
    labeling_receipt: Optional[str] = None


class InferenceLabelRequest(InputModel):
    detections: list[InferenceDetection] = Field(max_length=3000)
    confidence: float = Field(default=0.5, ge=0, le=1)
    receipt: str = Field(min_length=1, max_length=128)


class ApiKeyCreate(InputModel):
    name: LabelName


class ApiKeyResponse(BaseModel):
    id: str
    name: str
    prefix: str
    raw_key: Optional[str] = None  # only returned on creation
    created_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class InferenceUsagePoint(BaseModel):
    date: str
    requests: int
    avg_latency_ms: float
    avg_detections: float


class InferenceUsageResponse(BaseModel):
    total_requests: int
    p95_latency_ms: float
    avg_confidence: float
    points: List[InferenceUsagePoint]


# --- Health ---


class HealthFlag(BaseModel):
    kind: str  # imbalance | duplicate | tiny_box | leakage
    severity: str  # info | warning | critical
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)


class DatasetHealthResponse(BaseModel):
    class_distribution: Dict[str, int]
    imbalance_ratio: float
    bbox_stats: Dict[str, Any]
    heatmap: List[List[int]]  # 20x20 binned bbox-center counts
    flags: List[HealthFlag]
    image_count: int
    annotation_count: int


# --- Export / benchmark ---


class ExportRequestModel(InputModel):
    formats: List[str] = Field(default_factory=lambda: ["onnx"], min_length=1, max_length=8)


class ExportRecordResponse(BaseModel):
    format: str
    path: Optional[str] = None
    size_mb: float = 0.0
    status: str = "ready"


class BenchmarkRunRequest(InputModel):
    formats: List[str] = Field(default_factory=lambda: ["onnx"], min_length=1, max_length=8)
    model_version_id: ResourceId | None = None
    evaluation_split: Literal["val", "holdout"] = "val"


class BenchmarkResultResponse(BaseModel):
    id: str
    project_id: str
    model_version_id: Optional[str] = None
    training_run_id: Optional[str] = None
    format: str
    map50: float
    map50_95: float
    latency_ms: float
    size_mb: float
    device: str
    created_at: datetime
    measurement_status: Literal["measured", "unverified"] = "unverified"
    validation_images: Optional[int] = None
    evaluation_images: Optional[int] = None
    evaluation_split: Literal["val", "holdout"] = "val"
    dataset_version_id: Optional[str] = None
    dataset_sha256: Optional[str] = None
    runtime: Optional[str] = None

    model_config = {"from_attributes": True}


class EvaluationImageErrors(BaseModel):
    image_id: int
    media_id: Optional[str] = None
    filename: str
    false_positives: dict[str, int]
    misses: dict[str, int]


class EvaluationErrorsResponse(BaseModel):
    images: List[EvaluationImageErrors]
    confidence_threshold: float
    iou_threshold: float
    evaluation_split: Literal["val", "holdout"] = "val"
    dataset_version_id: Optional[str] = None
    dataset_sha256: Optional[str] = None


class ModelStageChangeResponse(BaseModel):
    model_id: str
    replaced_model_id: Optional[str]
    evaluation_id: Optional[str]
    release_evidence: Optional[Dict[str, Any]] = None
    from_stage: Optional[str]
    to_stage: Optional[str]
    action: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ModelCardResponse(BaseModel):
    model: ModelVersionResponse
    run_name: str
    dataset_sha256: Optional[str] = None
    checkpoint_sha256: Optional[str] = None
    artifact_sha256: Optional[str] = None
    evaluation: Optional[BenchmarkResultResponse] = None
    history: List[ModelStageChangeResponse]
    rollback_model_id: Optional[str] = None


class ReleasePolicy(InputModel):
    min_map50: UnitInterval | None = None
    min_map50_95: UnitInterval | None = None
    max_latency_ms: float | None = Field(default=None, gt=0)
    max_size_mb: float | None = Field(default=None, gt=0)


# --- v1.1 Feature Schemas ---


# --- v1.1 Feature Schemas ---


# --- Model Ensemble & Review Schemas ---

class EnsembleCreate(InputModel):
    name: LabelName
    model_version_ids: List[ResourceId] = Field(min_length=2, max_length=20)
    weights: Optional[List[Annotated[float, Field(gt=0)]]] = Field(default=None, max_length=20)
    iou_threshold: UnitInterval = 0.55


class EnsembleResponse(BaseModel):
    id: str
    project_id: str
    name: str
    model_version_ids: List[str]
    weights: List[float]
    iou_threshold: float
    created_at: datetime

    model_config = {"from_attributes": True}


class ReviewSubmitRequest(InputModel):
    notes: Optional[str] = None
    reviewer_name: str = "Lead Reviewer"


class ReviewStatusUpdateRequest(InputModel):
    status: str = Field(..., pattern="^(approved|changes_requested|pending)$")
    notes: Optional[str] = Field(default=None, max_length=4000)
    reviewer_name: LabelName = "Lead Reviewer"


class ReviewResponse(BaseModel):
    id: str
    project_id: str
    media_id: str
    status: str
    notes: Optional[str] = None
    reviewer_name: str
    created_at: datetime
    updated_at: datetime
    needs_review: bool = True

    model_config = {"from_attributes": True}


class ReviewDecisionResponse(BaseModel):
    id: str
    status: str
    notes: Optional[str] = None
    reviewer_name: str
    annotation_revision: str
    created_at: datetime

    model_config = {"from_attributes": True}


# --- SAM, Explainability, Video Tracking, RTSP Camera, Edge Export & HP Search Schemas ---

class SamPredictRequest(InputModel):
    points: List[Point] = Field(default_factory=list, max_length=256)
    labels: List[Literal[0, 1]] = Field(default_factory=list, max_length=256)
    box_hint: Optional[List[float]] = Field(default=None, min_length=4, max_length=4)
    tolerance: float = Field(default=1.5, ge=0, le=100)

    @model_validator(mode="after")
    def pair_prompts(self):
        if len(self.points) != len(self.labels):
            raise ValueError("Provide one prompt label per point.")
        return self


class SamPredictResponse(BaseModel):
    polygons: List[List[List[float]]]
    scores: List[float]
    mask_rle: Optional[str] = None
    area: float
    bbox: Dict[str, float]
    adapter: str = "grabcut-fallback"
    model_id: str = "grabcut-v1"
    checkpoint_sha256: Optional[str] = None
    prompt: Dict[str, Any] = Field(default_factory=dict)


class ExplainRequest(InputModel):
    image_id: Optional[str] = None
    target_class: Optional[str] = None
    layer: Optional[str] = None


class ExplainResponse(BaseModel):
    cam_type: str
    target_layer: str
    target_class: str
    image_width: int
    image_height: int
    base64_overlay: str
    heatmap_url: str


class VideoPropagateRequest(InputModel):
    start_frame: int = Field(default=0, ge=0)
    end_frame: int = Field(default=5, ge=0)
    annotation_ids: List[ResourceId] = Field(default_factory=list, max_length=3000)
    tracker: str = Field(default="csrt", min_length=1, max_length=32)

    @model_validator(mode="after")
    def bounded_range(self):
        if not 0 <= self.end_frame - self.start_frame <= 1000:
            raise ValueError("Choose an ordered frame range of at most 1000 frames.")
        return self


class VideoPropagateResponse(BaseModel):
    task_id: str
    propagated_count: int
    annotations: List[Dict[str, Any]]


class CameraCreate(InputModel):
    name: LabelName
    rtsp_url: str = Field(min_length=5, max_length=2048)
    username: Optional[str] = Field(default=None, max_length=256)
    password: Optional[str] = Field(default=None, max_length=1024)


class CameraResponse(BaseModel):
    id: str
    project_id: str
    name: str
    rtsp_url: str
    has_credentials: bool = False
    last_snapshot_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CameraSnapshotResponse(BaseModel):
    camera_id: str
    media_id: str
    snapshot_path: str
    width: int
    height: int


class EdgePresetResponse(BaseModel):
    preset_id: str
    target_name: str
    format: str
    device: str
    runtime: str
    package: str


class EdgeExportRequest(InputModel):
    target_preset: str = "jetson_orin"


class EdgeExportResponse(BaseModel):
    model_id: str
    preset_id: str
    target_name: str
    format: str
    readme_md: str
    infer_script_py: str
    config: Dict[str, Any]
    bundle_status: str


class HPSearchCreate(InputModel):
    search_space: Dict[str, Any] = Field(max_length=32)
    n_trials: int = Field(default=10, ge=1, le=1000)
    maximize_metric: str = Field(default="val/mAP50", min_length=1, max_length=100)


class HPSearchResponse(BaseModel):
    search_id: str
    project_id: str
    status: str
    completed_trials: int
    total_trials: int
    maximize_metric: str
    best_params: Optional[Dict[str, Any]] = None
    best_value: Optional[float] = None
    trials: List[Dict[str, Any]] = Field(default_factory=list)
    backend: str = "random"


# --- F11: Synthetic Data Generator Schemas ---

class SyntheticBatchCreate(InputModel):
    count: int = Field(default=5, ge=1, le=100)
    bg_asset_ids: Optional[List[ResourceId]] = Field(default=None, max_length=100)
    fg_asset_ids: Optional[List[ResourceId]] = Field(default=None, max_length=100)


class SyntheticBatchResponse(BaseModel):
    batch_id: str
    count: int
    samples: List[Dict[str, Any]]


# --- F12: IAA Agreement Schemas ---

class IAAReportRequest(InputModel):
    annotator_a: str = "annotator_1"
    annotator_b: str = "annotator_2"
    iou_threshold: UnitInterval = 0.5


class IAAReportResponse(BaseModel):
    project_id: str
    cohens_kappa: float
    mean_box_iou: float
    match_rate: float
    total_comparisons: int
    most_contested: List[Dict[str, Any]] = Field(default_factory=list)


class ReviewAssignmentCreate(InputModel):
    media_id: ResourceId
    reviewer_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ReviewAssignmentResponse(BaseModel):
    id: str
    project_id: str
    media_id: str
    reviewer_name: str
    base_revision: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ReviewSubmissionCreate(InputModel):
    annotations: List[Dict[str, Any]] = Field(max_length=3000)
    annotation_revision: str = Field(min_length=1, max_length=66)


class ReviewSubmissionResponse(BaseModel):
    id: str
    assignment_id: str
    project_id: str
    media_id: str
    reviewer_name: str
    annotation_revision: str
    annotations: List[Dict[str, Any]]
    created_at: datetime

    model_config = {"from_attributes": True}


class ReviewAdjudicationCreate(InputModel):
    reviewer_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    chosen_submission_id: ResourceId
    annotation_revision: str = Field(min_length=1, max_length=66)
    notes: str | None = Field(default=None, max_length=4000)


# --- F13: Model Distillation Schemas ---

class DistillationCreate(InputModel):
    teacher_model_id: ResourceId
    student_variant: ModelFilename = "yolov8n.pt"
    epochs: int = Field(default=50, ge=1, le=10000)
    temperature: float = Field(default=2.5, gt=0, le=100)
    alpha: UnitInterval = 0.6


class DistillationResponse(BaseModel):
    distillation_id: str
    project_id: str
    teacher_model_id: str
    student_variant: str
    epochs: int
    temperature: float
    alpha: float
    status: str


# --- F18: Plugin Adapter Schemas ---

class PluginInfoResponse(BaseModel):
    plugin_name: str
    plugin_class: str
    status: str


# --- F20: Semantic Search & Clustering Schemas ---

class SemanticSearchRequest(InputModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
    top_k: int = Field(default=5, ge=1, le=100)


class SemanticSearchResponse(BaseModel):
    query: str
    total_results: int
    results: List[Dict[str, Any]]


class ClusterListResponse(BaseModel):
    project_id: str
    clusters: List[Dict[str, Any]]


