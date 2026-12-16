import { apiJson as req } from '@/services/apiClient';

export interface PluginInfo {
  plugin_name: string;
  plugin_class: string;
  status: string;
}

export const listPlugins = () => req<PluginInfo[]>(`/plugins`);
export { type DatasetVersion, fetchDatasetVersions, createDatasetVersion, type DatasetSlice, type DatasetSliceMembership, createDatasetSlice, fetchDatasetSlices, fetchDatasetSliceMembership, type HealthResponse, fetchHealth, type DatasetDiffResponse, diffDatasetVersions, type SyntheticBatchResult, generateSyntheticBatch } from '@/features/datasets/api/datasetSnapshotsApi';
export { fetchTrainingPresets, fetchReproducibilitySnapshot, reRunFromSnapshot, type HPSearchData, startHPSearch, fetchHPSearchStatus } from '@/features/training/api/trainingApi';
export { type ModelVersion, fetchModels, registerModel, updateModelStage, type ReleasePolicy, fetchReleasePolicy, saveReleasePolicy, type ModelCard, fetchModelCard, rollbackModel, type EnsembleModel, createEnsemble, listEnsembles, type DistillationResult, startDistillationRun } from '@/features/mlops/api/modelRegistryApi';
export { type RunCompare, compareRuns, fetchModelUsage, type BenchmarkResult, runBenchmark, fetchBenchmarks, type ConfusionMatrixData, fetchConfusionMatrix, fetchPRCurve, type PredictionErrors, fetchPredictionErrors, type ExplainResponse, explainModelPrediction } from '@/features/mlops/api/modelEvaluationApi';
export { runExports, type EdgePreset, type EdgeExportBundle, fetchEdgePresets, exportEdgePreset } from '@/features/mlops/api/modelExportApi';
export { autoLabelPreview, autoLabelApply, smartMask, type LintFlag, type LintReport, runLinter, dismissLintFlag, importExternalAnnotations, type AnnotationImportCategory, type AnnotationImportShape, type AnnotationImportPreview, previewExternalAnnotations, applyExternalAnnotations, type SamPredictResponse, predictSam, type VideoPropagateResponse, propagateVideoAnnotations, type IAAReportResult, fetchIAAReport } from '@/features/labeling/api/annotationToolsApi';
export { type ReviewStatus, type ReviewData, type ReviewDecision, type ReviewQueueItem, submitMediaReview, fetchMediaReview, fetchMediaReviewHistory, fetchReviewQueue, type ReviewSubmission, createReviewAssignment, fetchReviewSubmissions, submitReviewAssignment, adjudicateReviewSubmission } from '@/features/labeling/api/reviewApi';
export { type Detection, type InferenceResult, inferStoredMedia, inferUpload, sendToLabeling, createApiKey, inferStoredMediaSliced } from '@/features/inference/api/predictionApi';
export { type CameraModel, listCameras, createCamera, grabCameraSnapshot } from '@/features/inference/api/camerasApi';
export { type SemanticSearchResult, searchSemanticImages, type ClusterListResult, listImageClusters } from '@/features/inference/api/semanticSearchApi';
export { type BatchAugmentationReport, batchPreviewAugmentation } from '@/features/augmentation/api/augmentationApi';
