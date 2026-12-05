# VisionStudio Rust migration and computer vision roadmap

VisionStudio should help someone turn a folder of images into an evaluated model. The workflow is **import → label → check → train → inspect → deploy**. Each stage should explain what it needs, show what happened, and preserve enough evidence to repeat the result. Keyboard operation is part of the definition of done for each stage.

The [prioritized product backlog](product-backlog.md) tracks implementation order and verification.

## Architecture and migration

| Layer | Responsibility |
| --- | --- |
| Rust desktop, `apps/native` | Native egui/eframe application. Own navigation, focus, command palette, review canvas, data previews, job controls, and experiment views. Keep image decoding and service calls off the UI thread. |
| Rust engine, `crates/studio-engine` | Own projects, media import, image cache, label schema and geometry, annotation revisions, interchange, dataset snapshots, and the CVAT adapter. Start with SQLite for local workspaces and a versioned manifest for interchange. |
| Python ML and MLOps, `services/api` | Own Albumentations execution, model inference and training, evaluation, embeddings, GPU jobs, model registry, experiment tracking, export and benchmarking. Python receives immutable dataset manifests and writes job and model records in its own store. |
| CVAT Community | Run a pinned self-hosted CVAT release as a separate annotation application. Rust launches the job and exchanges data through the published API. CVAT owns working edits inside a job. A completed import becomes a new Rust annotation revision. |

The native explorer reads the legacy SQLite catalog and previews local JPEG, PNG, and WebP images with box and polygon overlays. It offers a searchable command palette and configurable shortcuts. New or imported Rust workspaces also support creating projects, maintaining labels, and resumable media ingestion. The CVAT connector checks accounts, opens jobs, and persists task upload recovery state. A [CVAT v2.82.0 source patch](../infra/cvat/README.md) adds a tested keyboard geometry panel, with the full upstream build and live deployment checks still open. Run `cargo run --locked -p vision-studio-native` from the repository root, or pass the workspace directory after `--`. To check catalog access without a desktop session, run `cargo run --locked -p vision-studio-native -- --check`. The workspace needs its existing `vision_studio.db` and `storage/` directory. See the [product backlog](product-backlog.md#tested-work-and-remaining-checks) for migration commands and test status. Reviewed, revisioned annotation imports are available through the [Rust CLI](cvat-annotation-sync.md). Automatic CVAT synchronization, its native conflict dialog and the Python job UI remain subsequent migration work.

| Cutover gate | Evidence before advancing |
| --- | --- |
| Read parity | Check project and media counts, class IDs, geometry, and asset hashes against a copy of a real legacy workspace. Document missing files, unsupported records, and absolute paths that need remapping. |
| Rust write ownership | Freeze legacy workspace writes during export. Import through a transaction into a new schema, validate counts and references, and switch the app to that database only after the checks pass. Retain the original database and storage as the rollback point. Provide an explicit export of post-cutover changes before switching back. |
| Python boundary | Publish versioned OpenAPI fixtures for augmentation, training, inference, metrics and registry. Job submissions include an idempotency key, manifest digest, recipe version and artifact root. Python returns a durable job ID and structured events with sequence numbers, terminal states and retryable error codes. Test reconnect and event replay, stale versions, worker crash and cancellation. |
| Desktop cutover | Rehearse upgrades on existing SQLite and PostgreSQL exports. Verify the entire import-to-prediction workflow, keyboard behavior, data parity, signing and installers on each advertised OS before retiring Electron. Put legacy workspace routes into read-only compatibility mode when Rust becomes the writer. |

Inventory current React views and FastAPI routes against these gates. Move project, media and annotation routes as a unit so class and asset IDs stay consistent. Keep existing Python routes available while the Rust job client gains parity with recipe previews, run cancellation and metrics, inference feedback, and the registry. Label simulated training, inference or export results explicitly wherever they are used for demos and tests.

Framework accessibility support exposes UI semantics. Each control, including canvas alternatives, still needs an explicit focus and keyboard path. [eframe documentation](https://docs.rs/eframe/latest/eframe/)

## Keyboard contract

- Every supported action has a discoverable path through Tab, Shift+Tab, arrows, Enter, and Escape. Add a searchable command palette, visible focus, shortcut hints, remapping, collision warnings, and profiles for different layouts. Restore focus after dialogs, imports and errors. Ignore canvas hotkeys inside text fields and during IME composition.
- Annotation must support choosing a class, navigating images, placing and editing boxes and polygon vertices, saving, undoing, and reviewing using the keyboard alone. A focusable coordinate panel gives users a precise way to inspect and edit geometry. Offer a keyboard crosshair for spatial work and named objects for navigation. Keep status and object type available as text.
- Test scripted keyboard-only flows with no mouse or touch events. Include QWERTY and AZERTY layouts, reserved OS and browser combinations, repeat keys, and modal focus trapping and return. Check screen reader names and announcements separately on each supported desktop platform. Test CVAT in the pinned browser and release combination.

## 30 features in delivery order

### Wave 1 · Native foundation

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 1 | Native workspace explorer | Open the legacy catalog in Rust, browse projects and images, and preview geometry. Add a workspace picker, search, and a virtualized list for large catalogs. Accept when a 10,000-image fixture can be searched and browsed from the keyboard and its source data stays byte-for-byte intact. |
| 2 | Project and schema wizard | Offer guided detection, segmentation and classification templates with sample labels, editable names, and task-specific hints. Preserve stable class IDs through renames and require an explicit mapping before merging or retiring a class. Accept when a new user can create and reopen a project without a mouse and existing labels survive a class rename. |
| 3 | Resumable media ingestion | Add folder and archive import with a dry-run manifest, content hashes, EXIF orientation, and per-file outcomes. Stage bytes before committing metadata. Accept when cancelling and retrying an import creates one asset per chosen file identity and corrupt files are reported individually. |
| 4 | Command palette and keyboard profiles | Give all Rust views a shared action registry with scoped bindings, modifier normalization and configurable shortcuts. Surface conflicts before saving. Accept when every primary action is reachable from the palette or normal tab order and layout tests cover rebinding and IME input. |
| 5 | Recoverable workspace migration | Export legacy SQLite or PostgreSQL workspaces into a versioned interchange format. Import into a separate Rust-owned store and report row counts, media hashes, orphaned references and class mappings. Accept when an interrupted migration can be retried, corrupt references are surfaced, and the legacy copy can be reopened. |

### Wave 2 · Annotation and review

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 6 | CVAT Community integration | Configure a local or organization-controlled CVAT server, check its version and credentials, create project and image tasks, then open the job in the browser. Store credentials in the OS keyring and reconcile timeouts using saved task and request IDs. Accept when a box and polygon task can be opened and imported twice without duplication. |
| 7 | Keyboard-only CVAT canvas | Ship a small, pinned CVAT UI patch with scoped shortcuts and a focusable geometry editor. Arrows move a crosshair, Shift accelerates, Enter places a vertex, Backspace removes the last vertex, and named commands finish, save or cancel. Expose numeric coordinates for boxes and polygon vertices. Accept when a tester creates and edits both shapes, assigns a class, saves, and advances to the next image without pointer input. |
| 8 | Revisioned annotation sync | Persist mappings from workspace media and class IDs to CVAT frame and label IDs. Record the common baseline and show a three-way conflict preview on concurrent edits. Preserve unsupported shapes in the source payload and report them. Accept when two conflicting edits require an explicit resolution and box and polygon round trips preserve geometry within one pixel. |
| 9 | Review queues and labeling guides | Add definitions, examples and ambiguous cases per class. Route items through draft, submitted, accepted and needs-changes states, with reasons and history. Accept when reviewers can filter, jump to the next issue, compare revisions, and accept or return a task by keyboard. |
| 10 | Assisted labeling with provenance | Request Python detector proposals and prompt-based segmentation through the existing ML boundary. Record model revision, thresholds and each reviewer decision. Provide a keyboard target and numeric point input for positive and negative prompts. Accept when suggestions stay drafts until accepted and rejected suggestions never enter an approved training snapshot. |

### Wave 3 · Dataset quality and preparation

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 11 | Label and media quality checks | Validate bounds, degenerate polygons, missing classes, corrupt images and likely duplicates. Add per-rule thresholds, severity and a jump-to-item command. Accept when seeded failures are found and a dismissal records its reason and rule version. |
| 12 | Leakage-safe splits | Support grouped splits by scene, video, source or capture session. Flag near-duplicates across partitions, report class coverage, and persist the seed and assignments. Accept when a fixture with repeated frames never leaks a group into two splits and rerunning produces the same manifest digest. |
| 13 | Dataset snapshots and diffs | Create immutable manifests containing content hashes, reviewed label revisions, split assignments and export schema. Show added, removed and changed assets and labels in a navigable diff. Accept when edits to the live workspace leave a prior snapshot and its exported labels intact. |
| 14 | Augmentation recipe lab | Keep Albumentations execution in Python. In Rust, give each transform a keyboard-editable parameter form and render paired image and label previews. Accept when a fixed seed reproduces the preview and a batch summary reports clipped or discarded labels by class. |
| 15 | Dataset format interchange | Add guided COCO, YOLO, CVAT, Pascal VOC and LabelMe conversions with declared geometry coverage. Show class mapping, unsupported attributes and coordinate precision before import or export. Accept when round-trip fixtures preserve supported data and unsupported data has a visible per-item outcome. |

### Wave 4 · Training and evaluation

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 16 | Python job service and Rust job center | Put job state, logs, progress and cancellation behind versioned Python endpoints. Persist submitted jobs and terminal events, resume the Rust event stream after reconnect, and store sanitized crash diagnostics. Accept when restarting either side neither duplicates a submission nor loses terminal state. |
| 17 | Guided baseline training | Offer CPU smoke-test and GPU baseline presets with hardware and dataset preflight, resource limits, and plain-language errors. Submit an immutable snapshot and exact augmentation recipe to Python. Accept when the selected data and recipe drive the run and missing weights or runtimes produce a clear error with a recovery action. |
| 18 | Repeatable experiments | Store config, package versions, runtime, random seeds, hardware and model hashes in Python experiment records. Link each model to the exact train and evaluation manifests. Accept when the replay command resolves the original inputs and reports environment drift before starting. |
| 19 | Evaluation and error explorer | Report per-class AP, precision, recall, confusion, confidence slices and representative false positives and misses. Link results to keyboard-selectable images with overlays. Accept when Python metric outputs match reference fixtures and every selected result can be traced to the evaluated sample and model revision. |
| 20 | Budgeted hyperparameter search | Run persistent Optuna studies in Python with a time and trial budget, optional pruning, fixed data splits and seeded comparisons. Show cost and validation performance in Rust. Accept when a stopped study resumes without duplicate trials and the test split remains held out. |

### Wave 5 · Research and dataset improvement

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 21 | Active learning queue | Rank unlabeled samples by uncertainty and diversity. Let reviewers inspect selection reasons, skip irrelevant cases, and start a new CVAT batch. Accept when equal annotation budgets can compare active sampling with a seeded random baseline on a frozen holdout. |
| 22 | Local image and text retrieval | Keep perceptual matching for duplicates and add a Python image–text model for query-based retrieval. Index embeddings by model and asset hashes. Accept when curated query relevance beats the existing hash-based text baseline and the index invalidates on model revision changes. |
| 23 | Synthetic and rare-class data builder | Compose foregrounds and backgrounds with auditable placement, occlusion and generated labels. Track source permissions and isolate synthetic samples from the real holdout. Accept when the same seed reproduces the batch and a controlled experiment reports class-level gains and failures. |
| 24 | Video tracking and frame selection | Select diverse frames from clips, propagate boxes or masks in Python, and send low-confidence spans to CVAT for review. Keep track IDs, frame timestamps and occlusion state. Accept when a tester can step and correct keyframes with keys and failed tracks never silently enter the approved dataset. |
| 25 | Annotator agreement and adjudication | Support blinded double annotation with IoU matching, class agreement and unmatched-object counts. Let a reviewer resolve mismatches using the keyboard. Accept when fixture scores match hand-calculated values and adjudication retains both originals and the selected revision. |

### Wave 6 · Deployment and operations

| # | Feature | Implementation and acceptance |
| --- | --- | --- |
| 26 | Measured model export and benchmarks | Start with ONNX, then add target runtimes per measured need. Python validates exported outputs, runs warmup and repeated inference, and records device, input shape, p50/p95 latency, throughput, artifact size and accuracy delta. Accept when an unavailable runtime produces a visible unavailable status and every reported measurement links to a real run. |
| 27 | Model promotion with release evidence | Track candidate, staging and production states in Python, backed by evaluation evidence and an audit trail. Allow a keyboard-driven promotion review and rollback to a prior version. Accept when a failed acceptance check blocks promotion and rollback restores the previous target. |
| 28 | Inference playground and batch scoring | Run selected images or folders with versioned confidence thresholds and report per-file failures. Support keyboard comparison of two models and export of reviewed predictions as drafts. Accept when a cancelled batch can resume and every result identifies the model and parameters. |
| 29 | Edge bundles and camera diagnostics | Package verified model binaries, preprocessing configuration and a runnable sample for a supported target. Separate local camera snapshot tests from deployment benchmarks and report reconnect errors. Accept when a clean target device runs the sample and reproduces expected outputs within a declared tolerance. |
| 30 | Guided onboarding and release checks | Ship a small licensed tutorial dataset with a keyboard walkthrough from import through prediction, plus a diagnostic view for runtimes, storage, CVAT and the Python worker. Accept when first-time testers can finish without outside instructions and release CI exercises installation, upgrade, keyboard flows and data recovery. |

## CVAT delivery gates

Use CVAT Community's published task and job APIs. Create tasks, upload image batches, persist asynchronous request IDs, and use job metadata to resolve frame ordering before importing annotations. Pin the server release and the matching keyboard patch. Provide a shortcut reference inside the job and a keyboard path back to VisionStudio using the OS window switcher. Use a local or explicitly configured server, and show the destination before uploading images. Track attribution and upstream changes for the patched build. [Community edition](https://docs.cvat.ai/docs/products/community/) · [License overview](https://docs.cvat.ai/docs/getting_started/overview/) · [Task API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/tasks-api/) · [Job API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/jobs-api/) · [Request API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/requests-api/)

CVAT has configurable shortcut scopes. Its documented manual polygon workflow uses pointer input to place or edit vertices. Validate the patched canvas with a real task and scripted key presses before advertising keyboard-only annotation. Budget a patch rebase and repeat the keyboard test on every CVAT upgrade. [CVAT shortcuts](https://docs.cvat.ai/docs/getting_started/shortcuts/) · [Polygon drawing](https://docs.cvat.ai/docs/manual/advanced/annotation-with-polygons/manual-drawing/)

## Research and release evidence

Use frozen project-level splits and compare each model-assisted feature against its simplest credible baseline. For labeling, measure time per **accepted** image, correction rate, and agreement by class on the same representative sample. Evaluate SAM 2 for image and video prompts against the current GrabCut-based workflow before choosing a default. For active learning, compare performance against equal human labeling time and report results across seeds. For model deployment, hold the model, input size, dataset and device constant when comparing runtimes. Save the input manifests and results with each experiment so another engineer can repeat the measurement. [SAM 2 upstream](https://github.com/facebookresearch/sam2) · [Ultralytics benchmark modes](https://docs.ultralytics.com/modes/)

Pair the CVAT integration and canvas work (#6–#8) in a single pilot. Complete dataset snapshots (#13) and the durable job boundary (#16) before guided training (#17). Release each feature after its acceptance checks pass, including the keyboard workflow. Pilot the connected Rust–CVAT–Python loop on a copy of a real workspace before switching the default desktop launcher. Validate first-time use, data recovery, and model quality as separate outcomes.
