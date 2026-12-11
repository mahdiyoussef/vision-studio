# Vision Studio Electron test strategy

### 1. Executive summary

Protect the local image-to-model workflow from data loss, dataset leakage, and incorrect model promotion. Run fast renderer, desktop, and API checks on every pull request. Use packaged Electron and real CPU checks for release decisions. The [feature backlog](electron-feature-backlog.md) records shipped workflows and open acceptance, and the [improvement backlog](electron-improvement-backlog.md) tracks planned capabilities.

### 2. Scope and objectives

Cover the Electron main process and preload, React renderer, Python API, local catalog and files, CPU ML variants, and the desktop-facing CVAT and camera integrations. Supported release targets are the installer and archive combinations advertised for Windows, macOS, and Linux. The strategy assumes a small team and release-candidate-driven scheduling because the repository provides no staffing or release calendar. In the first quarter, require the application CI checks and capture a baseline. In the following quarter, collect fresh packaged evidence for every advertised P0 workflow and supported target.

### 3. Test levels and types

| Level | What to verify | Owner role | Frequency |
| --- | --- | --- | --- |
| Unit and component | Annotation geometry and history, keyboard focus, mode labels, error states, split invariants, metric reference fixtures | Renderer and API maintainers | Every PR |
| Integration | FastAPI through SQLite and files, Electron child-process supervision, restart and cancel behavior, interchange and migrations | API and desktop maintainers | Every PR |
| Packaged E2E | Real entry points for labeling, recovery, promotion and offline GeoAI with isolated app-data profiles | Desktop maintainer | Main-branch smoke, nightly and release |
| Exploratory and hardware | Native dialogs, OS scaling, screen-reader and keyboard behavior, cameras, installer signing, upgrade and uninstall | Release owner | Each applicable release |

### 4. Test pyramid

The branch has 89 renderer assertions and 10 desktop checks, with Python endpoint and service checks and a small set of packaged scenario scripts. Renderer component and Python suites mix levels, so count cases by their dependencies before computing a baseline ratio. As a planning target for the next 40 new cases over two quarters, allocate 28 unit or component cases, eight integration cases, and four packaged journeys (70%, 20%, 10%). Keep geometry validity, hash checks and policy boundaries in lower layers. Use E2E for scenarios that depend on process, packaging, native keyboard focus or runtime behavior.

### 5. Risk assessment

Score impact and likelihood from one to five. Treat 15–25 as critical, 10–14 as high, 5–9 as medium and 1–4 as low. Scores are planning estimates until defect and failure history is available.

| Risk | Impact × likelihood | Primary evidence |
| --- | --- | --- |
| Irrecoverable catalog, media or draft loss | 5 × 4 = 20 | Populated-profile upgrade and forced-restart rehearsal with backup and hash checks |
| Leakage or invalid promotion | 5 × 3 = 15 | Frozen split and review invariants, measured holdout, artifact integrity and policy checks |
| Installer starts without a working bundled runtime | 5 × 3 = 15 | Target-platform clean install, offline launch and real CPU acceptance |
| Keyboard users cannot complete labeling or recovery | 4 × 3 = 12 | Role-based component assertions and packaged keyboard acceptance |
| Interchange, camera or geospatial output is incorrect | 4 × 3 = 12 | Known fixtures, format round trips, stream reconnect, and a geospatial control point |

#### Acceptance by feature

| Backlog | Exercise | Required evidence |
| --- | --- | --- |
| P0 · 1 Real and demo results | Train a small detector and infer on an archived image. Repeat with demo selected, unavailable runtime and failed export. | Real checkpoint and loadable ONNX with recorded hashes. Demo outputs stay out of the registry and persisted annotations. Failed export leaves the published artifact state consistent. |
| P0 · 2 Installation and recovery | Install offline, retry a failed launch with the keyboard, and upgrade a backed-up populated catalog. Shut down and uninstall using each supported package. | Project, media and annotation retention through upgrade. Startup errors remain actionable, and shutdown stops the managed backend. |
| P0 · 3 Keyboard labeling and mouse labeling | Draw, edit, undo, redo and save boxes and polygons using the keyboard. Exercise shortcut remapping, focus, save-and-next, all six mouse shape types and LabelMe export. | Saved coordinates and class IDs match the fixture after reopening. Export geometry matches format rules, and dialogs return focus. |
| P0 · 4 Annotation revisions and review | Race two saves, restart with a draft, approve a suggestion, then edit it. Attempt snapshot creation and strict training export with each revision. | Draft recovery, stable IDs, stale-write rejection and auditable approval history. An unapproved suggestion stays out of newly captured training inputs. |
| P0 · 5 Frozen data | Capture duplicates and capture sequences, then alter the live media, labels and recipe. Open changed records through the dataset diff. | Grouped images stay in one split, archived bytes and labels still match their hashes, and the seeded recipe applies to the training split. Diff links open the intended image and annotation. |
| P0 · 6 Training recovery | Kill the API after a persisted epoch, reconnect, replay missed events, and cancel a separate run. Repeat in the ML-enabled package. | Same run ID and input hashes, ordered event replay, a checkpoint from the recovered attempt, and durable cancellation. |
| P0 · 7 Settings and maintenance | Restart after choosing an export folder and training device. Rename and merge labels with a populated project. | Native picker works, preferences persist, affected-image preview matches the merge, and saved annotations retain valid class references. |
| P1 · 8 CVAT | Draw box and polygon in pinned CVAT, import with a read-only token, reload the task link, and try importing against a stale revision. | Coordinates and task association survive reload. Conflicts preserve current annotations. |
| P1 · 9 Media and COCO interchange | Interrupt a folder and ZIP import and resume from the packaged app. Preview, remap and reimport a COCO fixture with duplicates and skipped annotations. | Completed items remain present once, counts reconcile, and imported boxes and polygons round trip within documented format precision. |
| P1 · 10 Quality and augmentation | Use duplicate images, out-of-bounds boxes and polygons. Dismiss a finding, reopen the affected image, then repeat a seeded augmentation preview. | Finding links work, dismissal reason and rule version persist, and label counts and transformed overlays agree with the known geometry. |
| P1 · 11 Evaluation and inference explorer | Evaluate frozen validation inputs, resume image jobs, decode video, and retry unavailable streams. Compare two registered real models in the package. | Known metric and per-image errors match fixtures. Saved overlays correspond to captured inputs and model, and resume does not duplicate completed items. |
| P1 · 12 Promotion and onboarding | Follow guided setup with the keyboard. Measure, stage and promote a verified model, alter an artifact, and exercise rollback. | Setup reaches the core workspaces. Promotion honors evaluation and hashes, and the model card records stage changes and audited rollback. |
| P2 · GeoAI | Disconnect network access, pan and zoom, place and remove overlays, restart, and export a known landmark. Run a registered detector when the runtime ships. | Offline map remains usable and exported longitude and latitude match the control point within fixture tolerance. Saved placements survive restart. |
| API errors and desktop interface | Send invalid geometry and oversized bodies, corrupt a training event, interrupt a save, and check workspaces at 1024 and 1440 px. | Stable error codes, matching request IDs, preserved drafts, accessible recovery, visible focus and offline fonts. |

Track semantic-search relevance on labeled queries and camera snapshot recovery on representative hardware. Give research workflows acceptance cases when they have a supported renderer entry point and measurable results.

### 6. Environment strategy

| Environment | Data and execution |
| --- | --- |
| Local and PR CI | Generate small fixtures with fixed seeds. Run suites on an ephemeral SQLite catalog and media root. Retain build logs and test results. |
| Packaged acceptance | Use an isolated Electron profile, clean and populated catalogs, and the actual candidate binary on each target OS. Verify the demo and ML profiles against their advertised features. |
| Real ML and external integrations | Pin CPU PyTorch, Ultralytics, ONNX and ONNX Runtime. Check CVAT against its pinned deployment and test cameras on representative hardware. Record the device, driver, codec and runtime. |

### 7. Tool selection

Score each tool for its assigned layer from one to five using stack fit (50%), reuse (30%), and failure diagnostics (20%). Scores reflect the repository's current setup.

| Layer and tool | Fit | Reuse | Diagnostics | Weighted |
| --- | ---: | ---: | ---: | ---: |
| Renderer · Vitest | 5 | 5 | 4 | 4.8 |
| Renderer · Jest | 3 | 2 | 4 | 2.9 |
| Desktop subprocess tests · Node test runner | 5 | 5 | 4 | 4.8 |
| Python API and real CPU acceptance · pytest | 5 | 5 | 5 | 5.0 |
| Packaged app · Playwright Electron | 5 | 5 | 4 | 4.8 |

Vitest reuses Vite resolution and React test setup. Jest can independently run targeted JavaScript regressions. pytest reuses the API's async client, temporary storage, and real CPU fixture. Playwright drives the Electron binary with accessible locators, isolated profiles, and state-based waits. Use traces and screenshots for packaged failures where they are available and keep traces containing session or catalog data private.

### 8. Entry and exit criteria

| Level | Entry | Exit |
| --- | --- | --- |
| Unit and component | Contracts and fixture expectations are known | Changed behavior and error paths pass, TypeScript builds, and assertions use stable user-facing behavior |
| Integration | Isolated database and required runtime are available | Main success, failure and recovery paths pass with persisted state checked |
| Packaged E2E | Candidate binary, target OS and disposable profile are ready | Applicable P0 workflows pass with their expected artifacts and state after restart |
| Release | Candidate metadata and backup/restore fixture are available | Every advertised target and capability has fresh evidence with zero unresolved critical or high-risk defects in those workflows |

### 9. Quality gates

| Stage | Pass criteria |
| --- | --- |
| PR | Electron renderer, desktop and API checks and renderer build are green in [CI](../.github/workflows/ci.yml). |
| Merge | The PR checks pass on the merge revision and the packaged Linux smoke passes when the app shell, catalog or packaging changes. |
| Nightly | The packaged core smoke and CPU train/recover/evaluate paths pass with zero unexplained skips. Record failures against the tested artifact and runtime. |
| Release | Sign and test the applicable packages. Require all P0 checks on advertised targets, a passing upgrade rehearsal, and appropriate device and integration evidence for advertised capabilities. |

The PR workflow is defined in the repository. Run the other gates manually until their automation is wired. Cache npm and pip dependencies. Measure runtime before adding shards. Keep heavy runtime and external hardware checks outside the quick feedback loop. Run commands and prerequisites are in [Electron installation QA](electron-desktop-install.md) and [ML QA](electron-ml-qa.md).

### 10. Metrics

| Metric | Definition | Initial target | Cadence |
| --- | --- | --- | --- |
| PR feedback | Time to all Electron PR check results, p95 | Under 15 minutes | Weekly |
| P0 release evidence | Passed applicable checks divided by advertised P0 checks per target | 100% | Each candidate |
| Test flakiness | Non-deterministic failures divided by completed runs | Under 2% after 50 runs | Weekly |
| Critical escapes | Released incidents involving data loss, leakage or incorrect promotion | Zero | Each release |
| New case distribution | Unit/component, integration and packaged case ratio | 70:20:10 across the next 40 cases | Monthly |

### 11. Timeline and milestones

- **Quarter 1, weeks 1–4.** Land and require the three Electron suites and renderer build. Baseline timing, retry outcomes and test counts.
- **Quarter 1, weeks 5–12.** Exercise the CPU package and catalog recovery on Linux. Add the remaining packaged acceptance scenarios for the highest risks and start collecting nightly evidence.
- **Quarter 2.** Run clean install, upgrade and real ML checks on supported Windows and macOS targets. Include physical camera and device claims in release acceptance. Review test distribution, failure causes and PR latency before changing CI parallelism.

### 12. Risks to the strategy

Release evidence depends on access to signed artifacts, operating systems and target hardware. Assign the release owner to record missing cells explicitly. Watch dependency drift by keeping installer pins in PR CI and periodically exercising the development dependency set. Generated fixtures keep checks repeatable. Use a populated, sanitized workspace rehearsal to find failures that small fixtures miss.

### 13. Revision history

Owner: Vision Studio desktop maintainer role. Review quarterly or after a data-loss incident, release-policy failure, or new advertised platform.

| Date | Revision |
| --- | --- |
| 2026-12-08 | Initial feature backlog audit and feature acceptance matrix |
| 2026-12-11 | Updated for the branch's ML packaging and holdout path. Added risk, ownership, proposed quality targets and CI gates. |

#### Branch verification · December 11, 2026

The review used branch `codespace-verbose-eureka-v579jgw5r6gh56x` at `69d8899` with the compatibility and acceptance updates in this workspace.

| Check | Result |
| --- | --- |
| React renderer and production build | 89 Vitest cases passed, and the renderer built successfully |
| Electron main-process regressions | 10 cases passed with the native runner and with a temporary Jest adapter over the same assertions |
| Python API using installer pins | 152 pytest cases passed, including the opt-in real CPU round trip |
| Packaged Electron regression on Linux x64 | Keyboard labeling and COCO import, inference and demo training recovery, preferences, catalog upgrade, and draft and review safeguards passed. The smoke assertion now checks the branch's v2 dataset manifest. |
| Packaged ML on Linux x64 | The sandboxed Electron bundle trained on CPU, survived a close and reopen, evaluated ONNX on reserved holdout, and promoted with a recorded policy and artifact hash |
| Installer and platform acceptance | Signed Windows and macOS installs and populated-profile migration on those platforms remain open. Forced interruption during active real CPU training passed on packaged Linux. |

The branch changed precision–recall area computation from `np.trapz` to `np.trapezoid`, which broke the installer’s NumPy 1.26.4 pin. The update evaluates the same trapezoidal formula with array operations. The full API suite passed with NumPy 1.26.4 and a focused AUC check passed with NumPy 2.5.5. The default PR workflow now includes the Electron suites and builds the renderer. [Metrics implementation](../services/api/services/metrics_service.py) · [CI workflow](../.github/workflows/ci.yml) · [Packaged ML test](../tests/e2e/packaged-ml.mjs)

## Implementation plan for Electron and the Python API

The baseline runs below exercise a packaged Linux build and a live single-worker FastAPI process backed by SQLite. This reflects the desktop architecture. The plan also covers isolated renderer timing, live API saturation, recovery during writes and background jobs, and the Windows and macOS release matrix. Owner roles and suggested time boxes are planning estimates.

### Work packages and exit evidence

| ID | When and owner | Implementation | Exit evidence |
| --- | --- | --- | --- |
| QA-01 | First week · Desktop and API maintainers | Use reproducible media fixtures, disposable profiles and catalogs, pinned dependency sets, and versioned load parameters. Keep the regular Vitest, Node, and pytest checks in the PR workflow. Run the two bounded baseline scripts below. | One passing report per layer with commit, build profile, dependency versions, host, workload, and timed operation counts. |
| QA-02 | First two weeks · Renderer maintainer | Expand Playwright from the labeling baseline to import cancellation, draft recovery, dataset version and diff, training event updates, inference overlays, and offline GeoAI. Use role-based actions and state-based waits. Add isolated Vitest tests for event coalescing, stale responses, view cleanup, and keyboard edge cases. | Large-project flows finish with the correct image, revision, job, and focus. Renderer timing and long-task observations are recorded per workflow. |
| QA-03 | First month · API maintainer | Grow the live pytest suite with resumable import, annotation and review races, holdout and export integrity, and concurrent requests during running jobs. Keep schema, geometry, and threshold boundary cases in the lower-level suite. Use a paced load driver only for sustained load, with per-operation status and latency capture. | Independent writes and same-image conflicts preserve the catalog. Read and write latency, accepted work, intentional conflicts, unexpected errors and queue age are visible by stage. |
| QA-04 | First month · Desktop and ML maintainers | The Linux packaged ML scenario stops the bundled backend after a persisted epoch and recovers through keyboard retry using the same profile. Extend that acceptance to supported Windows and macOS targets and exercise disconnects during upload and save. Run real CPU training, evaluation and export while measuring UI and API responsiveness. | Recovery reuses the saved dataset and run identity, resumes or terminates according to the documented job contract, and leaves complete artifacts and ordered metrics. |
| QA-05 | Second month · Release owner | Add a scheduled Linux load and soak job after recording stable baselines. Use dedicated or equivalent runners for comparable timing. Add separate signed installer acceptance for Windows and macOS and verify claimed camera, video, CVAT and ML targets. | A comparison report is available for each target and build profile. Functional failures block release for the affected workflow. Owners review timing deviations and document any accepted trade-off. |

### Fixture and workload tiers

| Tier | UI and data shape | Backend load | Purpose and stop condition |
| --- | --- | --- | --- |
| Local baseline · implemented | 160 generated 320×240 PNGs in one project, 16 keyboard saves, 12 round trips between Labeling and Training, clean reopen | 96 generated 160×120 PNGs, 1 → 4 → 8 → 16 concurrent workers, eight iterations per worker, three separate eight-writer annotation races | Bounded regression and instrumentation. Each client request has a timeout. Re-read saved rows after the workload. |
| Daily scale · proposed | 1,000 media entries with sparse and dense labels, selected 4K frames and representative masks, plus a mixed sequence of import, label, training and search | Ramp 1 → 4 → 8 → 16 → 32 clients with two minutes at each plateau and a two-minute recovery stage. Use one live Uvicorn worker and SQLite. | Find the first repeatable latency or error increase, then measure recovery at the starting load. Run UI and API separately, then run one combined workload. |
| Sustained load · proposed | Repeated import and review, navigation and view switching, and a connected job panel for 30 minutes | Hold the highest stable daily tier for 30 minutes. Sample health, queue depth and storage. Repeat with the packaged CPU runtime and a fixed real detector fixture. | Reconcile catalog counts, artifact sizes and queue state when load ends. Compare the quiescent process and storage footprint across repeated cycles. |
| Release rehearsal · proposed | Clean install, upgrade from a populated profile, retire or merge labels, native folder picker, and recovery using keyboard only | Inject a single interruption at a persisted epoch, staged export, or published import boundary. Verify restore, cancellation and retry independently. | Verify the signed candidate on its target OS, preserve previous data and valid artifacts, and record any unsupported device or integration capability. |

Generate fixtures with fixed dimensions, seeds and known expected annotation locations. Use labeled 4K imagery and distinct masks or polygons in the next tier so the workload exercises rendering as well as row count. For memory comparisons take process tree readings after startup, during steady work, and after closing the active workspace and draining jobs. Compare successive cycles on the same host, with the same fixture and build. Keep performance data for core and ML-enabled packages separately.

### UI stress cases

| Workflow | Actions and pressure | Checks and measurement |
| --- | --- | --- |
| Startup, library and import | Start with both fresh and populated profiles. Import batches through the renderer, then quickly switch images and views while thumbnails load. Repeat for missing or rejected media and interrupted folder or ZIP imports. | Time launch to connected and import to visible library. Verify image count, stable current image, usable focus and cleanup of incomplete work. |
| Annotation canvas and review | Save and advance across a large list, undo and redo dense edits, zoom and pan large images, and race a stale writer. Reopen with an unsaved draft, then approve and edit the same revision. | Time action to saved badge and next-image focus. Compare persisted geometry and IDs. Check zero lost edits or wrong-image saves. |
| Training and inference | Keep progress and overlay views open during sustained editing and import. Reconnect the training stream, switch jobs rapidly, and cancel in a separate case. Compare predictions for two known inputs and a fixed model. | Measure input-to-visible-update delay and renderer long tasks over 50 ms. Verify current job and image identity, monotonic replay, durable cancellation and no unhandled page errors. |
| Dataset, registry, and GeoAI | Switch between large dataset diffs, quality findings, search results and map overlays. Exercise slow backend responses, failed media decode and offline map use. | Check keyboard focus return, stale-result suppression, known coordinate output, release policy state, and unchanged artifact hashes after rejected promotion. |

Capture a private Playwright trace and screenshot for failed UI assertions where practical. Use actual Electron for desktop behavior and lightweight component tests for pure renderer logic. Label timing around a visible completion condition. Track automation round-trip latency separately from browser paint or long-task measurements.

### Backend stress cases

The baseline uses closed-loop concurrency so each worker waits for its previous operation. The daily and sustained tiers also need a paced arrival profile to reveal backlog growth. Start with a proposed mix of 50% reads, 35% revisioned saves and review operations, 10% import or snapshot operations, and 5% job and status operations. Track long-running imports and jobs as separate cohorts if their duration dominates the aggregate.

| Area | Load or failure to exercise | Assertions |
| --- | --- | --- |
| Media and catalog reads | Repeated project/media listing, thumbnail and file reads during batches of valid uploads. Exercise documented file count and batch limits using generated media. | Accepted artifacts and returned counts reconcile. Failed items leave no orphaned database rows or published files. Measure media listing and file/thumbnail reads separately. |
| Annotation transactions and review | Concurrent writers on different images, then synchronized writers using one current ETag. Repeat with stale review approvals and edits in parallel. | One winner per same-revision race, other writes return the documented conflict status, and saved IDs and payload stay exact. Classify expected 4xx separately from failures. |
| Snapshots, exports and release policy | Compare snapshot contents while writes are in flight. Run export twice, interrupt one export, and measure holdout with the fixed model. | Snapshot hashes cover the intended bytes and labels. Train, validation and holdout assignments stay isolated. Rejected or interrupted jobs do not publish incomplete artifacts. |
| Job lifecycle | Saturate demo status and event reads during writes. Run an isolated real CPU job, stop its worker after a persisted epoch, and resume from the last known cursor. | Record queue wait and recovery time. Check every metric cursor once in ordered replay, one final job state, and consistent output provenance. |
| Recovery and resource limits | Run on a disposable SQLite copy. Exercise controlled disk pressure, delayed file I/O and restart, one at a time. Re-run with idle and loaded inventory. | Run SQLite integrity checks, reconcile rows and files, and ensure the API accepts new work once load is removed. Measure database and WAL size, queue depth, process memory and pending connections. |

### Measurement and rollout rules

- **Correctness gates.** Require zero unexpected HTTP statuses or timeouts in the bounded baseline, zero renderer exceptions, and exact post-restart record counts and annotation coordinates. A stress finding is reproducible when it can be replayed from the same fixture and workload parameters.
- **Latency calibration.** Report p50, p95, maximum, sample count and throughput per operation. Add p99 once cohorts have at least 100 meaningful samples and disclose sample size. Start with advisory targets of p95 under 250 ms for metadata reads, 500 ms for annotation saves and 750 ms for UI save-and-next at the agreed workload. Use three isolated clean runs per environment to set hardware-specific budgets. Investigate increases above 20% and 50 ms against the reference when they recur on a comparable host.
- **Saturation and recovery.** Report attempted and completed rates and outstanding work by interval. Stop a ramp on corruption, a crashed process, or a sustained period of unexpected errors or timeouts. Record the last stable stage, verify the idle health endpoint, and check that the queue drains within the workflow’s documented completion window.
- **CI and evidence.** Keep correctness-focused quick checks on PRs. Run larger Playwright, live API and real ML workloads outside the PR critical path. Upload JSON summaries and relevant logs on failure, and record the artifact revision, runtime, operating system, fixture seed, dimensions, build profile, CPU allocation and memory limit. Track retry outcomes as separate observations so a retry cannot hide a real failure.

### Run the implemented baseline

The Python test starts its own loopback service and uses pytest temporary storage. The UI harness uses the executable you already built and an isolated Electron profile. Run them sequentially for standalone measurements. Install the same dependencies as the normal API and desktop QA suites first.

```bash
.venv/bin/python -m pytest -qs services/api/stress/test_live_api.py
node tests/stress/packaged-ui.mjs "$PWD/dist/linux-unpacked/visionstudio"
```

On Linux without a graphical session, prefix the second command with `xvfb-run -a`. Archive each command’s JSON summary with the artifact metadata. The current baseline exercises demo concurrency for repeatability. The Linux packaged ML test verifies real training, interruption, and release behavior. QA-04 also covers real ML under concurrent load. [Packaged CPU acceptance](../tests/e2e/packaged-ml.mjs) · [API baseline](../services/api/stress/test_live_api.py) · [UI baseline](../tests/stress/packaged-ui.mjs)

### Local baseline results · December 11, 2026

The workload was run on the current workspace using Linux x64, two visible logical CPUs, Python 3.12.3, Node 24.22.2, and the unpacked Electron 33.4.11 ML profile for the UI. The stress scenarios used demo jobs. The timings below describe this run and provide an initial comparison point.

| UI operation | Observations |
| --- | --- |
| Upload through the renderer | All 160 PNGs visible in the library after 1.70 s |
| Keyboard save-and-next | 16 samples, p50 500 ms, p95 and maximum 678 ms |
| Labeling → Training → Labeling | 12 samples, p50 650 ms, p95 and maximum 866 ms |
| Persistence and responsiveness checks | All 16 boxes had the expected coordinates after reopening. The demo run retained all 160 ordered epochs. Zero unhandled renderer errors. |

UI timings include the Playwright command, waiting for visible state and verifying focus where applicable. The p95 is also the maximum at these sample counts. This run measures short burst behavior. The planned soak adds queue drain, renderer long tasks, resource trends and live ML contention.

| Concurrent API workers | Timed requests | Mixed throughput | Annotation save p50 | Annotation save p95 | Max save |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 24 | 48.5 req/s | 21.4 ms | 28.2 ms | 28.2 ms |
| 4 | 96 | 73.4 req/s | 39.6 ms | 654.6 ms | 661.7 ms |
| 8 | 192 | 75.1 req/s | 41.1 ms | 1,069.3 ms | 2,158.7 ms |
| 16 | 384 | 67.6 req/s | 75.2 ms | 2,155.2 ms | 4,700.4 ms |

Both API runs completed all 696 timed calls per run. The seven stale writers in each of three eight-writer races received HTTP 412. The resulting snapshot retained all 96 images and the exact 19 labeled records, and the concurrent demo job persisted 80 ordered epochs. At 16 workers in the first run, p95 was 83.0 ms for media listing and 55.0 ms for thumbnail reads. The second run reproduced save p95 of 649.0 ms at four workers and 2,273.5 ms at 16 workers. Both runs exceeded the proposed 500 ms budget with four or more concurrent workers.

Prioritize profiling this write path in QA-03. Time connection checkout, the revision lock, validation, flush and commit separately. The revision check acquires SQLite’s writer lock before validating and saving annotations, which makes writer contention a plausible contributor. Compare the same levels with the demo job disabled and retain the three race assertions when shortening the transaction or changing connection settings. [Annotation lock](../services/api/services/annotation_state.py#L22) · [Annotation save endpoint](../services/api/routers/media.py#L263)
