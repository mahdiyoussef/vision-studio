# Electron ML execution and QA

Training and inference default to real execution. The Training Console and Inference Playground offer explicit demo controls. Training history keeps its execution mode across restarts. Older rows with unknown provenance are marked unverified. [Electron feature backlog](electron-feature-backlog.md)

Demo training emits sample metrics without producing a checkpoint. Demo inference is preview-only. The API only accepts predictions issued by real inference on the same stored image, within 15 minutes and during the issuing backend process. Retrying the same request reuses its annotation IDs. Saved predictions enter the image as model-generated pre-labels. The registry checks run provenance and checkpoint availability before registration or production promotion.

In **MLOps & Explorer**, choose a completed real run and select **Measure ONNX on CPU**. The backend verifies the frozen dataset and checkpoint, publishes a run-specific ONNX artifact, and evaluates that artifact in ONNX Runtime. The benchmark uses batch size one. Mean per-image latency includes image decoding, preprocessing, inference, and postprocessing after warm-up.

The report stores checkpoint, dataset and export SHA-256 digests, the runtime, and the validation image count. It calculates 101-point interpolated precision–recall at IoU 0.50 and mean average precision across IoU thresholds 0.50 through 0.95. Only classes with validation labels contribute to mAP. The confusion matrix and image error list use confidence 0.25 and IoU 0.50. The labeling link opens the current project image alongside error counts derived from its frozen snapshot.

Stage the registered model, then promote it after measuring a benchmark. Production changes compare the current checkpoint and the saved ONNX artifact against the evaluation hashes and record the evaluation ID. The **Model card** shows the run, hashes, metrics, and stage history. **Restore previous Production model** rechecks the archived version and records the rollback.

## Regression coverage

| Layer | Evidence |
| --- | --- |
| API and data | The suite uses disposable SQLite catalogs and storage. It checks restored catalog schema, artifact-free demo runs, wrong-image rejection, measured and historical benchmark records, evaluation-gated promotion, corruption rejection, and rollback history. |
| Metrics and engine | Unit tests cover duplicate predictions, class mismatches, IoU thresholds, missing validation labels, checkpoint integrity, CPU inference routing, and one metrics point per training epoch. |
| Real CPU acceptance | Ultralytics 8.3.230 and PyTorch 2.7.1+cpu trained a YOLOv8n detector for one epoch on six labeled images. ONNX 1.23.2 and ONNX Runtime 1.31.0 loaded the export and evaluated the two frozen validation images. Raw detector predictions for a fixed input matched the checkpoint within relative and absolute tolerances of 0.001. The API then promoted the registered model. |
| React | Tests cover explicit demos, stale prediction clearing, measured results, validation image links, rollback confirmation and errors, and guided project setup. |
| Browser and API | The Chromium smoke test uses the Electron renderer with a live FastAPI server, fixtures in a temporary workspace and ephemeral ports. It checks the keyboard path for real-unavailable and explicit demo inference, then confirms the image has no saved annotations. |

Run the API suite with a fresh catalog and storage directory. The Alembic tests use the repository’s migrations through the temporary workspace link.

```bash
repo="$PWD"
qa_dir="$(mktemp -d /tmp/visionstudio-api-qa.XXXXXX)"
ln -s "$repo/infra" "$qa_dir/infra"
(
  cd "$qa_dir"
  NO_ALBUMENTATIONS_UPDATE=1 PYTHONPATH="$repo" \
    DATABASE_URL="sqlite+aiosqlite:///$qa_dir/vision_studio.db" \
    "$repo/.venv/bin/python" -m pytest -q "$repo/services/api/tests"
)
```

Run renderer tests and type checks from the repository root. The browser smoke test uses Playwright’s Chromium by default. An installed Chromium binary can be selected with `VISIONSTUDIO_TEST_BROWSER_PATH`.

```bash
npm run test:frontend
node_modules/.bin/tsc --noEmit -p apps/frontend/tsconfig.json
node_modules/.bin/tsc --noEmit -p apps/desktop/tsconfig.json
npm run test:e2e:ml
```

To reproduce the real CPU run, install the optional Ultralytics, CPU PyTorch, ONNX and ONNX Runtime packages in the Python test environment. In the disposable catalog command above, set `VISIONSTUDIO_TEST_REAL_CPU=1` and select `services/api/tests/test_real_cpu_round_trip.py`. The test trains from the architecture supplied by Ultralytics. It uses generated images and needs no pre-trained weights. The core Electron package uses the bundled demo and workspace workflows. Real training and evaluation use the development Python backend with the optional ML dependencies.

With the same optional runtime, `VISIONSTUDIO_TEST_REAL_CPU=1 npm run test:e2e:training` runs the real CPU restart check. It kills the API after a saved epoch and verifies ordered replay, the original run ID and frozen dataset, and the new attempt’s checkpoint. [Recovery test](../tests/e2e/training-recovery.mjs)

## Open acceptance checks

- Build and test the ML-enabled package on supported operating systems, then exercise real CPU interruption and recovery using its bundled backend.
- Verify signed Windows and macOS packages and additional supported inference devices.

## Annotation interchange and inference jobs

Import the source images, then open **Import COCO annotations** in Labeling Studio. Preview the JSON, map each source category to a project label, and preview again after changing a mapping. The report lists duplicates and skipped shapes by image. Applying the reviewed import appends supported boxes and single-part polygons. A change to the saved labels or preview inputs requires another preview.

Open **Inference Playground → Open inference jobs** to create a job for selected project images, frames sampled from a video, or a bounded number of captures from a configured camera. Pause after the current item, then select the saved job to resume. Results include the exact image bytes used for each saved overlay. Resuming a camera job preserves completed captures and samples new frames from the current stream.

The Linux Electron test exercised keyboard import, batch restart, and the side-by-side layout with fixed comparison predictions. The API suite checked saved cursor retries, checkpoint and image changes, actual AVI decoding and frame sampling, and recovery when a loopback camera stream became available. The opt-in CPU test processed a saved image batch using the model it trained through the API. [API tests](../services/api/tests/test_inference_jobs.py) · [CPU test](../services/api/tests/test_real_cpu_round_trip.py) · [Electron test](../tests/e2e/packaged-desktop.mjs)
