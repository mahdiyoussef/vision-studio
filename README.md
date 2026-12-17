<p align="center">
  <img src="apps/frontend/public/vision-studio.png" alt="Vision Studio logo" width="88" height="88">
</p>

# Vision Studio — Image Annotation, Model Training & GeoAI

An open-source, self-hosted computer vision workspace for turning image datasets into labeled data, reproducible training runs, and model predictions.

Import images, annotate objects and regions, check dataset quality, train a model, and inspect its predictions in one browser workspace. Vision Studio brings together dataset annotation, YOLO training, experiment tracking, a model registry, and geospatial image review.

[![License Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![CI](https://github.com/mahdiyoussef/vision-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mahdiyoussef/vision-studio/actions/workflows/ci.yml)
[![Docker Hub API](https://img.shields.io/docker/v/mahdiyoussef/vision-studio-api?label=Docker%20API&sort=semver)](https://hub.docker.com/r/mahdiyoussef/vision-studio-api)
[![Docker Hub web](https://img.shields.io/docker/v/mahdiyoussef/vision-studio-web?label=Docker%20web&sort=semver)](https://hub.docker.com/r/mahdiyoussef/vision-studio-web)

[Quick start](#quick-start) · [Features](#what-you-can-do) · [Screenshots](#workspace-screenshots) · [Contribute](#help-build-vision-studio) · [Report a bug](https://github.com/mahdiyoussef/vision-studio/issues/new)

## What you can do

| Workflow | Available capabilities |
| --- | --- |
| Import a dataset | Upload images, preview folder or ZIP imports, map COCO annotations, and review skipped files and duplicates. |
| Annotate and review | Draw boxes, polygons, circles, points and polylines. Use keyboard labeling, revision-aware saves, and annotation review queues. SAM assistance requires its optional model runtime. |
| Prepare training data | Check label balance, missing annotations and image similarity. Freeze dataset versions, preserve splits, and export datasets. |
| Train and compare | Configure background YOLO runs, inspect epoch metrics, cancel jobs, and compare saved experiments. Real training requires the optional ML runtime. |
| Manage models | Register trained checkpoints, inspect provenance, export artifacts, benchmark supported runtimes, and apply release quality policies. |
| Run inference | Predict on uploaded or stored images and inspect detections. Batch jobs support image, video and camera workflows with the relevant runtimes and inputs. |
| Work with geographic imagery | Place images on a map, import georeferenced rasters, search STAC imagery, and inspect labels alongside predictions. |

The app uses one React frontend, a FastAPI backend, and SQLite metadata with image and model artifacts on disk. Run it locally with a persistent catalog or use Docker Compose.

## Who it is for

- **Computer vision developers** building an image-to-model workflow and comparing experiments.
- **Annotators and dataset curators** who need labeling, review, dataset checks, and snapshots in the same workspace.
- **Medical imaging researchers** preparing 2D image datasets and region labels. Medical project recipes are available. DICOM/NIfTI studies, linked 3D viewing, and medical foundation model training are proposed next steps.
- **Remote sensing teams** working with aerial imagery, raster placement, STAC imports, and geospatial overlays.

## Quick start

### Run the Docker images

Install Docker with Compose, clone the repository, and start the versioned API and web images.

```bash
git clone https://github.com/mahdiyoussef/vision-studio.git
cd vision-studio
export DOCKERHUB_USERNAME=mahdiyoussef
export VISIONSTUDIO_VERSION="v$(cat VERSION)"
docker compose -f compose.release.yml up -d --wait
```

Open **http://127.0.0.1:8080**. The catalog and uploaded files persist in the Compose data volume. The stack binds to loopback for a trusted local workspace.

### Run from source

Use Python 3.12 and Node.js 24. Run the install from the repository root to use the shared npm workspace.

```bash
git clone https://github.com/mahdiyoussef/vision-studio.git
cd vision-studio
python3.12 -m venv .venv
.venv/bin/python -m pip install -r apps/backend/requirements-studio.txt
npm ci
npm run dev
```

Open **http://127.0.0.1:5173**. The frontend forwards `/api` to FastAPI on port 8000.

For CPU model training, install the optional ML packages in the same backend environment.

```bash
.venv/bin/python -m pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
.venv/bin/python -m pip install ultralytics
```

Choose an appropriate PyTorch installation for your accelerator when using a GPU.

### Try the image-to-model workflow

1. Create a project and define its label classes.
2. Upload images or use a project recipe's bundled practice image.
3. Draw labels, save them, and check the dataset.
4. Capture a dataset snapshot and launch a training run.
5. Open Runs & models to inspect the experiment and register its completed checkpoint.
6. Open Inference to run that model on an image.

Real training, inference, SAM assistance, and model export depend on the corresponding optional packages and model artifacts. Explicit demo runs are labeled in the app. Displayed metrics come from backend run and evaluation records.

## Workspace screenshots

Captured in Vision Studio with the bundled synthetic aerial practice imagery. The training and registry views show a CPU run from that dataset.

### Image labeling

Browse project images and draw, review, and save class-labeled bounding boxes.

![Labeling workspace showing aerial practice imagery with four annotated buildings and the project image library](assets/screenshots/labeling.webp)

### Model training

Choose a dataset snapshot and inspect the training configuration, epoch metrics, and job history.

![Training console showing the completed Aerial CPU baseline run, validation chart, and per-epoch metrics](assets/screenshots/training.webp)

### Runs and models

Review saved experiments, trace registered models to their runs, and prepare artifacts for evaluation or export.

![Runs and models workspace showing the aerial experiment and its registered model](assets/screenshots/runs-and-models.webp)

### GeoAI mapping

Place project imagery on the map and review its projected labels and geographic bounds.

![GeoAI workspace showing georeferenced aerial practice imagery and image-placement controls](assets/screenshots/geoai.webp)

## Help build Vision Studio

Contributors with experience in React, Python, computer vision, medical imaging, and geospatial data are welcome. Reproducible bug reports, documentation improvements, and feedback from real annotation workflows are useful contributions.

| Area | Concrete starting point | Where to look |
| --- | --- | --- |
| Frontend and usability | Improve keyboard access, import recovery, annotation feedback, or training setup. Include a screenshot and a description of the interaction you changed. | [Frontend guide](apps/frontend/README.md) |
| Backend and data integrity | Strengthen upload validation, snapshot reproducibility, job recovery, or API error handling. Include a small regression case. | [Backend guide](apps/backend/README.md) |
| Medical imaging | Propose a focused DICOM/NIfTI import, volume-viewing, MedSAM, or medical-metrics integration with reference data and expected outputs. | [Media modules](apps/backend/src/modules/media), [Labeling modules](apps/backend/src/modules/labeling) |
| Model integrations | Design a pinned Hugging Face import or a compatible LoRA trainer with artifact provenance and a measurable evaluation. | [Training modules](apps/backend/src/modules/training), [MLOps modules](apps/backend/src/modules/mlops) |
| GeoAI | Improve raster metadata handling, STAC import recovery, or label projection with a reproducible sample. | [GeoAI modules](apps/backend/src/modules/geoai) |
| Documentation and testing | Clarify setup, reproduce an issue, or add coverage for a workflow you use. | [Frontend tests](apps/frontend/src/features), [Backend tests](apps/backend/tests) |

For a first contribution, reproduce a problem or identify a small improvement, open an issue describing the expected behavior, and link your pull request to it. For a larger integration, describe the input format, API contract, model dependencies, and validation approach in an issue before implementation. Use synthetic or permitted public examples in reports and screenshots.

[Browse issues](https://github.com/mahdiyoussef/vision-studio/issues) · [Propose an improvement](https://github.com/mahdiyoussef/vision-studio/issues/new) · [Review pull requests](https://github.com/mahdiyoussef/vision-studio/pulls)

If Vision Studio helps your work, star the repository and share the workflow you used. That feedback helps shape which integrations and usability improvements come next.

## Development and testing

```bash
npm run lint:frontend
npm run test:frontend
npm run build
.venv/bin/python -m pip install -r apps/backend/requirements.txt
npm run test:backend
```

Frontend tests use Vitest and Testing Library. Backend tests use pytest. Browser and workflow tests live under `tests/e2e` and `tests/qa`. Some scenarios require optional ML or browser dependencies. CI runs frontend checks, the Studio API tests, and the legacy API checks on pull requests and pushes to `main`.

| Location | Responsibility |
| --- | --- |
| `apps/frontend` | Shared React, TypeScript and Vite web frontend. |
| `apps/backend` | FastAPI application, SQLite catalog, domain modules and Studio tests. |
| `packages/shared-types` | Shared TypeScript contracts. |
| `infra/migrations` | Alembic database migrations. |
| `tests` | Browser/workflow tests and legacy API tests. |
| `src/vision_studio` | Legacy Flask API for existing clients. |

The Studio web app uses SQLite. Import existing MongoDB records explicitly before expecting them in this catalog. Read the [architecture guide](docs/architecture.md) for module ownership and dependency conventions.

## Versioned releases

To release, update the root `VERSION` file to the next `MAJOR.MINOR.PATCH` version, such as `1.1.2`, and merge the change into `main`. CI runs for every pull request and push to `main`. When a push changes `VERSION` and CI passes, the release workflow builds and tests the Linux amd64 web stack.

To configure publishing for a fork, create the `vision-studio-api` and `vision-studio-web` Docker Hub repositories in your namespace. In **Settings → Secrets and variables → Actions** on GitHub, set `DOCKERHUB_USERNAME` as a repository variable or secret and set a push-capable `DOCKERHUB_TOKEN` as a repository secret.

The workflow creates the Git tag for the tested commit, pushes the API and web images to Docker Hub with that version, and attaches both image archives, the Compose file, image digests, and checksums to a draft GitHub Release. Review the draft's assets and publish it from GitHub Releases. If publication fails, rerun the failed workflow for that commit. Each release asset must be under 2 GiB. The container release uses the shared Studio API target. Azure deployment stays paused.

### Run a released build

Download `compose.release.yml` from the release. Set the Docker Hub namespace and version from its release manifest. The stack is intended for a trusted local workspace and binds its web port to loopback.

```bash
export DOCKERHUB_USERNAME=your_namespace
export VISIONSTUDIO_VERSION=VERSION_FROM_RELEASE
docker compose -f compose.release.yml up -d --wait
```

Open `http://127.0.0.1:8080`. To use the bundled image copies, verify `SHA256SUMS` and load each API and web archive with `docker image load -i <archive.tar.gz>` before starting Compose.

## Infrastructure

Azure deployment resources are under `terraform/` and `helm/`. They include Kubernetes, container registry, Cosmos DB, Blob Storage, and Key Vault resources for the existing deployment setup. The Azure deployment workflow is paused. Review the configuration for your environment before provisioning.

```bash
cd terraform/
terraform init
terraform plan
```

## License

Vision Studio is licensed under the [Apache License 2.0](LICENSE).

Copyright 2026 Vision Studio contributors.

Third-party dependencies, datasets, fonts, and model weights carry their respective licenses. Check the terms for each model or dataset you import or redistribute.
