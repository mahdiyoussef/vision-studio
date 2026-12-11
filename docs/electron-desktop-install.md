# Electron packaging and startup recovery

The desktop bundle includes its production renderer, Python interpreter and core FastAPI dependencies. The packaged app starts its own backend on an operating-system-assigned loopback port and waits for it to finish startup. Renderer HTTP and WebSocket requests use the same local origin. Electron supplies a new session credential on each launch, and an unauthenticated request to that backend is rejected.

The packaged backend runs in Electron's OS application data directory. The SQLite catalog, media and backend log are written there. When a supported older catalog is opened, the backend creates a SQLite backup in `catalog-backups/` before upgrading. If it encounters a corrupt, foreign or newer catalog, the startup screen shows the error. **Retry startup** and **Open application data folder** are available from that screen.

Existing development workspaces may be stored in the repository checkout. Opening a packaged build creates a separate app-data catalog. Moving a development workspace into that catalog is separate work, particularly when media records contain absolute paths.

## Build on the target platform

Use Node 24 and a clean Python 3.12 virtual environment. Use the same target OS and architecture for the Python runtime and Electron package. The PyInstaller bundle is built for the host platform. [PyInstaller packaging documentation](https://pyinstaller.org/en/stable/operating-mode.html)

```bash
npm ci
python3.12 -m venv apps/desktop/build/python
apps/desktop/build/python/bin/python -m pip install -r services/api/requirements-desktop.txt
VISIONSTUDIO_PYTHON="$PWD/apps/desktop/build/python/bin/python" npm run build
```

The standard build is demo-only. To build the CPU ML-enabled variant, install the pinned ML runtime in the same target-platform environment and opt in explicitly:

```bash
apps/desktop/build/python/bin/python -m pip install -r services/api/requirements-desktop-ml.txt
VISIONSTUDIO_PYTHON="$PWD/apps/desktop/build/python/bin/python" npm run build:desktop:ml
```

The resulting installer/archive includes `-ml` in its filename. The build checks that PyTorch, Ultralytics, ONNX, and ONNX Runtime with its CPU execution provider import successfully before creating the backend. Build separately on each target OS and architecture; this profile does not claim GPU acceleration or replace platform-specific signing and release checks.

On Windows, use the virtual environment's `Scripts/python.exe` and set `VISIONSTUDIO_PYTHON` in PowerShell before running the same npm build command. The build config targets a Linux tar archive, macOS DMG, and Windows NSIS installer. Run `npm run package:desktop:dir` with the same environment to produce an unpacked build for testing. Outputs are in `dist/`.

For an ML-enabled Windows build, install `services/api/requirements-desktop-ml.txt` into that target environment and invoke `npm run build:desktop:ml`; set `VISIONSTUDIO_PYTHON` to the environment's Python executable as described above. Always build on the target OS and architecture.

On Linux, extract the archive and run `visionstudio` inside the extracted directory. Keep the runtime resources next to the executable. A replacement application directory uses the same OS application data profile.

The standard Python bundle includes the core local API with augmentation and demo execution; it excludes heavy ML runtimes. The opt-in ML-enabled profile collects PyTorch, Ultralytics, ONNX, and ONNX Runtime from the target build environment. The app reports missing runtime dependencies when a real operation is attempted.

The development workflow still uses Vite and a separate Python API through `npm run dev`. It uses the repository `.venv` by default. Set `VISIONSTUDIO_PYTHON` to choose another development interpreter.

## Verify

```bash
npm run test:desktop
npm run test:frontend
npm run test:e2e:desktop -- "$PWD/dist/linux-unpacked/visionstudio"
```

For the ML profile, build an unpacked bundle with `npm run package:desktop:dir:ml` and run the CPU release acceptance against its executable:

```bash
npm run test:e2e:desktop:ml -- "$PWD/dist/linux-unpacked/visionstudio"
```

Use a graphical session on the target platform. The test uses an isolated profile and generated images, trains from architecture YAML through the bundled API, reopens Electron, and uses the renderer to evaluate the reserved holdout, save a release policy, and promote the model. It checks the model card for checkpoint and evaluated artifact hashes and audited release evidence.

On Linux, add `--interrupt` after the executable path to stop the test profile's bundled backend after the first saved epoch. The test retries from Electron's startup screen and verifies recovery under the same run and frozen dataset, including ordered event replay and promotion of the recovered checkpoint. The standard desktop acceptance test uses host Python's `zipfile` module to generate its ZIP import fixture.

The desktop tests exercise the real supervisor with disposable child processes. They cover startup deduplication, retry after a failed spawn or crash, invalid readiness messages, health rejection, timeout and child shutdown. Python regression tests cover an initial catalog, legacy upgrade and backup preservation, foreign and newer databases, backup failure, and session authorization.

The packaged smoke test runs Electron itself with an isolated profile and no system Python on PATH. It tests startup rejection of a newer catalog, keyboard retry, image import and readback, project persistence, authenticated WebSocket metrics, unauthenticated API rejection, child shutdown, and the pre-upgrade backup. Run it with an available desktop display or a virtual display. The QA-only `VISIONSTUDIO_TEST_NO_SANDBOX=1` switch is for constrained test runners.

On 2026-11-19, the Linux x64 smoke test passed from a freshly extracted release archive with Chromium sandboxing enabled, temporary paths containing spaces, and external renderer requests blocked. The full regression run passed 66 Python tests, 18 renderer tests, and four Electron supervisor tests. Both TypeScript builds and the Chromium development ML smoke test also passed.

On 2026-11-24, the rebuilt unpacked Linux x64 bundle passed with Chromium sandboxing enabled. The test created a project using the keyboard, followed the guided workflow, verified that Settings persisted the CPU preference across restart, and checked that the upgraded catalog contained the model evaluation and stage history tables. The regression run passed 93 Python tests, 48 renderer tests, and seven Electron tests. A separate opt-in test passed real CPU training through ONNX evaluation and promotion using the development Python backend. [ML QA evidence](electron-ml-qa.md)

On November 27, 2026, sandboxed Linux acceptance passed keyboard COCO import, inference job restart, side-by-side overlays with fixed predictions, and live CVAT import. The regression run passed 99 API, 51 renderer, and seven Electron tests. Real CPU training recovery and batch inference passed using the optional development runtime. [Electron feature backlog](electron-feature-backlog.md) · [ML QA evidence](electron-ml-qa.md)

The release gate still includes macOS and Windows build, signing and installer checks, broader Linux environment coverage, migration of a populated user profile, and uninstall behavior on each supported OS.
