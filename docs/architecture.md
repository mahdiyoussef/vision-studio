# Vision Studio architecture

The Studio web app uses React and FastAPI with a SQLite catalog. The repository also owns an independent Rust desktop workspace and a legacy Flask edge API. Start the Studio web app from the root with `npm ci`, a Python 3.12 environment installed from `apps/backend/requirements-studio.txt`, and `npm run dev`.

```text
apps/
  backend/src/
    main.py
    config/
    database/
    modules/<domain>/{interface,application,domain,infrastructure}/
    shared/
  frontend/src/
    App.tsx
    features/<domain>/{api,components,lib,pages}/
    services/
    shared/
  native/
crates/studio-engine/
infra/
packages/shared-types/
src/vision_studio/
tests/
```

## Domain ownership

| Domain | Backend ownership | Frontend ownership |
| --- | --- | --- |
| Projects | Project metadata and label classes | Project list and setup wizard |
| Media | Uploads, import sessions, image storage and thumbnails | Media client and import dialogs |
| Labeling | Annotation revisions, review, lint, CVAT and assisted labeling | Canvas, workspace panels, annotation and review clients |
| Datasets | Health, snapshots, splits, exports and synthetic intake | Snapshots, dataset health and dataset doctor |
| Augmentation | Recipes, previews and augmentation reports | Pipeline editing and preview components |
| Training | Job validation, state, queues and metrics | Training console and training client |
| Inference | Checkpoint lookup, prediction, camera jobs and semantic search | Inference workspace and clients for predictions, cameras and search |
| MLOps | Registry, model evaluation, experiments, artifacts and release | Run comparison, measured evaluation and registry clients |
| GeoAI | Raster placement, georeferencing and STAC | Map and raster import tools |
| System | Diagnostics and runtime endpoints | Settings and workspace shell |

Quick Start composes these features. Distributed ownership does not affect the existing public route paths, schema names, or database tables.

## Backend boundaries

- Put request validation, dependencies, status codes and response mapping in `interface/*_router.py`. The application entry point registers routers. Router aggregates keep related endpoints under their existing import and registration boundary.
- Put orchestration in `application/`. Use named functions that other modules can call without importing a router.
- Put framework-free rules and transformations in `domain/`. It owns calculations, geometry, manifest and revision rules. Pass the inputs explicitly.
- Put SQL queries, files, image libraries and remote clients in `infrastructure/`. Reuse the owning adapter. Common session, ORM and schema contracts keep their existing locations to maintain migration and runtime compatibility.
- The Studio migration and seed commands remain `npm run db:migrate` and `npm run db:seed`. Migration revisions live in `infra/migrations`.

## Frontend boundaries

- Put requests for a feature in `features/<domain>/api/`. Use the single transport in `services/apiClient.ts` and its existing runtime URL. `services/studioApi.ts` re-exports the existing client entry points for compatibility.
- Put feature presentation in `components/`, non-rendering feature logic in `lib/`, and workspace composition in `pages/`. The Labeling page owns selection, history, save and dialog orchestration. Its toolbar, media panel and review panel receive props and callbacks.
- Put reusable controls in `shared/`, and cross-app TypeScript contracts in `packages/shared-types`. Prefer co-located Vitest tests for feature code.
- The root npm lockfile and install serve all workspace packages. Vite writes its caches under root `node_modules`.

## Naming and verification

Use snake_case for Python modules and a `*_router.py` suffix for endpoint modules. Use kebab-case for feature folders and stylesheet filenames, PascalCase for React component files, and camelCase for TypeScript helpers and API files following their feature's existing convention.

Use the Studio and legacy pytest suites, TypeScript checking, the frontend build, and Vitest for changes. Compare the OpenAPI snapshot and exercise real browser flows after route and client moves. Run migrations and seeds against disposable catalogs. Keep Python import and frontend module checks within the changed responsibility boundaries.

Shared schema and model modules, the Training and GeoAI routers, and the Labeling canvas remain large files worth reviewing when their contracts next change. Treat dependency removal and changes to persistence or API behavior as separate work.
