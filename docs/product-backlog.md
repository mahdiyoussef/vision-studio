# VisionStudio product backlog

Priority follows the shortest path to a safe, keyboard-operated image-to-model workflow. Within each priority, rank reflects user impact and migration risk. Dependencies control when work can start. The [roadmap](rust-migration-and-cv-roadmap.md#30-features-in-delivery-order) gives the detailed scope for each numbered feature.

For work on the current Electron app, see the [Electron feature backlog](electron-feature-backlog.md). It records the features already exposed in Electron and the remaining work in priority order.

- **P0** gates the first Rust pilot, from opening an existing workspace to annotating and evaluating images.
- **P1** gates a broader release, including a guided workflow, review, reproducibility, deployment measurements, and migration parity.
- **P2** improves research throughput after the core workflow produces trustworthy results.

**Status marks** · ✓ finished and tested · ◐ tested work with open acceptance checks · ○ pending

| Rank | Priority | Roadmap | Status | Product work | Depends on | Acceptance evidence |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | P0 | #5 | ◐ | Recoverable workspace migration | Legacy schema inventory | Dry-run reports broken links, missing files, and paths that need remapping. Transactional import preserves IDs and content hashes, and rollback reopens the legacy workspace. |
| 2 | P0 | #1 | ✓ | Native workspace explorer | Legacy read adapter | Open a workspace and search and browse a 10,000-image catalog with keys. The source database stays byte-for-byte intact. |
| 3 | P0 | #4 | ◐ | Command palette and keyboard profiles | Native explorer | Every primary action has a keyboard path. Remapping reports collisions and shortcut scopes respect text entry, modal focus, and IME composition. |
| 4 | P0 | #2 | ✓ | Project and schema wizard | Rust write ownership from #5, keyboard foundation | A keyboard user creates and reopens a project. Class renames preserve IDs and linked annotations. Merges and retirements require a confirmed mapping. |
| 5 | P0 | #3 | ✓ | Resumable media ingestion | #2 | A cancelled import can resume without duplicate records. Corrupt files have individual outcomes and EXIF orientation agrees with label geometry. |
| 6 | P0 | #6 | ◐ | CVAT Community connection | #2, #3 | A self-hosted image task opens from VisionStudio. Retrying an upload or reconnecting reconciles saved request and task IDs. |
| 7 | P0 | #7 | ◐ | Keyboard-only CVAT drawing | #6 | Place, edit, label, save, undo, and advance on box and polygon tasks using only keys. |
| 8 | P0 | #8 | ◐ | Revisioned annotation sync | #6, #7 | Repeated imports are idempotent, concurrent edits show a conflict, and geometry round-trips within one pixel. |
| 9 | P0 | #11 | ◐ | Label and media quality checks | #3, #8 | Fixture errors are detected and reachable by keyboard. Dismissals record a reason and rule version. |
| 10 | P0 | #12 | ○ | Leakage-safe splits | #3, #11 | Related frames stay in one split. Repeated runs with the same inputs and seed produce the same assignments. |
| 11 | P0 | #13 | ○ | Immutable dataset snapshots and diffs | #8, #12 | Live edits leave previous snapshots unchanged. A diff links each changed label to its source. |
| 12 | P0 | #16 | ◐ | Durable Python jobs and Rust job center | #4, versioned manifest from #13 | Restarting either process preserves job identity and terminal state. Reconnect replays missed events. |
| 13 | P0 | #17 | ○ | Guided baseline training | #13, #16 | Training consumes the selected snapshot and recipe. Missing runtimes produce an actionable error, and simulated runs are labeled. |
| 14 | P0 | #19 | ○ | Evaluation and error explorer | #13, #17 | Metrics agree with reference fixtures. A keyboard user can open misses and false positives against the exact evaluated model. |
| 15 | P1 | #30 | ○ | Guided onboarding and release checks | P0 pilot, prediction from #28 | A first-time keyboard user completes import through prediction. Release checks cover supported OSes, upgrades, and recovery. |
| 16 | P1 | #9 | ○ | Review queues and labeling guides | #8, #11 | Reviewers can return or approve items with keys. State and decisions are auditable. |
| 17 | P1 | #15 | ◐ | Dataset format interchange | #3, #8, #13 | COCO, YOLO, CVAT, Pascal VOC, and LabelMe fixtures preserve supported geometry and report per-item losses. |
| 18 | P1 | #18 | ○ | Repeatable experiments | #13, #16, #17 | Replay resolves exact manifests, config, dependencies, and model hashes and identifies environment drift. |
| 19 | P1 | #28 | ○ | Inference playground and batch scoring | #16, #17 | A keyboard user compares results and sends drafts to labeling. Interrupted batches resume with model and parameter lineage. |
| 20 | P1 | #14 | ○ | Augmentation recipe lab | #3, #16 | Keyboard-editable Albumentations settings reproduce seeded previews and report discarded labels by class. |
| 21 | P1 | #10 | ○ | Assisted labeling with provenance | #7, #8, #16 | Users can prompt and review predictions by keyboard. Rejected proposals stay out of approved snapshots. |
| 22 | P1 | #26 | ○ | Measured exports and benchmarks | #17, #19 | Exported ONNX output is validated, benchmark metrics link to real runs, and unavailable runtimes report their status. |
| 23 | P1 | #27 | ○ | Model promotion and rollback | #18, #19, #26 | Failed evaluation gates block promotion. Rollback restores the previous model target and records the decision. |
| 24 | P2 | #21 | ○ | Active learning queue | #8, #13, #19 | Against random sampling, report holdout quality at equal labeling budgets across seeds. |
| 25 | P2 | #25 | ○ | Annotator agreement and adjudication | #8, #9 | Hand-calculated fixtures match reported agreement. Keyboard adjudication preserves both source labels. |
| 26 | P2 | #22 | ○ | Local image and text retrieval | #3, #16 | A curated retrieval set beats the existing text baseline, and changed model revisions invalidate old embeddings. |
| 27 | P2 | #20 | ○ | Budgeted hyperparameter search | #16, #17, #18 | A stopped study resumes within its budget without duplicating trials or using the test split. |
| 28 | P2 | #23 | ○ | Synthetic and rare-class data | #12, #13, #19 | A seed reproduces the batch. Real holdout results show per-class effects of adding synthetic data. |
| 29 | P2 | #24 | ○ | Video tracking and frame selection | #7, #8, #16 | Users can step through keyframes and correct propagated tracks with keys. Unreviewed frames remain drafts. |
| 30 | P2 | #29 | ○ | Edge bundles and camera diagnostics | #26, #28 | A supported clean target runs the packaged sample and reproduces outputs within a declared tolerance. |

## Finished tasks

The following tested work is complete and verified by unit tests that pass from the repository root:

```bash
cargo test --locked --workspace
```

- **✓ #5 · SQLite preflight, export, and import implemented.** Preflight reports broken references, missing or external assets, and invalid geometry. Export produces a versioned bundle with checksums and content-addressed assets. Import validates the bundle and builds a separate Rust catalog in a transaction. Tests cover round trips, hash mismatches, unsupported versions, interrupted transfers, rollback, retry, and existing-destination protection.
- **✓ #5 · PostgreSQL preflight and export.** A disposable PostgreSQL 16 test verifies that a read-only account can export a consistent snapshot into the standard bundle. It checks broken references, path diagnostics, protection against incomplete exports, and preservation of IDs, JSON geometry, and asset bytes through import. (Run with `cargo test --locked -p vision-studio-native --test postgres_migration -- --ignored` when PostgreSQL tooling is available.)
- **✓ #1 · Explorer implemented and tested in egui.** Users can open a workspace by entering its folder, search filenames without case sensitivity, and navigate a virtualized list with keys. A 10,000-image fixture exercises search, scrolling, invalid folder recovery, and switching workspaces without changing the source database. Unit tests cover previews without modifying the workspace and keyboard search/browse of a large catalog.
- **✓ #4 · Workspace and search bindings.** Ctrl/Cmd+O focuses the folder field, Ctrl/Cmd+F focuses filename search, and Alt+arrow shortcuts browse after leaving the text field.
- **✓ #4 · Command palette.** Ctrl/Cmd+K opens a searchable list of available commands. Up and Down select a command, Enter runs it, and Escape closes the palette and restores focus. Headless tests cover search, action dispatch, modal focus, exact modifiers, and simulated IME composition.
- **✓ #4 · Shortcut remapping and conflict checks.** Search Commands for “Keyboard shortcuts” to change bindings or restore defaults. The profile is saved per user. Conflicting bindings identify both commands and leave the active profile unchanged. Tests cover keyboard-only rebinding, Escape to cancel, simulated IME, save failure, recovery, and reload.
- **✓ #4 · Named shortcut profiles.** Open Commands → Keyboard shortcuts → Manage profiles to create a profile from defaults or switch layouts. Each profile keeps its own bindings, and the active selection survives a restart. Existing shortcut settings become the Default profile. Headless tests cover keyboard-only creation and switching, legacy settings, and save failures.
- **✓ #5/#2 · Rust catalog write ownership.** New and newly imported workspaces can save project changes. A schema and application identifier keep legacy catalogs and portable migration bundles read-only. Tests verify that the legacy database stays byte-for-byte intact.
- **✓ #2 · Project templates and label renaming.** Use Commands → New project for detection, segmentation, or classification, and Commands → Rename project labels to change an existing label. Keyboard-only tests create a project, reopen its catalog, and rename a label while preserving its ID. Engine tests verify transaction rollback and that annotations keep their class ID.
- **✓ #2 · Explicit label merges and retirement.** Open Commands → Merge or retire project labels. Select a source and replacement, review the affected annotation count, then confirm. Retiring without a replacement requires an unused label and at least one remaining active label. The original class and mapping stay in the catalog. Tests cover keyboard-only cancellation and confirmation, stale plans, rollback, and bundle round trips.
- **✓ #3 · Folder import dry run.** Scans nested folders and produces a JSON manifest for JPEG, PNG, and WebP images. It records SHA-256 hashes, file sizes, EXIF orientation and oriented dimensions, and a separate outcome for each file. Tests cover rotated JPEGs, corrupt images, symbolic links, and CLI output. The same manifest is used for ZIP imports.
- **✓ #3 · Resumable folder and ZIP import.** Open Commands → Import project images in a Rust workspace, scan a folder or ZIP, and review each outcome before importing. Cancelling keeps the completed files. Retrying skips identical files in the same project. Tests cover cancellation, concurrent retries, changed sources, failure after staging, archive path handling, and an oriented image with annotations through bundle export and reimport. The native test covers the keyboard flow from scanning through refreshing the project.
- **✓ #6 · CVAT connection check and existing job links.** The desktop command verifies the server version and token account, then optionally lists the jobs for an existing task. Tests cover API pagination, rejected credentials, redirects, keyboard focus, and opening a job link.
- **✓ #6 · CVAT task upload and reconnect with HTTP fixtures.** Review the destination, project, active labels, and image batch before confirming. The Rust catalog records the transfer, task ID, and upload request ID. Reconnecting can recover a task or request after a lost response and list the jobs after processing finishes. Tests verify keyboard confirmation, file hashes, concurrent local workers, and reconciliation without resending a create or upload request.
- **✓ #6 · OS credential storage for CVAT.** The keyboard dialog can save, load, and forget a token for the entered server through the OS keyring. Tests cover token isolation by canonical server URL, clearing tokens on server changes, and removing token undo history. Save, load, and forget also have integration tests for an isolated Linux Secret Service session.
- **◐ #16 · Versioned Python training-job contract and native keyboard job center.** Python exposes versioned submit, list, status, cancel, and cursor-based event replay; API tests cover submission through cancellation and reconnect. The Rust client, persistent workspace journal, and keyboard-command job center are implemented in source, with Rust tests added but not run because the toolchain is unavailable. Packaged restart/reconnect, API catalog/project provisioning, and downloadable artifact browsing remain pending.

## Remaining checks

The following acceptance checks remain open. Some require resources not available in this environment (a populated production copy, a real desktop with AccessKit, a deployed CVAT Community server, and macOS/Windows machines); others are tested work with open acceptance checks (status ◐):

- **#5 · Cutover rehearsal on a populated production copy.** Rehearse the export → import → preflight flow against a copy of a real legacy workspace before cutover.
- **#1 · Native desktop accessibility checks.** Verify AccessKit / screen-reader semantics on each advertised desktop platform.
- **#4 · Native keyboard and IME checks.** Verify keyboard shortcuts and IME composition on a real desktop (QWERTY/AZERTY, repeat keys, modal focus trapping and return).
- **#2 · Native desktop checks.** Verify project creation, label rename, and merge/retirement flows on a real desktop.
- **#6 · Verification on a deployed CVAT Community server.** Verify against a live CVAT Community instance (see the `live_cvat_smoke` test).
- **#6 · macOS and Windows keyring checks.** Verify OS credential storage on macOS Keychain and Windows Credential Manager.
- **#7 · CVAT keyboard drawing (◐ tested work with open checks).** The pinned CVAT v2.82.0 keyboard patch is verified by 3 Node geometry tests, 12 vitest React/adapter tests, a strict `tsc` check, and 7 installer tests (6 pass, 1 skipped without `CVAT_PINNED_SOURCE`). Open: build the patched upstream CVAT UI and deploy it, repeat the keyboard workflow on a real image task, and verify crosshair/draft behavior under zoom, resize and server rejection. See [`infra/cvat/README.md`](../infra/cvat/README.md).
- **#8 · Revisioned annotation sync (◐ tested work with open checks).** The engine now implements bundle schema version 3 with `cvat_sync_bindings`, `cvat_sync_revisions`, and `cvat_sync_baselines` tables, plus `review_cvat_sync`, `apply_cvat_sync`, and `cvat_sync_revision` with full transactional rollback. The CLI commands `--review-cvat-sync`, `--apply-cvat-sync`, and `--export-cvat-revision` are implemented in `apps/native/src/cvat_sync_cli.rs` and dispatched from `main.rs`. Engine and CLI integration tests cover read-only review, repeated imports, local-only edits, remote deletions, both conflict resolutions, stale and modified reviews, concurrent writers, image hashes, label/frame validation, unsupported content, failed writes and upgrades, source checksums, and bundle compatibility. Open: automatic mapping from a saved upload, verified CVAT task metadata, downloading a consistent task snapshot, a keyboard-operated native conflict dialog, revision-aware export and remote updates, mapping changes, and live box/polygon round trips through a deployed CVAT server. See [`cvat-annotation-sync.md`](cvat-annotation-sync.md).

For any item to ship, verify its keyboard workflow, data integrity under failure or retry where applicable, and errors that tell the user how to recover. Keep the Electron workflow available until the migration and end-to-end release gates pass.

From the repository root, run the read-only migration check with `cargo run --locked -p vision-studio-native -- --preflight`. Pass the workspace folder after `--preflight` to inspect a different workspace. Reported issues produce a nonzero exit code. Open the explorer with `cargo run --locked -p vision-studio-native`.

To start from an empty Rust catalog, run:

```bash
cargo run --locked -p vision-studio-native -- --new-workspace <new-workspace-folder>
cargo run --locked -p vision-studio-native -- <new-workspace-folder>
```

The destination must be new and its parent must already exist. An older Rust copy without the ownership identifier remains readable. Export it to a new bundle and import that bundle to a new folder to enable project writes while preserving the original copy.

### SQLite migration

Pause edits in the legacy app before export so media files and catalog data represent the same workspace. Choose two new directories with existing parents.

```bash
cargo run --locked -p vision-studio-native -- --export-workspace <legacy-folder> <bundle-folder>
cargo run --locked -p vision-studio-native -- --import-workspace <bundle-folder> <new-workspace-folder>
cargo run --locked -p vision-studio-native -- --preflight <new-workspace-folder>
```

Bundles contain a catalog, a JSON manifest, and the original asset bytes keyed by SHA-256. Version 2 adds label mapping records. Version 3 adds CVAT sync mappings, baselines and source revisions. The current importer accepts versions 1, 2 and 3. Existing Rust catalogs upgrade in the same transaction as the first saved mapping or sync import. Bundles preserve project, class, asset, and annotation IDs, metadata, and geometry. Thumbnails are regenerated on demand. Python experiment, model, and job data stay in the legacy workspace. The exporter and importer require a new destination. If a process is killed during final publication and leaves an incomplete destination, move that directory aside before retrying. Reopen the original workspace to roll back.

### PostgreSQL migration

Install `psql` and make it available on PATH. The legacy tables must be in the `public` schema. Select the catalog using a PostgreSQL service name, or set `PGDATABASE`, `PGHOST`, `PGPORT`, and `PGUSER` as applicable. Use a role with SELECT access to all rows in the five legacy catalog tables. Set up noninteractive authentication through PostgreSQL, such as a password file. [PostgreSQL connection settings](https://www.postgresql.org/docs/16/libpq-envars.html)

Pause edits in the legacy app during export to keep the database and files in sync. Pass the local workspace folder containing `storage/`, then import the resulting bundle into a new folder.

```bash
PGSERVICE=visionstudio cargo run --locked -p vision-studio-native -- --preflight-postgres <legacy-folder>
PGSERVICE=visionstudio cargo run --locked -p vision-studio-native -- --export-postgres <legacy-folder> <bundle-folder>
cargo run --locked -p vision-studio-native -- --import-workspace <bundle-folder> <new-workspace-folder>
```

On Unix, run the integration test as a non-root user with `VISIONSTUDIO_TEST_PG_BIN` pointing to the directory containing `initdb`, `pg_ctl`, and `psql`. If using an extracted installation, set `VISIONSTUDIO_TEST_PG_SHARE` to its shared-data directory.

```bash
cargo test --locked -p vision-studio-native --test postgres_migration -- --ignored
```

### Import images

```bash
cargo run --locked -p vision-studio-native -- --scan-media <image-folder-or-zip>
cargo run --locked -p vision-studio-native -- --import-media <rust-workspace> <project-id> <image-folder-or-zip>
```

Both commands print a JSON report. The scan makes no workspace writes. Import commits each ready image separately, and per-file errors appear in the report. Use Resume import in the dialog, or run the import command again with the same source. The project ID, relative path, and SHA-256 of the source bytes identify a file, so identical bytes under different paths become separate catalog entries and share storage. If a source file changes, rescan to import the new version as a separate entry.

Import supports stored and deflated ZIP entries. Source images can be up to 256 MiB each. Images with EXIF transforms are saved as upright PNGs so labels and previews use the same pixel coordinates. Other images retain their original bytes. [ZIP formats](https://docs.rs/zip/latest/zip/) · [Image orientation reference](https://docs.rs/image/0.25.10/image/metadata/enum.Orientation.html)

### Connect to CVAT Community

Open Commands → Connect to CVAT Community. Enter the server URL and a personal access token. Enter an existing task ID to list its jobs, then select a job to open the annotation editor in your browser. The browser uses its own CVAT login. Use **Save token** to store the token in the OS keyring for the entered server. Use **Load token** after reopening the dialog, or **Forget token** to remove the stored entry and clear the field. Changing the server clears the token field. HTTP is available for loopback servers such as `http://localhost:8080`. Other hosts require HTTPS. [CVAT personal access tokens](https://docs.cvat.ai/docs/api_sdk/access_tokens/) · [CVAT jobs API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/jobs-api/)

The Linux build uses libdbus and requires an unlocked Secret Service session for these controls. The macOS and Windows builds use their native credential stores. [Platform credential backends](https://docs.rs/keyring/3.6.3/keyring/#crate-provided-credential-stores)

With a project selected in a writable Rust workspace, choose **Review project upload** to see the destination, labels, image count, and total size. Choose **Confirm upload to CVAT** to create a standalone task and attach the images. When CVAT finishes processing, the dialog lists the annotation jobs.

The current upload supports one saved batch per project, server, and account, with up to 100 JPEG, PNG, or WebP images and 32 MiB of image data. Use **Resume saved upload** from the same Rust workspace, server URL, and CVAT account to refresh progress after closing the app or losing the connection. If CVAT cannot confirm an interrupted write, inspect the task or request in CVAT before proceeding. Upload history is stored in the Rust catalog and remains local to that workspace. [CVAT task API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/tasks-api/) · [CVAT requests API](https://docs.cvat.ai/docs/api_sdk/sdk/reference/apis/requests-api/)

Run the CVAT client tests on a machine that permits binding a local TCP socket.

```bash
cargo test --locked -p vision-studio-engine cvat:: -- --ignored --skip live_cvat_smoke
```

For the live upload check, start a disposable CVAT Community server on loopback and set `VISIONSTUDIO_CVAT_SMOKE_SERVER` to its URL and `CVAT_ACCESS_TOKEN` to a test token with write access. The test creates a task with generated images and waits for annotation jobs to appear. [CVAT Community installation](https://docs.cvat.ai/docs/administration/community/basics/installation/)

```bash
VISIONSTUDIO_TEST_DISPOSABLE_CVAT=1 cargo test --locked -p vision-studio-engine live_cvat_smoke -- --ignored
```

For any item to ship, verify its keyboard workflow, data integrity under failure or retry where applicable, and errors that tell the user how to recover. Keep the Electron workflow available until the migration and end-to-end release gates pass.
