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

On Windows, use the virtual environment's `Scripts/python.exe` and set `VISIONSTUDIO_PYTHON` in PowerShell before running the same npm build command. The build config targets a Linux tar archive, macOS DMG, and Windows NSIS installer. Run `npm run package:desktop:dir` with the same environment to produce an unpacked build for testing. Outputs are in `dist/`.

On Linux, extract the archive and run `visionstudio` inside the extracted directory. Keep the runtime resources next to the executable. A replacement application directory uses the same OS application data profile.

The release Python bundle includes the core local API with augmentation and demo execution. Real ML runtime dependencies such as PyTorch, Ultralytics and ONNX are outside this bundle. The app reports the missing runtime when a real operation requires one.

The development workflow still uses Vite and a separate Python API through `npm run dev`. It uses the repository `.venv` by default. Set `VISIONSTUDIO_PYTHON` to choose another development interpreter.

## Verify

```bash
npm run test:desktop
npm run test:frontend
npm run test:e2e:desktop -- "$PWD/dist/linux-unpacked/visionstudio"
```

The desktop tests exercise the real supervisor with disposable child processes. They cover startup deduplication, retry after a failed spawn or crash, invalid readiness messages, health rejection, timeout and child shutdown. Python regression tests cover an initial catalog, legacy upgrade and backup preservation, foreign and newer databases, backup failure, and session authorization.

The packaged smoke test runs Electron itself with an isolated profile and no system Python on PATH. It tests startup rejection of a newer catalog, keyboard retry, image import and readback, project persistence, authenticated WebSocket metrics, unauthenticated API rejection, child shutdown, and the pre-upgrade backup. Run it with an available desktop display or a virtual display. The QA-only `VISIONSTUDIO_TEST_NO_SANDBOX=1` switch is for constrained test runners.

On 2026-11-19, the Linux x64 smoke test passed from a freshly extracted release archive with Chromium sandboxing enabled, temporary paths containing spaces, and external renderer requests blocked. The full regression run passed 66 Python tests, 18 renderer tests, and four Electron supervisor tests. Both TypeScript builds and the Chromium development ML smoke test also passed.

On 2026-11-24, the rebuilt unpacked Linux x64 bundle passed with Chromium sandboxing enabled. The test created a project using the keyboard, followed the guided workflow, verified that Settings persisted the CPU preference across restart, and checked that the upgraded catalog contained the model evaluation and stage history tables. The regression run passed 93 Python tests, 48 renderer tests, and seven Electron tests. A separate opt-in test passed real CPU training through ONNX evaluation and promotion using the development Python backend. [ML QA evidence](electron-ml-qa.md)

On November 27, 2026, sandboxed Linux acceptance passed keyboard COCO import, inference job restart, side-by-side overlays with fixed predictions, and live CVAT import. The regression run passed 99 API, 51 renderer, and seven Electron tests. Real CPU training recovery and batch inference passed using the optional development runtime. [Electron feature backlog](electron-feature-backlog.md) · [ML QA evidence](electron-ml-qa.md)

The release gate still includes macOS and Windows build, signing and installer checks, broader Linux environment coverage, migration of a populated user profile, and uninstall behavior on each supported OS.
