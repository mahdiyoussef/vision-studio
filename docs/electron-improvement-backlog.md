# Vision Studio workflow improvement backlog

This backlog prioritizes improvements to the Electron desktop app and Python API while preserving the Rust desktop migration and keeping the separate web and edge platforms distinct. **Status notes identify work implemented and verified so far; items without a status remain proposals.** The current shipped and partially verified baseline is recorded in the [Electron feature backlog](electron-feature-backlog.md); the broader vision is in the [computer-vision OS roadmap](computer-vision-os-roadmap.md).

Ranks combine user impact, severity, dependency order, and implementation effort. **P0** closes the trustworthy image-to-model release path; **P1** expands data, annotation, and GeoAI quality; **P2** extends deployment, monitoring, and platform parity. Items identified as hypotheses include the shortest check to verify them.

**Acceptance rule:** All UI-facing items must be operable keyboard-only, preserve sensible focus, and be covered by renderer/component tests plus a packaged Electron test for their primary workflow. CVAT and LabelMe acceptance must exercise their keyboard workflows, not only file or API conversion. Backend-only items require focused API or service tests.

## P0 — Make the measured model path releasable

1. **Fix · P0 — Package and verify real ML execution.**
   **Problem and evidence:** The desktop bundle includes the core API and demo execution, not PyTorch, Ultralytics, or ONNX Runtime. Real CPU acceptance runs against the development backend, while Windows/macOS release checks remain open in the [desktop packaging guide](electron-desktop-install.md) and [CPU round-trip test](../services/api/tests/test_real_cpu_round_trip.py).
   **Proposed change:** Ship a clearly named ML-enabled build or supported runtime setup for each advertised OS; keep the demo-only build distinct. Depends on existing packaging and runtime diagnostics.
   **Acceptance:** On each supported OS, a clean install completes real CPU training, ONNX evaluation, and promotion. Missing runtimes give actionable errors; restart preserves projects and jobs. Verify with packaged desktop and CPU API tests.
   **Effort:** L — platform-specific ML packaging, signing, and installer behavior.
   **Status — Partial:** The opt-in ML build profile, dependency preflight, and artifact naming are implemented; desktop unit tests pass. The sandboxed Linux x64 ML bundle passed real CPU training, restart after completion, holdout evaluation, and promotion. Signed install and supported Windows/macOS verification remain open. See the [build profile tests](../apps/desktop/tests/build-profile.test.cjs) and [desktop install guide](electron-desktop-install.md).

2. **Feature · P0 — Freeze leakage-safe splits with a reserved holdout.**
   **Problem and evidence:** Frozen datasets preserve image bytes and keep exact duplicates and capture groups together, but [frozen_dataset.py](../services/api/services/frozen_dataset.py) assigns only `train` and `val`. Reusing validation during iteration does not establish an untouched release holdout.
   **Proposed change:** Version the manifest to support train, validation, and holdout assignments; retain grouped splitting and reject holdout requests with fewer than three independent capture groups. Keep old manifests readable.
   **Acceptance:** Repeated snapshots of the same bytes, groups, and ratios have identical assignments; duplicates and declared capture groups never cross splits; training materialization omits holdout; a rejected snapshot creates no database version. Test split invariants, old-manifest reads, API recovery, migration, and UI controls.
   **Effort:** M — migration and small/imbalanced dataset policies.
   **Status — Implemented and tested:** Manifest v2, v1 compatibility, persisted holdout ratios, group-isolation checks, training exclusion, and keyboard-accessible snapshot controls are in place. Targeted backend, migration, and frontend tests pass; the frontend production build passes. See [frozen dataset tests](../services/api/tests/test_frozen_dataset.py), [snapshot API tests](../services/api/tests/test_studio_features.py), [migration tests](../services/api/tests/test_migrations.py), and [Dataset Versions tests](../apps/frontend/src/components/datasets/DatasetVersions.test.tsx).

3. **Feature · P0 — Evaluate releases on the untouched holdout.**
   **Problem and evidence:** The existing evaluator calculates ONNX detection metrics on a frozen validation split and stores artifact hashes; the real CPU test checks that path. It does not establish a separate holdout result. See [model_evaluation.py](../services/api/services/model_evaluation.py) and [test_model_evaluation.py](../services/api/tests/test_model_evaluation.py).
   **Proposed change:** Add an explicit holdout evaluation action and immutable report linked to dataset version, model, thresholds, and runtime. Depends on #2.
   **Acceptance:** A fixed fixture’s per-class precision/recall, mAP, confusion matrix, and error list match reference values; repeated scoring returns the same manifest and metrics. API tests prove training and tuning cannot read the holdout.
   **Effort:** M — task-specific metrics and small-holdout interpretation.
   **Status — Implemented and tested:** ONNX evaluation now explicitly targets validation or reserved holdout; immutable results record the split, dataset version, digest, thresholds, runtime, and metrics. Promotion requires holdout evidence when the run’s snapshot reserves one. Targeted backend tests cover deterministic repeated scores, per-class curves, confusion matrix, errors, dataset linkage, and promotion gating; the MLOps holdout action and frontend build pass verification. See [model evaluation tests](../services/api/tests/test_model_evaluation.py) and [MLOps view tests](../apps/frontend/src/views/MLOpsView.test.tsx).

4. **Feature · P0 — Gate promotion on explicit quality budgets.**
   **Problem and evidence:** Registry promotion requires measured evaluation, verifies artifact integrity, and records stage history. The [MLOps view](../apps/frontend/src/views/MLOpsView.tsx) reports benchmark values but does not present a configurable release policy across quality and deployment constraints.
   **Proposed change:** Let a project save minimum quality and maximum latency/size limits; attach the evaluated artifact hash and policy result to promotion. Depends on #3 and the existing registry gate.
   **Acceptance:** A fixture just above each limit can promote; one just below cannot. Changing the artifact after evaluation blocks promotion. Test API policy boundaries, audit history, and keyboard operation of the release dialog.
   **Effort:** M — policy scope and portable runtime measurements.
   **Status — Implemented; Linux packaged acceptance passed:** Projects can persist minimum mAP50/mAP50–95 and maximum latency/size limits; promotion validates each configured boundary against the measured evaluation, rejects modified artifacts, and records the artifact hash plus passing checks in stage history and the model card. Backend integration/migration tests and the keyboard-submittable renderer form tests pass, along with the frontend production build. A sandboxed Linux x64 packaged test saved a minimum quality limit with the keyboard, promoted a holdout-evaluated model, and verified the policy result in the model card. Packaged cross-platform and rejection checks remain open. See [model evaluation tests](../services/api/tests/test_model_evaluation.py), [migration tests](../services/api/tests/test_migrations.py), and [MLOps view tests](../apps/frontend/src/views/MLOpsView.test.tsx).

5. **Feature · P0 — Connect Rust job management to the Python ML lifecycle.**
   **Problem and evidence:** Rust is the future desktop catalog/UI, while Python owns ML execution. The [Rust backlog](product-backlog.md) still lists a durable Python-job/Rust-job-center connection as pending; Python already has restart-safe training and inference jobs.
   **Proposed change:** Add a versioned Rust-facing job client for submit, status, cancel, reconnect, and artifact references; keep execution in Python. Depends on stable dataset and evaluation manifests (#2–3).
   **Acceptance:** A keyboard user launches and cancels a real job from Rust UI; restarting either process preserves job ID, terminal state, event cursor, and artifact links. Verify with Rust integration tests and packaged end-to-end recovery.
   **Effort:** L — cross-process contracts and cutover behavior.
   **Status — Partial:** Versioned Python job submit/list/status/cancel/event-replay routes are implemented and covered by API tests. The Rust client, workspace-persistent job/event-cursor journal, and keyboard-command native job center are implemented in source; network calls run off the UI thread, reconnect replays missed events, and stale cursors restart safely. Rust client/journal and native keyboard tests are added but could not be compiled here because the Rust toolchain is unavailable. Packaged restart/reconnect verification, API catalog/project provisioning, and downloadable artifact browsing remain pending.

## P1 — Close data, annotation, and GeoAI workflow gaps

6. **Feature · P1 — Add resumable video-to-dataset intake.**
   **Problem and evidence:** Video is supported as an inference-job source, but tested media intake and frozen training are image-based; video inference tests validate decoding and sampling, not reviewed training labels. See [inference job tests](../services/api/tests/test_inference_jobs.py) and [inference jobs UI](../apps/frontend/src/components/media/InferenceJobsPanel.tsx). **Hypothesis:** There is no complete video-to-reviewed-dataset path; confirm by importing a clip, selecting frames, saving labels, and including them in a snapshot.
   **Proposed change:** Extract selected or sampled frames into normal media assets, record source clip/timecode and extraction settings in the intake receipt, and support resume.
   **Acceptance:** Interrupt/retry preserves frame IDs and timestamps without duplicates; a reviewer can open a frame at its source time; the snapshot manifest preserves clip lineage. Test API recovery and packaged keyboard flow.
   **Effort:** L — codecs, large clips, and durable storage.
   **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Video upload can be sampled into stable JPEG frame assets, previewed in a resumable import session, and reapplied in batches. Each frame stores source name/checksum, frame index, timestamp, FPS, and sampling interval; duplicate source frames reuse stable media IDs. The dataset import dialog exposes the video control and keyboard-operable interval, and timecode/source metadata is visible in the receipt. Targeted Python intake/inference tests and a renderer import test pass. See [video intake tests](../services/api/tests/test_roadmap_intake.py) and [dataset import UI tests](../apps/frontend/src/components/datasets/DatasetImportDialog.test.tsx).

7. **Feature · P1 — Make annotation interchange fidelity explicit.**
   **Problem and evidence:** COCO import has mapping previews and per-image skip/duplicate reports; LabelMe import/export supports more shapes, while COCO and YOLO omit points and lines. The [Electron backlog](electron-feature-backlog.md) documents those differences, and [COCO import tests](../services/api/tests/test_coco_import.py) cover a box/polygon round trip.
   **Proposed change:** Extend receipts with per-shape losses, stable image identity matching, and mapping preview across COCO, YOLO, LabelMe, and CVAT. Depends on versioned annotation schemas.
   **Acceptance:** Round-trip fixtures preserve supported IDs, classes, and geometry; every unsupported or lossy shape has an explicit reason. Keyboard users can map labels, review losses, and cancel without modifying saved annotations.
   **Effort:** M — format-specific geometry and identity rules. References: [LabelMe](https://github.com/wkentaro/labelme), [CVAT overview](https://docs.cvat.ai/docs/getting_started/overview/).
   **Status — Implemented; targeted checks pass, packaged desktop verification pending:** LabelMe/Pascal/CVAT imports now use a preview/apply flow that reports detected format, mapped/new labels, supported shape counts, and a stale-revision guard. Existing project labels can be chosen or skipped before import, and cancellation leaves annotations unchanged. Backend round-trip and stale-preview tests plus the renderer preview dialog test pass. Packaged keyboard mapping and apply/cancel verification remains open. See [annotation shape round-trip tests](../services/api/tests/test_annotation_shapes.py) and [annotation import dialog test](../apps/frontend/src/components/annotation/AnnotationImportDialog.test.tsx).

8. **Feature · P1 — Replace segmentation stand-ins with promptable model proposals.**
   **Problem and evidence:** The API exposes SAM prediction, but [sam_service.py](../services/api/services/sam_service.py) uses OpenCV GrabCut and fallback polygons rather than loading a SAM model; [auto_label_service.py](../services/api/services/auto_label_service.py) uses local YOLO boxes. The frontend already has a SAM prediction client in [studioApi.ts](../apps/frontend/src/api/studioApi.ts).
   **Proposed change:** Add a real, explicitly selected model adapter and present masks as drafts with model, prompt, and score provenance. Depends on model/runtime diagnostics.
   **Acceptance:** Keyboard-entered positive/negative prompts on a labeled fixture produce a real mask; accept, reject, correct, undo, and restart preserve provenance; rejected drafts never enter approved snapshots. Test adapter fixtures and packaged flow.
   **Effort:** L — model distribution, memory, and device support. Primary source: [SAM 2](https://github.com/facebookresearch/sam2).
   **Status — Implemented; targeted checks pass, packaged desktop verification pending:** The SAM endpoint now attempts an explicitly configured SAM or SAM2 checkpoint and reports adapter, model ID, checkpoint SHA-256, and positive/negative/box prompt provenance. When no checkpoint is configured, it remains an explicitly labeled GrabCut fallback rather than claiming SAM output. Targeted polygon and provenance tests pass. Packaged keyboard prompt/reject/accept/restart verification remains open.

9. **Feature · P1 — Add independent annotation assignments and adjudication.**
   **Problem and evidence:** The [review queue](../apps/frontend/src/components/annotation/ReviewQueuePanel.tsx) records a reviewer name and decision, while agreement calculation is separate. This does not establish blinded independent assignments or a resolved, traceable consensus. See [IAA service](../services/api/services/iaa_service.py) and [feature tests](../services/api/tests/test_v11_features.py).
   **Proposed change:** Assign the same item independently, compute class/geometry agreement, and create an adjudication record that retains both submissions.
   **Acceptance:** A hand-scored fixture matches the agreement report; adjudication preserves both original revisions and the chosen revision; assignment and resolution work with keys.
   **Effort:** M — agreement semantics vary by task. Reference: [CVAT consensus documentation](https://docs.cvat.ai/docs/qa-analytics/consensus/).
   **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Independent assignments, retained submissions, adjudication, and real paired IAA metrics are now persisted. Adjudication replaces live annotations transactionally from the chosen submission and records the resolved revision. The review queue exposes assignment/adjudication controls with keyboard-native labels. Backend API and renderer review tests pass; packaged keyboard adjudication remains open. See [IAA and adjudication tests](../services/api/tests/test_v11_features.py) and [review queue tests](../apps/frontend/src/components/annotation/ReviewQueuePanel.test.tsx).

10. **Feature · P1 — Review and correct annotations from the GeoAI map.**
    **Problem and evidence:** The [GeoAI view](../apps/frontend/src/views/GeoAiView.tsx) displays projected saved labels and detections, and the packaged test verifies keyboard map navigation and GeoJSON export. The verified workflow does not establish map-based feature selection and correction.
    **Proposed change:** Make mapped features selectable, show their source image and annotation, and open the existing labeling/review workflow at that geometry. Keep map editing constrained to transformations that preserve source-pixel coordinates.
    **Acceptance:** A keyboard user selects a mapped false positive, opens its source image, edits or requests review, and sees the saved result reprojected correctly after restart. Test projection round-trip and packaged keyboard use.
    **Effort:** M — selection behavior across overlapping layers.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Projected map features retain source media and annotation IDs, and the accessible visible-feature list and map feature clicks open the exact source image/annotation in Labeling. Projection tests and the frontend production build pass. Packaged keyboard and cross-view focus verification remains open.

11. **Feature · P1 — Validate geographic splits by site or spatial block.**
    **Problem and evidence:** Dataset Doctor detects visual and capture-group leakage, but does not prove generalization to unseen geographic areas. The [roadmap research decisions](computer-vision-os-roadmap.md) identify spatial dependence as a source of inflated mapping results.
    **Proposed change:** Add site/block folds and an optional exclusion buffer to frozen GeoAI manifests; render fold boundaries and overlaps on the map. Depends on georeferenced assets and #2.
    **Acceptance:** A deliberately overlapping fixture is flagged; saved fold geometry recreates the same membership; mapped misses and false positives link to source images. Test geometry boundaries and a keyboard-only map audit.
    **Effort:** L — coordinate systems, irregular sites, and buffer policy. Sources: [spatial validation study](https://www.nature.com/articles/s41467-020-18321-y), [TorchGeo samplers](https://torchgeo.readthedocs.io/en/stable/api/samplers.html).
    **Status — Partial:** `validate_spatial_splits` and `GET /projects/{project_id}/geo/spatial-split-audit` detect cross-split bounding-box overlaps (with configurable `buffer_deg`) and cross-split `capture_group` site leakage on georeferenced media. Targeted API tests pass; fold boundary rendering on the map and frozen manifest fold persistence remain open. See [geoai.py](../services/api/routers/geoai.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

12. **Feature · P1 — Run bounded, coordinate-aware inference over large rasters.**
    **Problem and evidence:** The raster adapter caps displayed imports at 2,048 pixels on the longest edge, while sliced inference exists for ordinary images. The [SAHI service](../services/api/services/sahi_service.py) maps box predictions to image coordinates, not GeoAI map coordinates.
    **Proposed change:** Read COG windows in bounded batches, retain each tile’s affine transform, merge overlaps, and publish map-ready predictions. Depends on #11 for quality claims.
    **Acceptance:** A seam-spanning fixture is counted once, control points align within a declared tolerance, and peak memory stays under a configured budget. Test tile transforms, duplicate merging, and an end-to-end GeoAI job.
    **Effort:** L — window I/O, rotated transforms, and seam behavior. Sources: [SAHI paper](https://arxiv.org/abs/2202.06934), [COG standard](https://www.ogc.org/standards/ogc-cloud-optimized-geotiff/).

13. **Feature · P1 — Preserve STAC source identity and raster lineage.**
    **Problem and evidence:** STAC discovery and window import are shipped; [geoai.py](../services/api/routers/geoai.py) records catalog, collection, item, asset, license, time, and footprint, then publishes a rendered PNG. The original source asset’s durable checksum and full source-band lineage are not part of the rendered asset’s identity.
    **Proposed change:** Store the source asset reference, retrieval time, source checksum where available, CRS/band metadata, and exact query/window in the frozen manifest.
    **Acceptance:** A snapshot retains source and license even if the catalog changes; a changed source checksum is reported rather than silently substituted. Test fixture imports, retries, and manifest integrity.
    **Effort:** M — provider-specific metadata and remote asset stability. Sources: [STAC](https://www.ogc.org/standards/stac/), [COG](https://www.ogc.org/standards/ogc-cloud-optimized-geotiff/).
    **Status — Partial:** `_publish_raster` in [geoai.py](../services/api/routers/geoai.py) now persists `source_lineage` (`retrieved_at`, `source_sha256`, `crs`, `bands`, `license`, `stac_collection`, `stac_item`, `stac_asset`, `query_window`) on `MediaAsset`. Targeted lineage persistence tests pass; checksum-change warning on re-import remains open. See [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

14. **Feature · P1 — Support multispectral bands without discarding training data.**
    **Problem and evidence:** [raster_georeference.py](../services/api/services/raster_georeference.py) can decode up to 32 bands but selects only one or three for its display PNG. That supports map preview, not a multispectral training pipeline.
    **Proposed change:** Add band/composite selection and nodata-aware normalization while preserving original bands and metadata in a separate training asset. Depends on #13.
    **Acceptance:** Known pixels produce expected composites or indices; unsupported bands and nodata are reported; preview transformations never overwrite source bytes. Test numeric fixtures and keyboard band selection.
    **Effort:** L — sensor-specific normalization and model input formats. Source: [NASA HLS products](https://hls.gsfc.nasa.gov/data-products/).

15. **Fix · P1 — Make Dataset Doctor’s scan limits visible and resumable.**
    **Problem and evidence:** The current service scans at most 2,000 images for visual similarity and returns at most 80 candidate pairs; the UI reports that it scanned a subset. See [dataset_doctor.py](../services/api/services/dataset_doctor.py) and [Dataset Doctor view](../apps/frontend/src/views/DatasetDoctorView.tsx).
    **Proposed change:** Page or persist a versioned background scan, show completion and exclusions, and let users resume after restart. Preserve the current fast preview.
    **Acceptance:** A fixture larger than the current scan cap eventually audits every image without duplicate pairs; interruption/resume returns the same report. Test service paging, API job recovery, and keyboard result navigation.
    **Effort:** M — similarity indexing and storage growth.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Dataset Doctor now exposes a persistent reset/step scan, processes bounded 250-image batches, and reports cursor/status so a completed or interrupted full scan can be reloaded. The frontend provides a keyboard-operable full-scan action and saved-scan status. Targeted API and renderer tests pass. [Dataset Doctor tests](../services/api/tests/test_dataset_doctor.py) and [Dataset Doctor view tests](../apps/frontend/src/views/DatasetDoctorView.test.tsx).

16. **Feature · P1 — Add task-aware dataset validation rules.**
    **Problem and evidence:** The existing linter and Dataset Doctor catch useful annotation issues, but the core linter is box-centric; the current quality workflow does not validate segmentation topology or GeoAI CRS assumptions. See [annotation_linter.py](../services/api/services/annotation_linter.py) and [QualityLinterModal.tsx](../apps/frontend/src/components/annotation/QualityLinterModal.tsx).
    **Proposed change:** Add versioned rules per task, with evidence, affected-item navigation, and reasoned dismissal.
    **Acceptance:** Invalid geometry and task-specific fixture defects are found with deterministic rule IDs; dismissals survive refresh and snapshot versions remain unchanged. Test rules and keyboard issue resolution.
    **Effort:** M — rule definitions and avoiding noisy warnings.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Rule version 3 adds segmentation geometry and georeferenced-CRS checks while retaining detection rules. Segmentation projects flag box-only instance geometry, and georeferenced assets with annotations flag missing CRS metadata. Dismissal signatures remain geometry/rule-specific and require a reason. API and renderer tests cover rule IDs, affected-item navigation, and reasoned dismissal. Packaged keyboard coverage remains open.

17. **Feature · P1 — Turn active learning into a measured queue.**
    **Problem and evidence:** Existing inference can save reviewed pre-labels, but the [Electron backlog](electron-feature-backlog.md) identifies a missing queue that selects useful unlabeled images and measures against random selection.
    **Proposed change:** Rank candidates using uncertainty, diversity, and class coverage; explain each selection and suppress adjacent-frame duplicates. Depends on reliable embeddings (#18) and frozen evaluation (#3).
    **Acceptance:** At equal labeling budgets across multiple seeds, report holdout quality versus random selection; persist selected IDs and rationale. Keyboard selection must open labeling and leave proposals unapproved.
    **Effort:** L — metric choice and a fair evaluation protocol.
    **Status — Partial:** `ActiveLearningService` and `GET /projects/{project_id}/active-learning/queue` rank unlabeled candidates by uncertainty, entropy, and class coverage while suppressing adjacent capture-group frames and perceptual near-duplicates without auto-approving proposals. Targeted service and API tests pass; multi-seed holdout-vs-random benchmarking and packaged UI selection remain open. See [active_learning_service.py](../services/api/services/active_learning_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

18. **Feature · P1 — Replace pseudo-semantic search with validated embeddings.**
    **Problem and evidence:** The API exposes semantic search, but [local_embedding_service.py](../services/api/services/local_embedding_service.py) uses color/gradient features and deterministic random text vectors, not aligned image-text semantics.
    **Proposed change:** Offer an optional local image/text embedding model with model-versioned indexes; retain offline fallbacks under an honest “visual similarity” label.
    **Acceptance:** A curated retrieval set reports top-k recall and beats the current baseline; changing embedding model invalidates old vectors. Test index recovery and keyboard result-to-label navigation.
    **Effort:** L — model size, licensing, and CPU performance. Primary source: [CLIP paper and implementation](https://github.com/openai/CLIP).
    **Status — Partial:** `LocalEmbeddingService` now attempts CLIP via `sentence-transformers` and reports `backend` (`clip` vs `perceptual`) and `model_version` alongside results, keeping the deterministic perceptual fallback clearly labeled. Targeted unit tests pass; model-versioned index invalidation on model change and CLIP top-k retrieval benchmarking remain open. See [local_embedding_service.py](../services/api/services/local_embedding_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

19. **Feature · P1 — Add reusable dataset slices for review and evaluation.**
    **Problem and evidence:** Current reports expose class counts and per-image errors, but no shared saved filters for region, capture conditions, object size, or annotation status. Dataset versions and error records are available through [studioApi.ts](../apps/frontend/src/api/studioApi.ts).
    **Proposed change:** Save deterministic filters over a snapshot and reuse them in Dataset Doctor, evaluation, and review queues. Depends on immutable manifests (#2).
    **Acceptance:** A saved slice returns identical IDs on the same snapshot; it reports changed membership on a newer snapshot; keyboard users can inspect and export a slice. Test filtering and cross-screen integration.
    **Effort:** M — a stable filter schema across task types.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Snapshot-based slices persist deterministic split, capture-group, class, and object-size filters plus stable media IDs and a canonical digest. Membership reports base/newest/added/removed IDs and the UI exports membership JSON. API and renderer tests pass; packaged cross-screen navigation remains open.

20. **Feature · P1 — Compare seeded augmentation outputs and label survival.**
    **Problem and evidence:** Seeded batch previews and class survival counts exist, and training pins a recipe version; the remaining roadmap check is packaged verification with real geometries. See [augmentation routes](../services/api/routers/augmentation.py) and [augmentation tests](../services/api/tests/test_augmentation_api.py).
    **Proposed change:** Add aligned before/after review, per-class survival warnings, and named profiles for capture conditions. Depends on #23.
    **Acceptance:** The same seed reproduces pixels and labels; a crop that removes small objects raises a class-specific warning; rejected edits do not change the saved recipe. Test renderer geometry and packaged keyboard flow.
    **Effort:** M — visual comparison and transform coverage.
    **Status — Partial:** `run_batch_augmentation_preview` in [batch_augmentation_service.py](../services/api/services/batch_augmentation_service.py) now emits per-class `survival_warnings` when boxes are dropped, and defines `CAPTURE_CONDITION_PROFILES` (`low_light`, `motion_blur`, `weather_glare`). Targeted preview warning tests pass; packaged keyboard comparison UI remains open. See [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

21. **Feature · P1 — Complete task-specific training and scoring.**
    **Problem and evidence:** Guided recipes advertise mask segmentation, but the CPU acceptance path and evaluator are detection-focused; [frozen_dataset.py](../services/api/services/frozen_dataset.py) materializes YOLO boxes. **Hypothesis:** A user cannot currently train and score a real segmentation model from the recipe; shortest check is an opt-in CPU segmentation round trip from polygon import to exported-model evaluation.
    **Proposed change:** Deliver one complete additional task type—segmentation first—with matching import, frozen representation, training, metrics, and export.
    **Acceptance:** A small known-mask fixture trains, exports, and produces independently verified mask metrics and geometry round-trip; invalid task/model combinations fail before queuing.
    **Effort:** L — model-runtime and export support.
    **Status — Partial:** Frozen dataset materialization (`materialize_training_snapshot`) and `model_evaluation.predict_validation` now support `segmentation`/`segment` tasks (normalized YOLO-seg polygons and mask contour extraction). Targeted segmentation materialization tests pass; end-to-end CPU segmentation training, export, and mask-metric evaluation remain open. See [frozen_dataset.py](../services/api/services/frozen_dataset.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

22. **Feature · P1 — Add training preflight for runtime and resource fit.**
    **Problem and evidence:** YAML schema and ranges are validated, and runtime failures are surfaced, but users currently discover device or memory incompatibility when the job runs. See [training_service.py](../services/api/services/training_service.py) and [Training Console](../apps/frontend/src/views/TrainingConsoleView.tsx).
    **Proposed change:** Preview resolved config, device/runtime availability, estimated memory, split counts, and missing prerequisites before launch. Depends on task-specific model metadata (#21).
    **Acceptance:** Known missing-runtime/device fixtures are blocked with actionable remedies; estimates display assumptions and do not claim guarantees. Test API preflight and keyboard correction/retry.
    **Effort:** M — hardware-specific memory estimation.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** The Training Console and API now expose resolved config, dataset/split counts, heuristic memory assumptions, runtime availability, and blocker codes before launch. Demo and real modes are distinguished. API and frontend build checks pass; packaged hardware verification remains open.

23. **Feature · P1 — Make experiment replay report dependency drift.**
    **Problem and evidence:** Reproducibility snapshots record package versions and replay uses frozen data and recipe. Package capture skips unavailable modules, and replay checks dataset/recipe validity rather than all environment drift. See [reproducibility_service.py](../services/api/services/reproducibility_service.py) and [training replay route](../services/api/routers/training.py).
    **Proposed change:** Record a complete environment manifest and compare it before replay; distinguish exact replay from best-effort rerun.
    **Acceptance:** Missing or changed dependencies produce a field-level drift report before training; exact mode refuses incompatible environments; captured artifacts remain readable after restart. Test API and migration cases.
    **Effort:** M — lockfile/environment portability.
    **Status — Implemented; targeted checks pass, packaged desktop verification pending:** Reproducibility snapshots now include Python, git, and package capture, and the replay endpoint reports field-level package/Python/git drift plus exact-replay eligibility. Targeted API tests and the frontend build pass. Packaged exact replay remains open.

24. **Feature · P1 — Make hyperparameter search real and durable.**
    **Problem and evidence:** The current [Optuna service](../services/api/services/optuna_service.py) stores studies in memory, and the route pre-simulates a trial with a fixed metric in [registry.py](../services/api/routers/registry.py).
    **Proposed change:** Queue actual trials against the same frozen training split, persist study/trial state, and prohibit holdout use. Depends on #2, #3, and #23.
    **Acceptance:** A restart resumes without duplicate trials; each trial links to config and run ID; only validation metrics drive selection. Test deterministic fixture study and API recovery.
    **Effort:** L — scheduler concurrency and trial isolation.
    **Status — Partial:** `HyperparameterStudy` and `HyperparameterTrial` are now persisted in SQLite (`LocalHyperparameterSearchService` and `registry.py` routes), surviving restarts without duplicate trial IDs. Targeted API and service persistence tests pass; dispatching live worker training runs per trial against the validation split remains open. See [optuna_service.py](../services/api/services/optuna_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

25. **Feature · P1 — Slice evaluation errors by object size and geography.**
    **Problem and evidence:** The current report links false positives and misses to images, but not to small/large object bins, region, sensor, or season; evaluation details are generated in [model_evaluation.py](../services/api/services/model_evaluation.py).
    **Proposed change:** Add saved, reproducible breakdowns over the same frozen predictions; display mapped GeoAI errors where coordinates exist. Depends on #3 and #19.
    **Acceptance:** Known-size and known-region fixtures land in expected bins; aggregate metrics reconcile to the full report; every error opens the source image/map feature by keyboard.
    **Effort:** M — statistically meaningful binning and sparse groups.
    **Status — Partial:** `summarize_detections` now produces `size_bin_errors` (`small`/`medium`/`large`) and `capture_group_errors` breakdowns alongside per-image errors. Targeted unit tests verify reconciliation with ground-truth misses and false positives; geographic coordinate error mapping and keyboard navigation from sliced errors remain open. See [model_evaluation.py](../services/api/services/model_evaluation.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

26. **Feature · P1 — Compare models on identical frozen inputs.**
    **Problem and evidence:** The Inference Playground can compare two models on one image, and evaluation reports are available per run. It does not provide a bulk, same-holdout comparison with aligned settings and actionable differences. See [InferencePlaygroundView.tsx](../apps/frontend/src/views/InferencePlaygroundView.tsx) and [model evaluation tests](../services/api/tests/test_model_evaluation.py).
    **Proposed change:** Compare two registered versions on the same holdout, thresholds, and runtime; group changed detections by error type. Depends on #3.
    **Acceptance:** Both reports prove identical image IDs and settings; each changed prediction opens its source image and can be sent to review without auto-approval. Test backend parity and keyboard comparison.
    **Effort:** M — storing and rendering large comparison sets.
    **Status — Partial:** `compare_evaluations` and `GET /projects/{project_id}/models/compare` validate identical frozen dataset SHA-256, split, thresholds, and runtime, compute metric deltas, and group per-image changes (`fixed_misses`, `new_misses`, `fixed_false_positives`, `new_false_positives`) with `media_id` links. Targeted API and service tests pass; bulk UI comparison and keyboard review actions remain open. See [model_evaluation.py](../services/api/services/model_evaluation.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

27. **Feature · P1 — Publish reproducible dataset and model reports.**
    **Problem and evidence:** Existing model cards show hashes, evaluation, and stage history, while intake records source/license metadata. There is no equivalent generated dataset datasheet tying collection, exclusions, label review, and split policy together.
    **Proposed change:** Generate both reports from immutable snapshots and evaluations; flag missing license or intended-use fields before release. Depends on #2–4.
    **Acceptance:** Every metric links to its run and manifest; report regeneration from the same inputs is stable; missing required metadata blocks release review. Test report fixtures and export.
    **Effort:** M — report schema and policy requirements. Sources: [Datasheets for Datasets](https://arxiv.org/abs/1803.09010), [model cards paper](https://arxiv.org/abs/1810.03993).
    **Status — Partial:** `build_dataset_datasheet` and `GET /dataset-versions/{version_id}/datasheet` generate deterministic datasheets from immutable `DatasetVersion` manifests (split counts/ratios, class distribution, capture group counts, licenses, and missing release metadata flags). Targeted API tests pass; UI datasheet export and release-gate enforcement on missing metadata remain open. See [dataset_version_service.py](../services/api/services/dataset_version_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

28. **Feature · P1 — Finish revision-aware CVAT sync in the Rust workflow.**
    **Problem and evidence:** Electron’s patched CVAT import round trip is tested; the Rust backlog lists live sync, conflict UI, remote updates, and deployed-server checks as remaining. See [Rust backlog](product-backlog.md) and [packaged CVAT test](../tests/e2e/cvat-keyboard.mjs).
    **Proposed change:** Complete revision review/apply and keyboard conflict resolution without resending interrupted writes. Keep local annotation revisions authoritative until the user resolves a conflict.
    **Acceptance:** Repeated sync is idempotent; stale and concurrent edits are shown with both revisions intact; box/polygon round trip stays within one pixel on a deployed CVAT Community task.
    **Effort:** L — remote consistency and live-server coverage.

29. **Fix · P1 — Close keyboard acceptance across map, jobs, and integrations.**
    **Problem and evidence:** Labeling has a tested keyboard command system, but the roadmap leaves camera frame stepping, map selection, and job controls open; CVAT’s pinned keyboard patch also has live deployment checks outstanding. See [keyboard roadmap](computer-vision-os-roadmap.md) and [W3C keyboard criterion](https://www.w3.org/WAI/WCAG22/Understanding/keyboard.html).
    **Proposed change:** Add keyboard commands and accessible status/focus behavior to map feature selection, inference jobs, and CVAT/LabelMe actions; preserve remapping and collision warnings.
    **Acceptance:** A keyboard-only packaged test completes map review, frame stepping, job pause/resume, and CVAT save/next with no focus trap; screen-reader names and focus return are checked on supported OSes.
    **Effort:** M — third-party editor behavior and platform accessibility.

## P2 — Extend deployment, monitoring, and platform parity

30. **Fix · P2 — Generate executable edge bundles, not simulated scripts.**
    **Problem and evidence:** Edge presets exist, but [edge_export_service.py](../services/api/services/edge_export_service.py) emits a starter script whose inference call is a sleep and labels itself a simulation. The UI offers these bundles through [EdgeExportModal.tsx](../apps/frontend/src/components/training/EdgeExportModal.tsx).
    **Proposed change:** Make each preset produce a tested target-specific runner or be marked unavailable; include actual model bytes, preprocessing/postprocessing config, and dependency manifest.
    **Acceptance:** On a supported target, clean extraction runs a known sample and matches reference predictions within tolerance; unsupported hardware is never reported as “ready.” Test bundle contents and target integration.
    **Effort:** L — target hardware and runtime availability.
    **Status — Implemented; targeted checks pass, hardware verification pending:** Edge bundles no longer contain sleep/simulation inference. ONNX bundles run ONNX Runtime on a real model/image when available; unsupported target runtimes report runtime-unavailable. API and renderer tests plus the frontend build pass. Physical target execution remains open.

31. **Feature · P2 — Measure deployment profiles on target hardware.**
    **Problem and evidence:** Current measured ONNX evaluation is CPU-based; edge presets name Jetson, Coral, OpenVINO, and browser targets without actual parity/latency measurements. See [edge presets](../services/api/services/edge_export_service.py).
    **Proposed change:** Add a target-runner report for accuracy parity, p50/p95 latency, throughput, memory, model size, and precision; compare quantized variants to the source artifact. Depends on #30.
    **Acceptance:** A fixed sample pack produces target/runtime measurements; accuracy or latency regressions beyond saved budgets block release. Test a hardware simulator where possible and a physical target in release QA.
    **Effort:** L — device matrix and reproducible benchmarking. Source: [ONNX Runtime quantization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html).

32. **Feature · P2 — Turn bounded camera inference into a managed local service.**
    **Problem and evidence:** Inference jobs support bounded camera captures and retry; the separate web platform describes live WebRTC monitoring, but the desktop job path is not a continuous service with backpressure. See [inference job tests](../services/api/tests/test_inference_jobs.py) and [repository architecture overview](../README.md).
    **Proposed change:** Add a local service mode with queue limits, frame sampling, backpressure, health state, and explicit start/stop controls. Depends on #30–31 for deployment artifact selection.
    **Acceptance:** A sustained-load test reaches the configured queue limit, reports dropped frames, and recovers after load drops; restart does not duplicate persisted outputs. Keyboard-only controls are required.
    **Effort:** L — camera drivers and long-running process lifecycle.

33. **Feature · P2 — Monitor drift against a reviewed deployment baseline.**
    **Problem and evidence:** The registry records model stage and usage, but the Electron backlog does not show production feature-distribution or outcome monitoring.
    **Proposed change:** Store privacy-aware input/confidence summaries and reviewed outcomes by model, camera, or region; compare with a fixed baseline and route alerts into review. Depends on #30 and a stable deployment identity.
    **Acceptance:** Injected shifts trigger the configured alert; a stable fixture stays below threshold; every alert links to its model, window, and reviewed examples. Test baseline persistence and alert recovery.
    **Effort:** L — drift metrics, privacy, and alert calibration.
    **Status — Partial:** [drift_service.py](../services/api/services/drift_service.py) and `POST /projects/{project_id}/drift/evaluate` compute PSI and confidence-shift alerts against a privacy-aware baseline summary and return `review_sample_ids`. Targeted API tests pass; scheduled window ingestion and UI alert routing remain open. See [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

34. **Feature · P2 — Add camera fleet diagnostics and reconnect reporting.**
    **Problem and evidence:** Camera snapshots and bounded stream jobs exist, but do not constitute fleet health, dropped-interval reports, or standardized device diagnostics. See [camera manager](../apps/frontend/src/components/annotation/CameraManagerModal.tsx) and [camera inference tests](../services/api/tests/test_inference_jobs.py).
    **Proposed change:** Add per-camera connectivity checks, timestamps, short test captures, and reconnection history without exposing credentials.
    **Acceptance:** Simulated disconnect/reconnect marks missing intervals and resumes capture without duplicate records; credential changes are not written to logs. Test API and packaged keyboard operation.
    **Effort:** M — hardware and protocol diversity.
    **Status — Partial:** `CameraService.mask_stream_url`, `CameraService.diagnose_camera`, and `GET /projects/{project_id}/cameras/diagnostics` report per-camera URL readiness and timestamps while stripping embedded credentials from diagnostic output. Targeted API tests pass; live reconnect history and packaged keyboard diagnostics UI remain open. See [camera_service.py](../services/api/services/camera_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

35. **Feature · P2 — Make synthetic-data experiments reproducible and measurable.**
    **Problem and evidence:** A synthetic batch endpoint exists, but [synthetic_data_service.py](../services/api/services/synthetic_data_service.py) uses global randomness, dummy fallbacks, and only the first supplied background/foreground path.
    **Proposed change:** Add a seeded recipe with explicit assets and variation parameters; label generated data as synthetic and compare real-only versus mixed training. Depends on #2 and #3.
    **Acceptance:** Same seed and assets reproduce image/label hashes; generated items retain provenance; comparison reports per-class change on the same real holdout. Test deterministic generation and import recovery.
    **Effort:** M — compositing realism and data-license handling.
    **Status — Partial:** `SyntheticDataService.generate_synthetic_batch` now uses a local `random.Random(seed)`, selects across all supplied background/foreground paths, writes lossless PNGs when seeded, and records `image_sha256`, `label_hash`, and `provenance` (persisted on `MediaAsset.source_lineage`). Targeted reproducibility tests pass; real-only vs mixed holdout comparison UI remains open. See [synthetic_data_service.py](../services/api/services/synthetic_data_service.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

36. **Feature · P2 — Compose existing steps into resumable workflows.**
    **Problem and evidence:** Recipes guide users through separate workspaces, but import, validation, training, evaluation, and export are not one resumable, hash-aware workflow.
    **Proposed change:** Add a typed workflow runner that previews writes and reuses a completed step only when its input and parameter hashes match. Depends on #2, #23, and #39.
    **Acceptance:** Interrupted workflows resume at the last valid step; changing split invalidates downstream evaluation and release; keyboard users can inspect and confirm every write. Test a full fixture pipeline and restart recovery.
    **Effort:** L — dependency invalidation and workflow UX.
    **Status — Partial:** [workflow_runner.py](../services/api/services/workflow_runner.py) and `POST /projects/{project_id}/workflows/preview` implement hash-aware step caching, write-target preview, and downstream invalidation when upstream inputs/parameters change. Targeted runner tests pass; full end-to-end UI workflow execution remains open. See [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

37. **Feature · P2 — Define artifact interchange across the separate web and edge stacks.**
    **Problem and evidence:** The [README](../README.md) describes Electron as `apps/desktop` + `apps/frontend` with FastAPI, and separately describes a React/Flask/cloud/edge platform. Those are distinct surfaces, not one shared UI/API.
    **Proposed change:** Specify portable dataset/model/evaluation manifests and versioned import/export adapters; do not assume the desktop Python API can replace the web or edge services.
    **Acceptance:** A desktop-produced bundle imports in the supported web or edge consumer with hashes, labels, and runtime requirements intact; incompatible schema versions fail with migration guidance. Test cross-platform contract fixtures and a clean stack smoke test.
    **Effort:** L — actual web/edge deployment matrix and schema ownership.

38. **Feature · P2 — Preserve model and experiment lineage during Rust workspace migration.**
    **Problem and evidence:** The Rust migration bundle preserves catalog assets and annotations, but the [migration guide](product-backlog.md) states that Python experiment, model, and job data remain in the legacy workspace.
    **Proposed change:** Add an optional, checksummed companion bundle for run manifests, evaluations, model cards, and artifact references; do not silently copy or rewrite the original catalog.
    **Acceptance:** Export/import preserves IDs, hashes, evaluation links, and rollback history; incomplete import rolls back without changing the source workspace. Verify migration fixtures and a populated-copy rehearsal.
    **Effort:** L — artifact size, absolute paths, and legacy schema variety.

39. **Feature · P2 — Provide CLI/API parity for reproducible workflows.**
    **Problem and evidence:** The Python API has workflow endpoints and Rust has import/migration CLI commands, but no single scriptable recipe is documented to replay the same image-to-evaluation flow. See [Rust backlog](product-backlog.md) and [training API](../services/api/routers/training.py).
    **Proposed change:** Expose durable machine-readable configs and stable progress/error/artifact IDs for supported recipes; keep UI and CLI on the same contracts. Depends on #36.
    **Acceptance:** A CLI replay and desktop run on the same inputs produce identical dataset hashes and equivalent evaluation manifests; errors identify a recoverable step. Test one end-to-end CLI fixture.
    **Effort:** M — authentication and long-running command semantics.

40. **Feature · P2 — Import and verify external model artifacts.**
    **Problem and evidence:** The registry supports models produced by local runs and edge export, but the UI/API does not provide a complete verified import path for externally trained ONNX models.
    **Proposed change:** Import through a manifest containing checksum, license, task, input shape, class order, and runtime requirements; run a known sample before registration.
    **Acceptance:** Corrupt files, class-order mismatch, and unsupported signatures are rejected with actionable errors; valid ONNX predictions reproduce the supplied fixture within tolerance. Test upload limits, integrity checks, and keyboard review.
    **Effort:** M — supported task signatures and preprocessing compatibility.
    **Status — Partial:** `POST /projects/{project_id}/external-model-artifacts` and `GET /projects/{project_id}/external-model-artifacts` validate `.onnx` uploads, enforce size/non-empty limits, deduplicate by SHA-256, and inspect graph metadata via `onnx.checker.check_model`. Targeted API validation and listing tests pass; full manifest fields (license, class order) and sample inference verification before registration remain open. See [registry.py](../services/api/routers/registry.py) and [test_backlog_features.py](../services/api/tests/test_backlog_features.py).

## First five to ship

Ship **1 → 2 → 3 → 4 → 5** in order: first make the real runtime a supported packaged path; then define immutable leakage-safe data splits; score a genuinely untouched holdout; bind promotion to measurable release limits; finally expose that same tested job lifecycle through the Rust desktop boundary without moving ML execution out of Python.

Once complete, the target workflow is: **import and label images in the desktop app → freeze train/validation/holdout data → train a real model → evaluate its exported artifact on untouched data → promote only if saved quality and deployment limits pass → resume or inspect the same run after restart, including from the Rust job center.**
