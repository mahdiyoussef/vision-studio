# Vision Studio computer vision OS roadmap

Make a computer vision task repeatable from the first image through a measured result. A beginner should be able to choose a workflow, see where the data or model fails, and reproduce the result without writing integration code. An experienced engineer should be able to inspect the manifest, configuration, and metrics and run the same workflow in batch.

The order reflects dependencies and the time a feature can save in an ordinary project. P0 covers the shortest complete workflows, including GeoAI. P1 deepens them. P2 expands to new data types, larger jobs, and teams. These are priorities for delivery, with hardware and labeling costs to be measured on representative projects.

The Electron app already has guided setup, dataset snapshots, annotation review, model registration, ONNX evaluation, and sliced inference. The backlog extends those paths. The Rust migration remains the architecture for the desktop UI, catalog, and engine, with Python retaining ML and MLOps execution. Keep file formats, API contracts, and end-to-end acceptance fixtures portable between the Electron and Rust shells. See the [proposed 40-item Electron and Python API improvement backlog](electron-improvement-backlog.md), [Electron feature backlog](electron-feature-backlog.md), and [Rust migration backlog](product-backlog.md).

✓ marks a verified workflow. ◐ marks a delivered capability with open acceptance checks. Items without a mark remain in the backlog.

## Research decisions

- **Annotation.** Use the embedded editor for local review and correction. Use the existing CVAT connector when projects need independent annotators, consensus, or larger review queues. Keep LabelMe interchange for individual workflows that use points, lines, circles, or polygons. Measure assisted labeling against the current manual workflow using annotation time, correction rate, and agreement. [CVAT consensus](https://docs.cvat.ai/docs/qa-analytics/consensus/) · [LabelMe shapes](https://github.com/wkentaro/labelme) · [SAM 2](https://github.com/facebookresearch/sam2)
- **Geospatial data.** Use Leaflet and a bundled land layer for the offline test workflow. Add independent adapters for STAC discovery and COG window reads. Place projection, nodata, and resampling in a tested raster adapter before extending the same workflow to GeoTIFF or satellite archives. [Leaflet](https://leafletjs.com/reference.html) · [STAC](https://www.ogc.org/standards/stac/) · [COG](https://www.ogc.org/standards/ogc-cloud-optimized-geotiff/) · [Rasterio](https://rasterio.readthedocs.io/en/stable/topics/georeferencing.html)
- **GeoAI evaluation.** Require geographic folds when recommending a model for an unseen area. Evaluate tiling against full-frame inference on the same held-out areas and record accuracy by object size, peak memory, latency, and seam duplicates. Spatial dependence has inflated test results in published mapping experiments. [Spatial validation study](https://www.nature.com/articles/s41467-020-18321-y) · [SAHI paper](https://arxiv.org/abs/2202.06934)

## P0 — Complete the workflow

1. **Guided project recipes.** ✓ Quick start offers inspection, object detection, mask segmentation, and aerial mapping. Each recipe includes a practice image, starter classes, an image-memory estimate, and a checklist linked to the workspace. **Accept when** a first-time keyboard user imports, labels, validates, and views a result and can resume after closing the app. The Linux test exercised the aerial recipe from setup through a demo detector. Real mask training and evaluation are covered by the task-specific evaluation packs below. [Packaged workflow test](../tests/e2e/roadmap-workflow.mjs)

2. **Dataset intake receipts.** ✓ The image import dialog saves source, license, checksums, image orientation, capture groups, and split hints for folder, archive, and manifest imports. It shows duplicates, unsupported files, and skipped bytes before commit. **Accept when** a paused import resumes with identical IDs and hashes and every rejected file has a visible reason. Tests verify the receipt after resuming an archive and recovery from a failed batch write. Split hints are recorded for review. [Intake tests](../services/api/tests/test_roadmap_intake.py)

3. **Dataset doctor and leakage checks.** ✓ Review perceptually similar pairs, unlabeled images, class counts, and capture-group overlap in the latest snapshot. Compare candidates side by side, merge their groups, and freeze and export a corrected version. **Accept when** adjacent-frame and capture-group leakage appears in the audit and repaired groups share a split in the exported manifest. The visual review scans up to 2,000 images per report. [API acceptance test](../services/api/tests/test_dataset_doctor.py) · [FiftyOne similarity search](https://docs.voxel51.com/user_guide/similarity.html)

4. **GeoAI map.** ✓ Implemented and verified in Linux Electron with the demo detector. Place project images using WGS84 bounds, inspect saved shapes and detections on distinct layers, and export a GeoJSON feature collection. Includes offline context and keyboard pan, zoom, and layer controls. **Accept when** a known pixel landmark maps to its expected longitude and latitude, placement survives restart, and demo detections carry their execution mode in the export. [Packaged test](../tests/e2e/geoai-map.mjs) · [Leaflet API](https://leafletjs.com/reference.html) · [GeoJSON specification](https://www.rfc-editor.org/rfc/rfc7946)

5. **Automatic georeferencing.** ✓ Preview and import local GeoTIFFs or image-plus-world-file pairs into the map. Vision Studio reprojects imagery to WGS84 and stores original CRS, affine transform, pixel size, and nodata alongside the display transform. **Accept when** a known landmark aligns within one display pixel and ambiguous CRS inputs prompt for correction. The importer keeps a north-up copy for viewing and labeling. [Control-point tests](../services/api/tests/test_raster_georeference.py) · [OGC GeoTIFF](https://www.ogc.org/standards/geotiff/) · [Rasterio georeferencing](https://rasterio.readthedocs.io/en/stable/topics/georeferencing.html)

6. **Satellite and aerial imagery discovery.** ✓ Search the configured STAC catalog by coordinates, dates, collection, and cloud cover. Select a COG asset and preview and import its window into GeoAI with the catalog item, reported license, acquisition time, retrieval time, and footprint. **Accept when** a recorded query retrieves the expected fixture items, missing cloud metadata is visible, and reading a small window of a COG uses range requests. A live check read a 46 × 55 pixel Sentinel-2 window from Earth Search. [Recorded fixture](../services/api/tests/test_stac_catalog.py) · [Earth Search catalog](https://github.com/Element84/earth-search) · [OGC STAC](https://www.ogc.org/standards/stac/) · [OGC Cloud Optimized GeoTIFF](https://www.ogc.org/standards/ogc-cloud-optimized-geotiff/)

7. **Prompt-assisted annotation review.** Bring click, box, and text prompts into the existing labeling canvas. Use model adapters such as SAM 2 for mask suggestions. Queue draft geometry with the model version, prompt, and score. Bind accept, reject, correction, and undo to remappable keys. **Accept when** rejected suggestions stay outside approved datasets, and accepted suggestions retain provenance after a round trip. [SAM 2](https://github.com/facebookresearch/sam2) · [CVAT automatic annotation](https://docs.cvat.ai/docs/annotation/auto-annotation/)

8. **Keyboard-complete operations.** ◐ **Ctrl/Cmd+Shift+K** searches and opens workspaces. Labeling keeps its own commands and configurable shortcuts. Camera frame stepping, map selection and job controls in the palette remain open. Apply the same task checks to the pinned CVAT integration. **Accept when** a keyboard-only user can complete import, polygon correction, review, training, and map export without a focus trap. [W3C keyboard criterion](https://www.w3.org/WAI/WCAG22/Understanding/keyboard.html) · [CVAT connection and sync](cvat-annotation-sync.md)

9. **Reproducible training runs.** Generate and validate the resolved config before launch. Record dataset checksum, split, augmentation recipe, random seeds, model hash, worker versions, and resource envelope. Point failed jobs to the exact input or runtime prerequisite. **Accept when** a replay resolves identical inputs and reports any dependency drift before training begins. [DVC data and model versioning](https://dvc.org/doc/use-cases/versioning-data-and-models) · [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking/)

10. **Release-ready evaluation.** Add a guided evaluation step with per-class precision and recall, error examples, threshold selection, and a separate frozen holdout. Attach the measured report to model promotion. **Accept when** a fixture produces independently verified metrics, and a model below a saved quality threshold is blocked from promotion. [MLflow Model Registry](https://mlflow.org/docs/latest/ml/model-registry/)

11. **Assisted dataset interchange.** Improve the COCO, YOLO, LabelMe, and CVAT pathways with a label-mapping preview, image identity matching, and per-shape fidelity diagnostics. Offer explicit conversion rules for unsupported formats. **Accept when** supported shapes, class relationships, and image IDs survive export and reimport and each lossy conversion appears in a receipt. [LabelMe](https://github.com/wkentaro/labelme) · [CVAT overview](https://docs.cvat.ai/docs/getting_started/overview/)

12. **Reviewer agreement and adjudication.** Build on existing annotation review with independent assignments, consensus estimates per class, overlap thresholds, and an adjudication queue. Keep each submitted label and the resolved outcome. **Accept when** a hand-scored dataset matches the agreement report and keyboard-based adjudication preserves both source decisions. [CVAT consensus annotation](https://docs.cvat.ai/docs/qa-analytics/consensus/)

## P1 — Improve model and GeoAI quality

13. **Active learning queue.** Combine uncertainty, embedding diversity, and class coverage to rank candidates from the unlabeled pool. Add a per-batch budget, explain the selection, and deduplicate adjacent frames. **Accept when** a controlled trial reports holdout quality at equal labeling budgets across several seeds against random selection. [FiftyOne similarity search](https://docs.voxel51.com/user_guide/similarity.html)

14. **Dataset slice explorer.** Save filters for capture conditions, region, class, small objects, annotation status, and embedding neighborhoods. Reuse the same filter when inspecting performance or requesting review. **Accept when** a saved slice recreates the same image IDs on the same snapshot and can be applied to a second experiment.

15. **Coordinate-aware tiled inference.** Extend existing sliced inference to large georeferenced rasters. Select tile size and overlap from a preview, retain the window transform, and merge predictions across overlap. Stream large jobs in bounded windows. **Accept when** a seam-spanning object is counted once, the output geometry aligns with known control points, and memory stays within a declared budget. [SAHI paper](https://arxiv.org/abs/2202.06934) · [Rasterio georeferencing](https://rasterio.readthedocs.io/en/stable/topics/georeferencing.html)

16. **Spatially honest GeoAI benchmarks.** Split by sites or spatial blocks before training, with an optional exclusion buffer. Compare geographic fold performance by sensor, season, or region and put false positives and misses on the map. **Accept when** the split auditor catches spatial overlaps and a benchmark can be reproduced from saved fold geometry and an immutable dataset version. [Spatial validation study](https://www.nature.com/articles/s41467-020-18321-y) · [TorchGeo samplers](https://torchgeo.readthedocs.io/en/stable/api/samplers.html)

17. **Visual augmentation comparison.** Extend the recipe studio with aligned before-and-after previews and measurable label retention. Allow side-by-side seeded outputs and named device or weather profiles. **Accept when** the same seed recreates image and label outputs, and a crop removing small objects triggers a class-level review flag.

18. **Task-specific evaluation packs.** Add complete workflows for instance masks, rotated boxes, keypoints, and classification, with matching import, drawing, training, scoring, and export behavior. **Accept when** each supported task has a dataset fixture, a geometry round-trip test, and metrics independently verified against known outputs.

19. **Model failure comparison.** Compare two model versions on identical inputs with synced image zoom, confidence thresholds, and examples grouped by error type. Attach comparison views to model promotion requests. **Accept when** both reports reference the same holdout and score settings and the user can open any missed object directly in Labeling.

20. **Verified model import.** Add ONNX and locally supported checkpoint imports through a manifest with checksum, source, license, task, input dimensions, class order, and runtime requirements. Validate the model with a known sample before enabling deployment. **Accept when** mismatched class lists and output signatures give actionable errors and a successful import reproduces its sample predictions. [ONNX Runtime model optimization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html)

21. **Workflow recipes.** Compose existing operations into a visual workflow with typed inputs and outputs. Preview affected assets before a write and reuse completed steps only when their input and parameter hashes match. **Accept when** a failed training step can resume from the frozen dataset and changing a split invalidates dependent evaluation results.

22. **GIS editing and export.** Add selectable geographic features with attributes, geometry edit and undo, and export to GeoPackage and GeoParquet in addition to GeoJSON. Record source CRS and handle invalid geometries with a repair preview. **Accept when** an exported layer opens in a GIS tool with preserved IDs, attributes, and verified control point coordinates. [OGC GeoPackage](https://www.ogc.org/standards/geopackage/) · [GeoParquet specification](https://geoparquet.org/releases/v1.1.0/)

23. **Temporal change detection.** Link two dates for the same area, compare registered imagery in a swipe view, and export changed regions. Record alignment residuals and mask cloudy or missing pixels. **Accept when** a shifted control image produces an alignment warning and verified land-cover changes can be reviewed and exported with both source dates. [NASA Harmonized Landsat Sentinel-2 products](https://hls.gsfc.nasa.gov/data-products/)

24. **Dataset and model reports.** Generate a shareable dataset datasheet and model card from the existing snapshots, runs, and evaluation records. Include collection purpose, license, exclusions, split, model lineage, and intended operating conditions. **Accept when** every summary metric links to its run, a missing license shows up during release review, and the card can be recreated from the saved inputs. [Datasheets for Datasets](https://arxiv.org/abs/1803.09010) · [OpenLineage object model](https://openlineage.io/docs/spec/object-model/)

25. **Measured deployment profiles.** Build from existing ONNX export to hardware profiles that capture output parity, throughput, latency percentiles, memory, and accuracy on a representative dataset. Compare CPU, supported acceleration, and quantized variants. **Accept when** the exported bundle runs on a clean target and any accuracy or latency regression outside the chosen budget blocks release. [ONNX Runtime quantization](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html)

## P2 — Expand the platform

26. **Offline imagery tile cache.** Build resumable local tile pyramids for large orthomosaics. Offer cache estimates and limits, imagery opacity controls, and an acquisition-date timeline. **Accept when** reopening a cached area without network access shows the right layers and changing the underlying asset invalidates its tiles. [OGC API Tiles](https://ogcapi.ogc.org/tiles/)

27. **Multispectral and SAR workspace.** Add band selectors, nodata and cloud masks, true- and false-color composites, and sensor-specific normalization. Keep original band metadata for training and export. **Accept when** a known pixel produces the expected vegetation index and an absent or incompatible band produces a clear error. [NASA Harmonized Landsat Sentinel-2 products](https://hls.gsfc.nasa.gov/data-products/)

28. **Track editing and scoring.** Extend video labeling with track IDs, keyframe interpolation, merge and split actions, and keyboard playback. Measure identity switches and report association as well as detection quality. **Accept when** a short occlusion fixture preserves the intended track through edits and a deliberate identity swap appears in the score. [MOTChallenge benchmark](https://motchallenge.net/)

29. **Camera fleet diagnostics.** Extend camera snapshots and bounded stream capture with configuration checks, timestamps, sample recording, and disconnect reporting across supported device types. **Accept when** a physical camera reconnects after a cable or network interruption and the recording marks each dropped interval.

30. **Streaming inference deployment.** Turn bounded camera jobs into a managed local service with queue limits, backpressure, configurable frame sampling, and latency and frame-drop telemetry. **Accept when** a sustained load test hits the configured limit, exposes dropped frames, and recovers after reducing load.

31. **Drift and regression monitoring.** Store feature histograms, confidence distributions, and sampled reviewed outcomes for a released model. Compare against a fixed deployment baseline by camera or region, with reporting and review thresholds. **Accept when** injected shifts raise the expected alerts and a representative stable window stays below the configured threshold.

32. **Synthetic data experiments.** Put the existing synthetic backend behind a recipe editor with seeded scene variation, camera parameters, and explicit synthetic labels. Compare real-only and mixed training against the same real holdout. **Accept when** a seed reproduces the generated dataset and the comparison shows per-class improvements or regressions on real images.

33. **OCR and document layout.** Add page region labeling, text review, and reading-order correction. Track character and word error rates against ground truth. **Accept when** a fixture preserves reading order through export, and the UI can focus the region responsible for a scored text error.

34. **Natural-language image retrieval.** Extend semantic search with local image/text embeddings and query examples. Index a frozen dataset version, show nearest-neighbor scores, and keep a human review step before assigning classes. **Accept when** a labeled retrieval set shows measured top-k recall and changing the embedding model invalidates old vectors. [CLIP code and paper](https://github.com/openai/CLIP)

35. **Depth and 3D inspection.** Import calibrated stereo pairs, depth maps, or point clouds with units and coordinate-frame metadata. Show linked image and 3D selections, then export the selected points or measured dimensions. **Accept when** a calibrated fixture reproduces known distances and an inconsistent frame or unit is flagged before evaluation.

36. **Plugin SDK.** Give external importers, operators, and model adapters versioned manifests, typed inputs and outputs, permission declarations, and a fixture harness. **Accept when** a third-party sample runs against a documented SDK version and an incompatible plugin cannot take down the workspace.

37. **Resource-aware job scheduling.** Expose device memory estimates and CPU, GPU, and storage limits for concurrent training, indexing, and inference jobs. Support deterministic retries, worker leases, and local or explicitly configured remote workers. **Accept when** a stopped worker can be replaced without duplicate outputs and the queue preserves the selected resource limit.

38. **Team workspaces.** Add role-based assignments, offline review queues, and revision-aware sync for distributed labeling and experiments. **Accept when** concurrent edits produce a visible conflict, a reviewer can resolve it with keys, and both revisions remain traceable.

39. **CLI and API workflow parity.** Give each supported recipe a durable machine-readable configuration and a scripted path for import, evaluation, and export. Emit structured errors, artifact IDs, and progress events. **Accept when** a CLI replay of the desktop workflow produces the same dataset hash and evaluation manifest on the same environment.

40. **Reviewable redaction.** Add an opt-in redaction pass for sensitive regions before an image bundle or stream clip is shared. Preview the exact outputs and log the source and transformation locally. **Accept when** a fixture export contains the expected redactions, filenames and metadata follow the chosen rules, and the source file remains available locally.

## First GeoAI exercise

1. Open a project containing a north-up image with known rectangular WGS84 bounds. A small PNG or JPEG exported from a GIS tool works for the first exercise.
2. In **GeoAI map**, select the image, enter its west, south, east, and north edges, and save the placement. Use the map’s arrow keys to pan and **+** or **−** to zoom.
3. Toggle saved labels and imagery. Select a registered detector and run it, or choose **Demo detector** to exercise the workflow with generated detections.
4. Export **GeoJSON**. Compare the footprint and an identifiable saved shape with their known coordinates. Prediction features include the execution mode and, for registered models, the model version.

Use **Import georeferenced raster** for a GeoTIFF or an image and world file. Use **Search imagery catalog** to query Earth Search by default. For a reproducible live check, use collection `sentinel-2-l2a`, March 1 to March 8, 2025, and bounds west −7.656, south 33.574, east −7.651, north 33.579. Select the visual asset and review the license shown by the catalog. Configure a different provider with the backend settings `STAC_CATALOG_URL` and `STAC_ASSET_HOSTS`. [Earth Search documentation](https://github.com/Element84/earth-search)

The standard Linux package runs the demo detector. Registered models require an ML-enabled Python backend. Natural Earth land geometry and local raster import are available offline. The raster importer produces an RGB or grayscale map image with transparency up to 2,048 pixels on its longest edge. Multispectral analytics, full-resolution tiling, and antimeridian-spanning rasters remain separate work. [Natural Earth land data](https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-land/) · [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/)

## Intake manifest example

In **Labeling → Import folder or ZIP**, expand **Source and split details**, attach this JSON, and choose the matching image files, folder, or archive. Paths match names as they appear in the intake preview.

```json
{
  "version": 1,
  "source": "Roof inspection flight",
  "license": "CC-BY-4.0",
  "capture_group": "site-a",
  "files": {
    "flight-02/frame-001.png": {
      "capture_group": "site-b",
      "split_hint": "validation"
    }
  }
}
```
