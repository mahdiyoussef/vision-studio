# VisionStudio Electron feature backlog

This backlog tracks the current Electron and React app with its Python API. The desktop migration has its own status and acceptance checks. For the proposed prioritized improvements across intake, model validation, GeoAI, deployment, and Rust/web/edge boundaries, see the [40-item workflow improvement backlog](electron-improvement-backlog.md). [Rust migration backlog](product-backlog.md) · [40-feature computer vision OS roadmap](computer-vision-os-roadmap.md)

Electron already exposes project creation and browsing, bulk image upload, pointer-based box and polygon labeling, COCO and YOLO export, augmentation previews, training configuration and charts, single-image inference, dataset versions and diffs, model registration, and export and benchmark screens. These are visible workflows. Some still depend on simulated outputs or lack the safeguards below. [App navigation](../apps/frontend/src/App.tsx) · [Python routes](../services/api/routers)

**Status marks** · ✓ implemented and tested · ◐ tested work with open acceptance checks

## P0 · Finish the local image-to-model workflow

**✓ Rank 1 passed the CPU round trip.** The acceptance fixture uploaded and labeled six images, trained a real detector, ran inference, loaded the published ONNX in ONNX Runtime, measured the frozen validation split, and promoted the model. Missing runtimes and failed export publication have separate regression coverage. [QA evidence and commands](electron-ml-qa.md)

| Rank | Feature | What is present | What remains and how to verify it |
| --- | --- | --- | --- |
| 1 | Real results and explicit demo mode | ✓ Training and inference distinguish real runs from explicit demos. The CPU fixture completed training, inference, validated export and measured evaluation. Tests cover demo exclusion, missing runtimes, and failed export publication. | Device-specific validation follows the supported release environments. [CPU acceptance test](../services/api/tests/test_real_cpu_round_trip.py) · [ML regression tests](../services/api/tests/test_ml_execution.py) |
| 2 | Clean installation and recovery | ◐ The extracted Linux x64 package passed sandboxed Electron tests for keyboard retry, image import, authenticated API and WebSocket access, shutdown, and a backed-up catalog upgrade with project persistence. The package bundles the renderer and core Python API. An opt-in ML-enabled CPU build profile now pins direct ML runtime versions, checks the runtime, and labels artifacts with `-ml`; the ML-enabled packaged round trip is not yet verified. | Verify signed builds, clean installation, upgrade and uninstall on Windows and macOS. Exercise the ML-enabled package, additional Linux environments, and a populated real user profile. [Packaging and QA](electron-desktop-install.md) |
| 3 | Keyboard-only labeling and navigation | ✓ Keyboard crosshair, numeric coordinates, box and polygon editing, class selection, undo/redo, image navigation, and save-and-next. A searchable command palette supports remapping and warns about shortcut collisions. | Repeat the packaged workflow on Windows and macOS as part of rank 2. [Labeling studio](../apps/frontend/src/views/LabelingStudioView.tsx) · [Packaged acceptance test](../tests/e2e/packaged-desktop.mjs) |
| 4 | Durable annotation saves and review | ✓ Applied shapes recover as drafts after an Electron restart. Revision checks prevent stale saves, preserve stable IDs, and associate approvals with the reviewed labels. The queue records reviewer notes and decision history. | New training snapshots and real training inputs exclude images with unapproved model suggestions. [API tests](../services/api/tests/test_annotation_revisions.py) · [Packaged acceptance test](../tests/e2e/packaged-desktop.mjs) |
| 5 | Frozen data and reproducible training | ◐ Dataset versions archive image bytes and label revisions. Capture sequences and exact duplicates stay together in split assignments. The dataset diff links to affected images and annotations. Real runs pin their inputs and apply the saved recipe and seed to the training split. | Verify the dataset diff links and grouped splits in a packaged session. [Dataset versions](../services/api/services/dataset_version_service.py) · [Training input tests](../services/api/tests/test_frozen_dataset.py) |
| 6 | Restart-safe training jobs | ✓ Training claims, cancellations, metrics, and status events persist. The packaged Linux close-and-reopen test passed in demo mode. A forced API restart also passed with real CPU training. The job kept its ID and frozen dataset, replayed missing events, and published the recovered attempt’s checkpoint. | Verify interruption in the packaged ML-enabled build as part of release acceptance. [Packaged test](../tests/e2e/packaged-desktop.mjs) · [API restart test](../tests/e2e/training-recovery.mjs) |
| 7 | Usable Settings and project maintenance | ◐ Settings exposes local backend, storage and runtime diagnostics, plus label renaming and retirement or merge with affected-image previews. The packaged keyboard test verified runtime diagnostics and that the training device preference survives restart. | Verify the native folder picker and label merge workflow in a packaged session. [Settings view](../apps/frontend/src/views/SettingsView.tsx) · [Project maintenance tests](../services/api/tests/test_project_maintenance.py) |

## P1 · Expand and verify the core workflow

| Rank | Feature | What is present | What remains and how to verify it |
| --- | --- | --- | --- |
| 8 | CVAT Community integration | ✓ A patched CVAT Community v2.82.0 deployment passed keyboard box drawing, save and next frame, and polygon drawing. Packaged Electron imported both shapes with a read-only token, preserved their coordinates, and restored the task link on reload. API tests cover revision conflicts. | Verify production deployment and input-device coverage for the pinned patch. [Live test](../tests/e2e/cvat-keyboard.mjs) · [CVAT keyboard patch](../infra/cvat/README.md) |
| 9 | Recoverable media and dataset interchange | ◐ Folder and ZIP import support preview, cancellation, resume, and duplicate checks. ✓ Dataset-wide COCO annotation import maps labels, reports duplicates and skipped annotations per image, and appends reviewed shapes. API tests verified a box and polygon round trip. The Linux package passed keyboard preview, remapping, and import. | Repeat interrupted folder and ZIP media imports from the packaged app. [COCO tests](../services/api/tests/test_coco_import.py) · [Packaged test](../tests/e2e/packaged-desktop.mjs) |
| 10 | Dataset quality and augmentation | ◐ The linter opens affected images and records dismissal reasons and rule versions. Augmentation provides seeded batch previews with label survival counts. | Verify the workflows through the packaged renderer with real boxes, polygons, duplicates, and out-of-bounds labels. [Quality linter](../apps/frontend/src/components/annotation/QualityLinterModal.tsx) · [Augmentation routes](../services/api/routers/augmentation.py) |
| 11 | Evaluation and inference explorer | ◐ Measured ONNX evaluation reports accuracy and per-image errors. ✓ Saved jobs process images, sampled video frames, and bounded captures from a configured stream. The Linux package resumed an image batch after restart and displayed two distinct overlays on the same image using fixed prediction inputs. API tests decoded real video frames and retried a live loopback camera stream. | Verify physical camera models, additional video codecs, and comparison with two real models in an ML-enabled package. [Inference jobs](../services/api/tests/test_inference_jobs.py) · [Packaged test](../tests/e2e/packaged-desktop.mjs) |
| 12 | Model promotion, reports, and onboarding | ✓ CPU evaluation and artifact integrity gate promotion. Model cards show hashes and stage history. Audited rollback restores the prior verified model. Keyboard guided setup passed through project creation and entry into import, labeling, training, and inference on the packaged Linux build. | Packaging an ML-enabled build, device coverage, and installer signing remain release checks. [Registry tests](../services/api/tests/test_model_evaluation.py) · [Packaged test](../tests/e2e/packaged-desktop.mjs) |

## P2 · Research features

**✓ GeoAI map.** The Linux package verified offline land and imagery, keyboard pan and zoom, coordinate validation, saved point, line, and polygon overlays, demo inference, and GeoJSON download. A known pixel landmark exported at its expected longitude and latitude. Placement survived relaunch and could be removed from the map. Registered detector execution on the map requires an ML-enabled backend. [GeoAI exercise](computer-vision-os-roadmap.md#first-geoai-exercise) · [Packaged test](../tests/e2e/geoai-map.mjs)

Wire backend capabilities into Electron after the core workflows are usable. The API client already exposes calls for video label propagation, hyperparameter search, synthetic batches, annotator agreement, distillation, ensembles, and plugins. These need user-facing workflows and validity checks before they can count as shipped features. The semantic search and camera snapshot screens already exist and need separate verification for embedding quality and live camera behavior. [API client](../apps/frontend/src/api/studioApi.ts) · [Semantic search](../apps/frontend/src/components/media/SemanticSearchModal.tsx) · [Camera snapshots](../apps/frontend/src/components/annotation/CameraManagerModal.tsx)

Active learning still needs a queue that selects useful images for labeling and measures the result against random selection at an equal labeling budget. Assisted annotation needs prompt and proposal provenance, a keyboard acceptance and rejection flow, and a clear boundary between drafts and approved data. Team collaboration and external experiment tracking can follow the local workflow if they remain release goals. [Original Electron backlog](../tasks.yaml) · [Computer vision roadmap](rust-migration-and-cv-roadmap.md)

## Labeling workflow

1. Open a workspace and select **Keyboard labeling**. Use the crosshair arrows or coordinate fields to place two box corners or at least three polygon vertices. Press **Apply shape** to add the geometry to the recoverable draft.
2. Use **Commands** or Ctrl+K on Linux to find actions and edit shortcuts. **Save and next** saves the current revision and opens the next image.
3. Open **Review queue** to filter images, enter a reviewer name, and approve or request changes. The history records each decision. An annotation edit requires a new approval before model-generated labels on that image can enter new training inputs.

## Training inputs

Select an existing dataset version or choose **Capture project at training launch**. The training worker verifies file hashes before loading the archived images. When a recipe is selected, it uses the stored recipe version, Albumentations version, and seed to transform the training images and boxes. Older dataset versions can still be inspected. Create a new version to train from archived images. [Frozen dataset service](../services/api/services/frozen_dataset.py)

## Training job recovery

Open **Training Console** to select a job, see its attempt and connection status, and cancel it with the keyboard. After a restart, the worker reclaims interrupted jobs under the same ID. The next attempt starts at epoch one using the saved training inputs. The event stream sends any missed metrics and status changes when the console reconnects. Cancelled jobs stay cancelled.

## API validation and error recovery

✓ API write schemas enforce JSON types, supported fields, and value ranges. The API checks file contents, image dimensions, annotation geometry and project ownership before saving. It caps JSON requests at 4 MiB, individual image uploads at 64 MiB, and individual polygons at 512 vertices. An offline camera produces a retryable error and leaves the catalog unchanged.

HTTP errors include a stable `error.code`, a readable message, and a server-generated request ID in both the response and the `X-Request-ID` header. Schema errors include field locations under `error.issues`. Write requests must use the input schema, so copy only editable fields from a read response. The existing `detail` field remains available. Use **Settings → Open workspace folder** to find the request ID in `backend.log` after an unexpected failure.

The Electron renderer shows rejected inputs and connection errors inline, keeps annotation drafts through save conflicts, and provides an accessible way to reopen a screen after a render failure. Corrupt training events trigger the connection recovery controls. [API regression tests](../services/api/tests/test_api_validation.py) · [Renderer error tests](../apps/frontend/src/api/apiClient.test.ts)

The sandboxed Linux package verified structured access errors, rejection of read-only annotation fields, and recovery from a conflicting annotation save. A live Chromium and FastAPI run verified corrupt upload errors in labeling and inference, followed by a successful keyboard-driven demo prediction. The opt-in CPU run verified real training, inference, ONNX export, evaluation, and promotion. [Packaged acceptance test](../tests/e2e/packaged-desktop.mjs) · [Browser smoke test](../tests/e2e/ml-execution.mjs) · [CPU acceptance test](../services/api/tests/test_real_cpu_round_trip.py)

## Desktop interface refresh

✓ The Electron shell, all eight workspaces, dialogs, and startup recovery share a graphite palette, amber focus and selection, and offline IBM Plex fonts. Projects use a directory layout, augmentation compares both images with boxes scaled to each image, training shows validation mAP over time with a readable epoch table, and inference previews the selected input. Dialogs support Escape and return focus to their launch controls.

The Linux x64 package passed keyboard and recovery acceptance with both offline fonts loaded. Visual checks covered all workspaces at 1024 px and 1440 px. The regression run passed 70 renderer tests, 12 API tests for validation and preview geometry, and 7 Electron tests. [Packaged acceptance](../tests/e2e/packaged-desktop.mjs) · [Live API smoke test](../tests/e2e/ml-execution.mjs)

The project onboarding example uses an ImageGen photograph of machined components. The annotation labels and boxes are separate HTML overlays. [Example image](../apps/frontend/public/inspection-bench.webp) · [Unslop by Damir Sokolovsky](https://github.com/heydamir/unslop)

<details>
<summary>Example image prompt</summary>

> Create one photorealistic raster asset, a 3:2 landscape machine-vision inspection photograph for an offline computer vision desktop workbench. A camera looks precisely straight down onto a graphite-gray matte inspection bench. Two real machined dark silver aluminum components arranged with space between them on the bench: a dominant broad circular flanged housing with a central bore, evenly spaced bolt holes and physically accurate machining marks centered at roughly x=43%, y=49% (occupying approximately x=21–65%, y=17–81%), and a smaller separate steel spacer ring centered at x=80%, y=63% (occupying approximately x=72–88%, y=51–75%). Slight neutral vignette from real directional inspection lighting, clear edges and subtle warm reflections, industrial metrology contact sheet character, max clarity. Both items fully visible, unobstructed, not touching. Entire backdrop dark charcoal lighting, same work surface corner to corner. Premium technical documentary photography with quiet restrained contrast and natural real materials. No annotation boxes or lines, no on-image writing or text, no people, no UI, no logos, no grid, no third object, no frames.

</details>

## Mouse labeling

✓ Pick a class and a drawing tool. For a polygon, click at least three vertices, then click the first vertex again, double-click the last vertex, press Enter, or choose **Finish shape**. Use **Undo last point** to correct a vertex or **Cancel shape** to clear the unfinished outline. Draw a line by clicking both endpoints or dragging between them. Rectangles and circles are drawn by dragging. Points are placed with one click, and polylines use successive clicks. Line and polygon outlines use contrasting strokes to stay visible on the image while drawing, after finishing, and after reopening it.

In **Select**, drag a shape to move it or drag a handle to edit a vertex. Double-click a polygon or polyline edge to insert a vertex. Select a handle to remove it, or use **Delete shape** to remove the entire annotation. Use the scroll wheel to zoom, drag with the middle mouse button or **Pan** to reposition the image, and choose **Fit image** to reset the view.

**Import labels** opens LabelMe JSON and the existing XML formats. After saving, **LabelMe JSON** downloads all six shape types for the current image. COCO and YOLO object-detection exports omit points and lines. COCO represents circles as polygon outlines. [Mouse acceptance test](../tests/e2e/labeling-mouse.mjs) · [API shape and export tests](../services/api/tests/test_annotation_shapes.py)

## QA evidence

The sandboxed Linux x64 Electron acceptance test passed guided project creation and navigation, Settings diagnostics and preference persistence, startup recovery, image import, keyboard box and polygon editing, undo and redo, save and next, shortcut collision and restart persistence, draft recovery, stale saves, review history, training snapshot eligibility, and keyboard cancellation after training recovery. The Chromium and live FastAPI smoke test covers unavailable real inference and keyboard demo inference. [Packaged test](../tests/e2e/packaged-desktop.mjs) · [Inference smoke test](../tests/e2e/ml-execution.mjs)

The Python tests verify that edits to live images, annotations and recipes leave queued inputs intact. The opt-in CPU test exercises the same worker and frozen dataset path using Ultralytics and ONNX Runtime. [Training input tests](../services/api/tests/test_frozen_dataset.py) · [CPU acceptance test](../services/api/tests/test_real_cpu_round_trip.py)

The forced API restart test kills the process after the first saved epoch and reopens its catalog. It verifies ordered event replay, completion under the original job ID, and persisted cancellation. Both demo and real CPU recovery passed. The real test trained a small detector from the pinned dataset and checked the second attempt’s published checkpoint. [API restart test](../tests/e2e/training-recovery.mjs) · [Claim tests](../services/api/tests/test_training_jobs.py)

On November 27, 2026, the sandboxed Linux package passed a keyboard-operated COCO import and resumed an inference batch under the same job ID after Electron restarted. The restart test verified saved overlay pixels. A separate test drew and saved two shapes in a live CVAT task, imported both through Electron, and checked that the task link survived reload. [Packaged test](../tests/e2e/packaged-desktop.mjs) · [CVAT round trip](../tests/e2e/cvat-keyboard.mjs)
