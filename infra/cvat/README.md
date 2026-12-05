# CVAT keyboard drawing

Backlog #7 adds a focusable coordinate editor to the standard 2D workspace in **CVAT Community v2.82.0**. It creates boxes and polygons, edits their vertices and labels, draws a crosshair on the image, and exposes annotation undo, save and next frame as named buttons. CVAT continues to own job edits and persistence. The native Rust app opens the CVAT job through its existing connection dialog.

This is a source patch for the separately deployed CVAT application. Rebuilding and deploying that UI is required before the panel appears in a job. The repository does not contain a deployed CVAT UI image.

## Install in the pinned source

Obtain an unmodified [CVAT v2.82.0 checkout](https://github.com/cvat-ai/cvat/tree/v2.82.0). From the VisionStudio repository root, inspect compatibility and install the patch.

```bash
python3 infra/cvat/keyboard/install.py /absolute/path/to/cvat --check
python3 infra/cvat/keyboard/install.py /absolute/path/to/cvat
```

Python 3.10 or later and Git are required. The installer checks SHA-256 hashes of the upstream workspace, annotation actions and canvas view. It checks the patch before writing, copies three panel modules, and atomically publishes the patched workspace. Repeating installation with identical files is supported. Modified upstream files, a different CVAT version, and locally edited panel files are refused. Preserve local edits before changing an existing installation.

Review `git diff` and the new `visionstudio-keyboard` directory in the CVAT checkout. Build its UI using the pinned checkout's Dockerfile and deploy that image as `cvat_ui` alongside matching v2.82.0 services. [Pinned Dockerfile.ui](https://github.com/cvat-ai/cvat/blob/v2.82.0/Dockerfile.ui)

## Keyboard workflow

1. Open a standard 2D image job. Tab to **Keyboard drawing** and press Enter or Space to expand it.
2. Choose **New shape**, Box or Polygon, and a compatible label. These are native select controls.
3. Tab to **Image crosshair**. Arrows move one image pixel, Shift plus an arrow moves ten, and Enter places a corner or vertex. Coordinates clamp to the image boundary. Backspace removes the last point and Escape discards the draft.
4. Alternatively, enter X and Y coordinates and activate **Place point**. Boxes need two corners with positive width and height. Polygons need at least three distinct vertices and nonzero area.
5. Activate **Apply annotation** to place the shape in CVAT's working annotations. Activate **Save frame** to persist changes through CVAT. Saving covers the job's pending annotation changes, following CVAT's own save action.
6. To edit, choose an existing shape and a point in **Point to edit**. Move the crosshair or change the numeric fields, activate **Update point**, then **Apply annotation**.
7. **Undo annotation** uses CVAT's annotation history. Use Backspace for a draft point. Apply or discard a draft before saving, undoing committed annotations, or advancing.
8. **Save and go to next frame** waits for saving to succeed, skips deleted images, and focuses the crosshair on the next image. A failed save keeps the current frame open.

Arrow shortcuts are scoped to the focused crosshair. They ignore composition and Ctrl, Meta or Alt combinations. Text fields keep native editing behavior. Repeated arrows move the crosshair while repeated Enter does not add accidental vertices. Operations are serialized within the panel and errors remain visible in its status region.

Editing covers visible, unlocked, non-ground-truth standalone boxes without rotation and standalone polygons. Tracks, rotated boxes, masks, skeletons, 3D, audio and other workspaces are outside this patch's scope. [Reviewed Rust imports with conflict detection](../../docs/cvat-annotation-sync.md) are available through the CLI under backlog #8. Automatic retrieval, native conflict review, remote updates and live task checks remain open.

## Verification

Use the existing repository Node dependencies. Run from the VisionStudio repository root.

```bash
node --test --test-isolation=none infra/cvat/keyboard/keyboard-geometry.test.mjs
node_modules/.bin/vitest run --config infra/cvat/keyboard/vitest.config.ts --maxWorkers=1 --minWorkers=1
node_modules/.bin/tsc -p infra/cvat/keyboard/tsconfig.test.json
python3 -m unittest discover -s infra/cvat/keyboard -p 'test_*.py' -v
```

Geometry tests require a Node version with built-in TypeScript stripping, such as the tested Node 24.22. The TypeScript check uses explicit CVAT test doubles. Adapter tests verify creation, editing, error recovery, stale frame and lock guards, undo failures, navigation and overlay offsets. These checks do not establish full upstream compilation.

Run the actual patch application test against the pinned checkout. It copies only the three checked source files into a disposable tree, checks read-only preview, applies the patch, verifies its resulting hash, and repeats installation.

```bash
CVAT_PINNED_SOURCE=/absolute/path/to/cvat python3 -m unittest discover -s infra/cvat/keyboard -p 'test_*.py' -v
```

Run the browser fixture with Playwright's installed Chromium, or select a compatible Chromium executable.

```bash
node infra/cvat/keyboard/tests/keyboard-browser.mjs
VISIONSTUDIO_TEST_BROWSER_PATH=/absolute/path/to/chromium node infra/cvat/keyboard/tests/keyboard-browser.mjs
```

The browser test creates and edits both shape types, chooses a label, undoes an annotation edit, saves, advances and checks restored focus. All interactions use Tab and keyboard events. The test fails on pointer input or browser errors. Its persistence callbacks are in-memory fixtures.

For live verification, set `VISIONSTUDIO_TEST_CVAT_URL`, `VISIONSTUDIO_TEST_CVAT_USERNAME`, and `VISIONSTUDIO_TEST_CVAT_PASSWORD` for a disposable account on the patched CVAT deployment. Set `VISIONSTUDIO_TEST_CVAT_DESKTOP` to the packaged Electron executable and provide a display to include the import check.

```bash
node tests/e2e/cvat-keyboard.mjs
```

The test creates a two-frame task, draws and saves a box and a polygon using keyboard events, and reads their coordinates back from CVAT. With Electron configured, it imports both frames through Settings and checks the saved geometry in the local workspace.

On 2026-11-13, verification passed for 3 geometry tests, 12 React and adapter tests, 7 installer tests including actual pinned-source patch application, strict TypeScript with test contracts, and the keyboard browser flow in Chromium 155.0.8059.85 through Brave. No Rust or Python ML code changed in this increment.

On November 27, 2026, the deployed CVAT UI intercepted Enter and Space before the drawing controls could activate. The patch now handles those keys for the drawing disclosure and editor buttons. The updated adapter and editor suite passed 13 tests. In an unminified QA build of the upstream v2.82.0 UI, Chromium saved both shapes using keyboard events. The sandboxed Linux Electron app imported both using a read-only token, verified the coordinates, and restored the task link after reload. [Live QA test](../../tests/e2e/cvat-keyboard.mjs)

## Open acceptance checks

- Repeat the live round trip using the minified production build of the final patch.
- Check editing saved shapes and label IDs after reloading a live CVAT job.
- Check the crosshair and draft geometry under zoom, rotation, resize and frame changes in the real canvas. Test recovery when the server rejects a save or the connection drops.
- Verify interaction with CVAT's global shortcuts, focus restoration, QWERTY and AZERTY layouts, and screen readers on supported desktop platforms.

Rebase and repeat these checks whenever the pinned CVAT version changes.

## Attribution

CVAT is copyright Intel Corporation, CVAT.ai Corporation and its contributors under the MIT license. The patch targets its [standard workspace](https://github.com/cvat-ai/cvat/blob/v2.82.0/cvat-ui/src/components/annotation-page/standard-workspace/standard-workspace.tsx), [annotation actions](https://github.com/cvat-ai/cvat/blob/v2.82.0/cvat-ui/src/actions/annotation-actions.ts) and [canvas view](https://github.com/cvat-ai/cvat/blob/v2.82.0/cvat-canvas/src/typescript/canvasView.ts). The new panel modules carry SPDX MIT headers.
