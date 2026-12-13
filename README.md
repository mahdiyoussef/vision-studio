# Vision Studio

## Desktop workspace

Vision Studio Desktop includes keyboard-friendly annotation, dataset intake and review, training and inference, and a GeoAI map with local raster and satellite imagery import. The Electron app lives in `apps/desktop` and `apps/frontend`. Its Python API lives in `services/api`.

- [Build and run the desktop app](docs/electron-desktop-install.md)
- [Desktop roadmap and GeoAI walkthrough](docs/computer-vision-os-roadmap.md)

## Web and edge platform

Vision Studio is a platform designed to make Computer Vision **easy, accessible, and highly configurable**. Whether you are building smart applications, running visual intelligence tasks, or exploring AI, Vision Studio democratizes ML model deployment by abstracting the complexities of inference, hardware, and MLOps.

Unlike legacy hardcoded scripts, Vision Studio is a completely generic platform that can connect to any camera and execute any ML model. It is **100% configurable via a modern Web UI**.

## Key Features

1. **Universal Camera Support**: Connect to USB webcams (`UVCAdapter`), IP cameras (`RTSPAdapter`), or specialized machine vision cameras (like `MindVisionAdapter`).
2. **Pluggable ML Models**: Swap out YOLO object detection or UNet segmentation without changing the core application logic.
3. **Dynamic Rule Engine**: Define logic, regions of interest, and custom rules directly in the database or via the UI.
4. **Data Studio & MLOps**: Ingest datasets (e.g., from Kaggle), wrangle data, and automatically manage active learning. The system detects low-confidence inferences and pushes raw image frames to Blob Storage for human review and retraining.
5. **Edge & Cloud Native**: Deploy to the cloud via Azure Kubernetes Service (Terraform/Helm), or run it locally using the `docker-compose.yml` stack.

## Architecture

The project is built on **Domain-Driven Design (DDD)** and Clean Architecture.

- **`src/vision_studio/domain/`**: The pure-Python core. Contains Entities (`Project`, `Detection`), Value Objects, and Abstract Ports (`ICameraAdapter`, `IModelAdapter`). It has **zero dependencies** on infrastructure, ML frameworks, or APIs.
- **`src/vision_studio/application/`**: Orchestrates the flow. Contains Use Cases (`RunInferenceUseCase`, `ManageProjectUseCase`), Data Transfer Objects (DTOs), and the Dependency Injection container.
- **`src/vision_studio/infrastructure/`**: The concrete implementations. Connects to the outside world (MongoDB, Azure Blob Storage, Ultralytics YOLO, PyTorch UNet, OpenCV Webcams, etc.).
- **`src/vision_studio/presentation/`**: Exposes the system via a Flask REST API, WebRTC streaming endpoints, and a JWT authentication layer.
- **`frontend/`**: A modern React SPA built with Vite, Tailwind CSS v4, and Lucide Icons. It provides an intuitive visual editor for configuring projects, models, and data pipelines.

## Versioned releases

To release, update the root `VERSION` file to the next `MAJOR.MINOR.PATCH` version, such as `1.1.1`, and merge the change into `main`. CI runs for every pull request and push to `main`. When a push changes `VERSION` and CI passes, the release workflow builds and tests the Linux amd64 web stack and verifies the Linux x64 core Electron build.

Before the first `VERSION` file or a version bump lands on `main`, create the `vision-studio-api` and `vision-studio-web` Docker Hub repositories in your namespace. In **Settings → Secrets and variables → Actions** on GitHub, set `DOCKERHUB_USERNAME` as a repository variable or secret and set a push-capable `DOCKERHUB_TOKEN` as a repository secret.

The workflow creates the Git tag for the tested commit, pushes the API and web images to Docker Hub with that version, and attaches both image archives, the desktop build, the Compose file, image digests, and checksums to a draft GitHub Release. Review the draft's assets and publish it from GitHub Releases. If publication fails, rerun the failed workflow for that commit. Each release asset must be under 2 GiB. The container release uses the lightweight API target. The existing edge Docker build includes the camera, cloud, and GPU extras. Azure deployment stays paused.

### Run a released build

Download `compose.release.yml` from the release. Set the Docker Hub namespace and version from its release manifest. This stack binds its demo web login to local loopback.

```bash
export DOCKERHUB_USERNAME=your_namespace
export VISIONSTUDIO_VERSION=v1.1.0
export VISIONSTUDIO_JWT_SECRET="$(openssl rand -hex 32)"
docker compose -f compose.release.yml up -d --wait
```

Open `http://127.0.0.1:8080`. To use the bundled image copies, verify `SHA256SUMS` and load each API and web archive with `docker image load -i <archive.tar.gz>` before starting Compose. Compose pulls MongoDB if its image is absent. To run the desktop build, extract the `visionstudio-*-linux-x64.tar.gz` archive into a new directory and launch the `visionstudio` executable there.

## Installation & Setup

We recommend using Python 3.11+ and Node.js 20+.

### 1. Backend Setup

```bash
# Create a virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies and the vision_studio package
pip install -e .[dev,test,cameras,azure,gpu]
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```
The React UI will be available at `http://localhost:5173` (or the port specified in terminal).

### 3. Edge Deployment (Docker Compose)

For edge computing deployments or quick local evaluation, start the local stack:

```bash
make edge-up
```
This will launch the Flask API, the React UI, a local MongoDB instance, and the Cloud Sync agent.

## User Interface (React)

The Vision Studio Frontend features:
- **Projects Dashboard**: Manage unlimited computer vision projects and domains.
- **Project Details**: Configure Domain Settings, Rules, and Camera Hardware in one place.
- **Live Inference Monitor**: Real-time WebRTC inference streaming with live HUD overlays, FPS metrics, and analytics.
- **Data Studio & Training**: Visually inspect the Model Registry, configure Confidence Thresholds, ingest datasets, and train/fine-tune custom YOLO or ResNet models directly from the browser!
- **Filter Pipeline**: Build sequential image pre-processing graphs with live before/after previews.
- **Analytics & Telemetry**: Live charts and real-time hardware telemetry (CPU, GPU, Storage).

## Testing

Run the test suite to ensure the domain rules are intact:

```bash
PYTHONPATH=src pytest tests/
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
