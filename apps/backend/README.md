# Vision Studio Backend (`apps/backend`)

FastAPI + SQLAlchemy (async) + SQLite service organized by Domain-Driven Design bounded contexts.

## Structure

- `src/main.py` — FastAPI application entrypoint and router wiring.
- `src/config/settings.py` — Environment and application settings.
- `src/database/` — Async SQLAlchemy engine/session and SQLite schema compatibility helpers.
- `src/shared/` — Cross-domain error handling, ORM models (`models.py`), and Pydantic schemas (`schemas.py`).
- `src/modules/<domain>/` — Bounded contexts (`projects`, `media`, `labeling`, `datasets`, `augmentation`, `training`, `inference`, `mlops`, `geoai`, `system`):
  - `domain/` — Domain rules, state invariants, and pure geometry/validation logic.
  - `application/` — Use cases and orchestration services.
  - `infrastructure/` — External integrations (ML runners, Optuna, CVAT, STAC, rasterio, cameras).
  - `interface/` — FastAPI routers. Media and MLOps compose routers from the modules that own each endpoint.

Place reusable prediction, storage, annotation, or dataset operations in the owning module. Route handlers call those operations through their application or infrastructure entry points. Schema compatibility and migration setup remain in `src/database` and `infra`. See the [architecture guide](../../docs/architecture.md).
- `tests/` — Pytest unit and integration test suites.

## Commands

```bash
PYTHONPATH=. python -m uvicorn apps.backend.src.main:app --reload --port 8000
PYTHONPATH=. pytest apps/backend/tests
```
