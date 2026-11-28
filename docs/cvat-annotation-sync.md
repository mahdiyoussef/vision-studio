# Reviewed CVAT annotation imports

Backlog #8 provides a Rust engine and command-line workflow for importing saved CVAT task annotation JSON. It records explicit frame and class mappings, compares each image against its common baseline, and commits annotations with their source revision in one SQLite transaction.

The current workflow reads a local snapshot file. Automatic retrieval through the CVAT connector, sending local edits back to CVAT, and a native conflict review dialog remain open work. A live CVAT task round trip is still required before #8 is complete.

## Prepare a snapshot

Use the full response from the CVAT task annotations endpoint, including its `version`, `shapes`, `tags` and `tracks`. Keep unsupported objects and unknown fields. This example illustrates the wrapper format. Replace the IDs, hash, dimensions and annotation payload with actual task and workspace data.

```json
{
  "format_version": 1,
  "server": "http://localhost:8080",
  "task_id": 5,
  "project_id": "workspace-project-id",
  "frames": [
    {
      "frame": 0,
      "media_id": "workspace-media-id",
      "sha256": "sha256-of-the-stored-image-bytes",
      "width": 100,
      "height": 80
    }
  ],
  "labels": { "11": "workspace-class-id" },
  "annotations": {
    "version": 1,
    "tags": [],
    "tracks": [],
    "shapes": [
      {
        "id": 17,
        "frame": 0,
        "label_id": 11,
        "type": "rectangle",
        "points": [10.25, 12.5, 50.75, 60.25],
        "rotation": 0,
        "occluded": false,
        "outside": false,
        "group": 0,
        "z_order": 0,
        "attributes": [],
        "elements": [],
        "source": "manual"
      }
    ]
  }
}
```

Frame and media IDs must map one-to-one. Each mapped media record must be an image in the selected project, with matching dimensions and SHA-256 of its current stored bytes. Use the upright bytes in Rust storage for images normalized during ingestion. Match the actual CVAT frame identity and dimensions before preparing the mapping. Local hash checks cannot establish remote image identity without CVAT metadata.

Label keys are CVAT server label IDs. Values are distinct active Rust class IDs. The first import binds the canonical server URL and task ID to these mappings. Subsequent imports require the same mappings. Renaming a class preserves its ID. Changing frame assignments, retiring mapped classes, or changing class mappings requires additional mapping migration work.

Snapshot format 1 accepts 1–100 mapped images and up to 8 MiB of JSON. Incoming shapes must refer to mapped frames and labels. Saved shapes need positive, unique CVAT server IDs. Capture the complete annotation set for each mapped image because review includes deletions.

## Review and resolve

Run from the repository root with the current Rust build.

```bash
cargo run --locked -p vision-studio-native -- --review-cvat-sync /path/to/workspace /path/to/snapshot.json > /path/to/review.json
```

Review leaves the catalog unchanged. Each top-level `frames` entry contains `baseline`, `local`, `incoming`, `decision` and `resolution`. Coordinates are image pixels. Boxes contain two ordered corners. Polygons contain consecutive X/Y pairs.

| Decision | Meaning |
| --- | --- |
| `import` | The local image still matches the baseline and CVAT changed. Import the incoming set. |
| `unchanged` | Both sides agree, within one millionth of a pixel for arithmetic noise. |
| `keep_local` | Only the local image changed. Preserve its annotations and the common baseline. |
| `conflict` | Both sides changed differently. Choose an explicit resolution. |
| `unsupported` | Source content cannot be represented without loss. Preserve local annotations and archive the full source. |

For each conflict, edit only its top-level frame entry's `resolution` to `"local"` or `"remote"`. Leave other entries at `null`. Applying an unresolved conflict fails before any changes are committed.

`remote` replaces the complete annotation set on that image with the supported incoming set, including deletions, and advances its common baseline. `local` preserves local annotations and leaves the common baseline intact. A local resolution does not update CVAT. Until the two sides reconcile, a later review can show that conflict again.

Keep the source, geometry previews, mappings, fingerprint and base revision unchanged inside a review. If the inputs, image bytes, catalog or baseline changes, generate a fresh review. The engine rechecks the complete plan inside a write transaction before applying resolutions.

## Apply and inspect

```bash
cargo run --locked -p vision-studio-native -- --apply-cvat-sync /path/to/workspace /path/to/review.json
```

The result reports the revision ID, changed image count, blocked image count and whether the snapshot was already imported. Re-reviewing and applying an identical snapshot reuses the recorded revision when no annotation or baseline changes are needed. Applying an old reviewed plan fails after another import changes the baseline.

Supported annotations become working records with `in_progress` media status when their image changes. Approval and review queues remain separate backlog work. Geometry uses double precision. Sources marked `auto` or `semi-auto` retain the model-generated flag.

Inspect a preserved source revision with this command. It checks the source checksum before exporting the recorded annotation JSON values and mapping.

```bash
cargo run --locked -p vision-studio-native -- --export-cvat-revision /path/to/workspace REVISION_ID > /path/to/archived-snapshot.json
```

A source with a lower CVAT `version` than the last imported source is refused. Exporting an archived revision is an inspection operation. It does not roll back working annotations.

## Unsupported content

Working geometry supports unrotated standalone boxes and polygons with valid, in-image coordinates. Repeated polygon vertices and zero-area geometry are rejected. Geometry, model flags and stable class IDs are compared during review.

Shapes with unsupported types, rotation, occlusion, outside state, nonzero groups or z-order, attributes or nested elements block their entire image. The `unsupported` list identifies source JSON paths and affected frames. Tags, tracks and nonempty audio intervals block the whole mapped snapshot. Unsupported objects and unknown fields remain in the archived JSON values. Blocked images keep their existing annotations and baselines, preventing a partial supported subset from replacing them.

## Compatibility and verification

New catalogs and exports use schema/bundle version 3. It adds task bindings, common baselines and append-only revision records. Existing writable version 1 and 2 catalogs upgrade in the first successful sync transaction. A failed import rolls back the upgrade and annotation changes together.

The importer accepts bundle versions 1, 2 and 3. Version 3 bundle round trips preserve annotation IDs, mappings, baselines, source payloads and revision IDs. Export refuses an installed catalog with an unknown version or an incomplete revision schema. Older application builds that only support version 2 cannot import version 3 bundles.

```bash
cargo test --locked --workspace
```

Tests cover read-only review, repeated imports, local-only edits, remote deletions, both conflict resolutions, stale and modified reviews, concurrent writers, image hashes, label/frame validation, unsupported content, failed writes and upgrades, source checksums, and bundle compatibility. The CLI integration test exercises review, apply, repeated import, explicit conflict resolution and source export through the real executable.

Open acceptance checks include automatic mapping from a saved upload and verified CVAT task metadata, downloading a consistent task snapshot, a keyboard-operated native conflict dialog, revision-aware export and remote updates, mapping changes, and live box/polygon round trips through the deployed server. Backlog #8 remains **◐** until these checks pass.
