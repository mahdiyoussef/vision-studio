from datetime import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field


class ProjectClassCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#3B82F6", max_length=30)


class ProjectClassResponse(BaseModel):
    id: str
    project_id: str
    name: str
    color: str

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---


class LintFlagResponse(BaseModel):
    id: str
    media_id: str
    annotation_id: str
    rule: str
    severity: str
    message: str
    dismissed: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class LintReportResponse(BaseModel):
    project_id: str
    total_annotations_scanned: int
    total_flags: int
    flags: List[LintFlagResponse]


class ConfusionMatrixResponse(BaseModel):
    training_run_id: str
    classes: List[str]
    matrix: List[List[int]]
    background_row: Optional[List[int]] = None
    background_col: Optional[List[int]] = None


class PRCurvePointResponse(BaseModel):
    precision: float
    recall: float


class PRCurveResponse(BaseModel):
    training_run_id: str
    class_name: str
    auc: float
    points: List[PRCurvePointResponse]


class ImportDatasetReportResponse(BaseModel):
    format: str
    imported_images: int
    imported_annotations: int
    classes_created: List[str]
    errors: List[str] = Field(default_factory=list)


class SahiConfigModel(BaseModel):
    slice_height: int = 640
    slice_width: int = 640
    overlap_height_ratio: float = 0.2
    overlap_width_ratio: float = 0.2
    iou_threshold: float = 0.5


class SlicedInferenceRequest(BaseModel):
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


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    task_type: str = Field(..., min_length=1, max_length=50)
    description: Optional[str] = None
    classes: List[ProjectClassCreate] = Field(..., min_length=1)


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = None
    classes: Optional[List[ProjectClassCreate]] = None
    force: bool = False


class ProjectResponse(BaseModel):
    id: str
    user_id: str
    name: str
    task_type: str
    description: Optional[str] = None
    classes: List[ProjectClassResponse] = []
    media_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class AnnotationCreate(BaseModel):
    project_class_id: str
    annotation_type: str = Field(default="box")  # "box" | "polygon"
    coordinates: Dict[str, Any]
    bbox: Dict[str, float]
    area: float = 0.0
    is_model_generated: bool = False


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
    annotation_status: str
    annotations_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---

# --- v1.1 Feature Schemas ---


class BulkUploadReport(BaseModel):
    uploaded_count: int
    skipped_count: int
    skipped_files: List[Dict[str, str]]
    media_assets: List[MediaAssetResponse]


class ExportRequest(BaseModel):
    format: str = Field(..., pattern="^(coco|yolo)$")
    train_ratio: float = Field(default=0.8, ge=0.1, le=0.95)


class TransformStepSpec(BaseModel):
    name: str  # e.g., "HorizontalFlip", "RandomBrightnessContrast", "RandomRotate90", "Blur", "CLAHE"
    params: Dict[str, Any] = Field(default_factory=dict)


class AugmentationRecipeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    pipeline_spec: List[TransformStepSpec] = Field(..., min_length=1)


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


class AugmentationPreviewRequest(BaseModel):
    media_id: Optional[str] = None
    pipeline_spec: List[TransformStepSpec]
    sample_bbox: Optional[Dict[str, float]] = None  # {"x": 50, "y": 50, "w": 100, "h": 100}
    sample_polygon: Optional[List[List[float]]] = None  # [[x1,y1], [x2,y2], ...]


class TransformedAnnotation(BaseModel):
    annotation_type: str
    bbox: Dict[str, float]
    coordinates: Dict[str, Any]


class AugmentationPreviewResponse(BaseModel):
    transformed_image_base64: str
    original_image_base64: Optional[str] = None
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


class TrainingRunCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    model_variant: str = Field(default="yolov8n.pt")
    augmentation_recipe_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    config_yaml: str = Field(..., min_length=5)


class TrainingRunResponse(BaseModel):
    id: str
    project_id: str
    augmentation_recipe_id: Optional[str] = None
    dataset_version_id: Optional[str] = None
    name: str
    model_variant: str
    status: str
    config_yaml: str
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


# --- Dataset versions ---


class DatasetVersionCreate(BaseModel):
    description: Optional[str] = None
    train_ratio: float = Field(default=0.8, ge=0.1, le=0.95)


class DatasetVersionResponse(BaseModel):
    id: str
    project_id: str
    version: int
    description: Optional[str] = None
    sha256: str
    image_count: int
    annotation_count: int
    train_ratio: float
    created_at: datetime

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---


class ModelVersionCreate(BaseModel):
    training_run_id: str = Field(...)
    notes: Optional[str] = None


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


class ModelStageUpdate(BaseModel):
    stage: Optional[str] = Field(default=None)  # None | Staging | Production | Archived


class RunCompareResponse(BaseModel):
    runs: List[Dict[str, Any]]
    param_keys: List[str]
    metric_keys: List[str]


# --- Auto-label ---


class AutoLabelRequest(BaseModel):
    model_variant: str = Field(default="yolov8n.pt")
    confidence: float = Field(default=0.35, ge=0.05, le=0.95)
    target_class_id: Optional[str] = None


class SmartMaskRequest(BaseModel):
    media_id: str
    click_x: float
    click_y: float
    target_class_id: str
    box_size: float = Field(default=120.0, ge=20.0, le=1000.0)


# --- Inference ---


class InferenceDetection(BaseModel):
    bbox: Dict[str, float]
    confidence: float
    class_id: str
    class_name: str


class InferenceImageResponse(BaseModel):
    detections: List[InferenceDetection]
    latency_ms: float
    model_version_id: Optional[str] = None


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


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


class ExportRequestModel(BaseModel):
    formats: List[str] = Field(default_factory=lambda: ["onnx"])


class ExportRecordResponse(BaseModel):
    format: str
    path: Optional[str] = None
    size_mb: float = 0.0
    status: str = "ready"


class BenchmarkRunRequest(BaseModel):
    formats: List[str] = Field(default_factory=lambda: ["onnx"])
    model_version_id: Optional[str] = None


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

    model_config = {"from_attributes": True}


# --- v1.1 Feature Schemas ---


# --- v1.1 Feature Schemas ---


# --- Model Ensemble & Review Schemas ---

class EnsembleCreate(BaseModel):
    name: str = Field(..., min_length=1)
    model_version_ids: List[str] = Field(..., min_length=2)
    weights: Optional[List[float]] = None
    iou_threshold: float = 0.55


class EnsembleResponse(BaseModel):
    id: str
    project_id: str
    name: str
    model_version_ids: List[str]
    weights: List[float]
    iou_threshold: float
    created_at: datetime

    model_config = {"from_attributes": True}


class ReviewSubmitRequest(BaseModel):
    notes: Optional[str] = None
    reviewer_name: str = "Lead Reviewer"


class ReviewStatusUpdateRequest(BaseModel):
    status: str = Field(..., pattern="^(approved|changes_requested|pending)$")
    notes: Optional[str] = None


class ReviewResponse(BaseModel):
    id: str
    project_id: str
    media_id: str
    status: str
    notes: Optional[str] = None
    reviewer_name: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- SAM, Explainability, Video Tracking, RTSP Camera, Edge Export & HP Search Schemas ---

class SamPredictRequest(BaseModel):
    points: List[List[float]] = Field(default_factory=list)
    labels: List[int] = Field(default_factory=list)
    box_hint: Optional[List[float]] = None
    tolerance: float = 1.5


class SamPredictResponse(BaseModel):
    polygons: List[List[List[float]]]
    scores: List[float]
    mask_rle: Optional[str] = None
    area: float
    bbox: Dict[str, float]


class ExplainRequest(BaseModel):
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


class VideoPropagateRequest(BaseModel):
    start_frame: int = 0
    end_frame: int = 5
    annotation_ids: List[str] = Field(default_factory=list)
    tracker: str = "csrt"


class VideoPropagateResponse(BaseModel):
    task_id: str
    propagated_count: int
    annotations: List[Dict[str, Any]]


class CameraCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    rtsp_url: str = Field(..., min_length=5)
    username: Optional[str] = None
    password: Optional[str] = None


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


class EdgeExportRequest(BaseModel):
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


class HPSearchCreate(BaseModel):
    search_space: Dict[str, Any]
    n_trials: int = 10
    maximize_metric: str = "val/mAP50"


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


# --- F11: Synthetic Data Generator Schemas ---

class SyntheticBatchCreate(BaseModel):
    count: int = 5
    bg_asset_ids: Optional[List[str]] = None
    fg_asset_ids: Optional[List[str]] = None


class SyntheticBatchResponse(BaseModel):
    batch_id: str
    count: int
    samples: List[Dict[str, Any]]


# --- F12: IAA Agreement Schemas ---

class IAAReportRequest(BaseModel):
    annotator_a: str = "annotator_1"
    annotator_b: str = "annotator_2"
    iou_threshold: float = 0.5


class IAAReportResponse(BaseModel):
    project_id: str
    cohens_kappa: float
    mean_box_iou: float
    match_rate: float
    total_comparisons: int
    most_contested: List[Dict[str, Any]] = Field(default_factory=list)


# --- F13: Model Distillation Schemas ---

class DistillationCreate(BaseModel):
    teacher_model_id: str
    student_variant: str = "yolov8n.pt"
    epochs: int = 50
    temperature: float = 2.5
    alpha: float = 0.6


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

class SemanticSearchRequest(BaseModel):
    query: str
    top_k: int = 5


class SemanticSearchResponse(BaseModel):
    query: str
    total_results: int
    results: List[Dict[str, Any]]


class ClusterListResponse(BaseModel):
    project_id: str
    clusters: List[Dict[str, Any]]


