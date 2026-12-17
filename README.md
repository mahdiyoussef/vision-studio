# <img src="apps/frontend/public/vision-studio.png" alt="" width="40" height="40"> Vision Studio

Vision Studio is a web workspace for medical, satellite, and general imagery. The single React frontend in `apps/frontend` is backed by the FastAPI implementation in `apps/backend` and a local SQLite catalog.

- **Data and labeling** covers imports, annotation, dataset preparation, and review.
- **Models** covers training runs, saved experiments, benchmarking, and image inference.
- **GeoAI** covers map-based review and georeferenced imagery.
- **Legacy edge API** lives in `src/vision_studio` and remains available to existing Flask API clients.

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

## Versioned releases

To release, update the root `VERSION` file to the next `MAJOR.MINOR.PATCH` version, such as `1.1.1`, and merge the change into `main`. CI runs for every pull request and push to `main`. When a push changes `VERSION` and CI passes, the release workflow builds and tests the Linux amd64 web stack.

Before the first `VERSION` file or a version bump lands on `main`, create the `vision-studio-api` and `vision-studio-web` Docker Hub repositories in your namespace. In **Settings → Secrets and variables → Actions** on GitHub, set `DOCKERHUB_USERNAME` as a repository variable or secret and set a push-capable `DOCKERHUB_TOKEN` as a repository secret.

The workflow creates the Git tag for the tested commit, pushes the API and web images to Docker Hub with that version, and attaches both image archives, the Compose file, image digests, and checksums to a draft GitHub Release. Review the draft's assets and publish it from GitHub Releases. If publication fails, rerun the failed workflow for that commit. Each release asset must be under 2 GiB. The container release uses the shared Studio API target. Azure deployment stays paused.

### Run a released build

Download `compose.release.yml` from the release. Set the Docker Hub namespace and version from its release manifest. The stack is intended for a trusted local workspace and binds its web port to loopback.

```bash
export DOCKERHUB_USERNAME=your_namespace
export VISIONSTUDIO_VERSION=VERSION_FROM_RELEASE
docker compose -f compose.release.yml up -d --wait
```

Open `http://127.0.0.1:8080`. To use the bundled image copies, verify `SHA256SUMS` and load each API and web archive with `docker image load -i <archive.tar.gz>` before starting Compose.

## Run from source

Use Python 3.12 and Node.js 24.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r apps/backend/requirements-studio.txt
npm ci
```

| Command | What it runs |
| --- | --- |
| `npm run dev` | Web frontend and API. Open `http://127.0.0.1:5173`. |
| `npm run build` | Production web bundle at `apps/frontend/dist`. |
| `docker compose up -d --build` | The web frontend and API on `http://127.0.0.1:8080` with a persistent SQLite volume. |

The browser uses the same-origin `/api` proxy. Existing MongoDB records require an explicit import before they appear in the shared Studio. See the [SQLite migration plan](docs/sqlite-migration-plan.md).

## Testing

```bash
npm run lint:frontend
npm run test:frontend
.venv/bin/python -m pip install -r apps/backend/requirements.txt
npm run test:backend
```

## Cloud Infrastructure (Azure)

The `terraform/` directory contains complete Infrastructure-as-Code to provision:
- Azure Kubernetes Service (AKS)
- Azure Container Registry (ACR)
- Azure Cosmos DB (MongoDB API)
- Azure Blob Storage (for MLOps active learning and model weights)
- Azure Key Vault & Application Insights

To deploy manually:
```bash
cd terraform/
terraform init
terraform apply
```
