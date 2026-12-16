# Vision Studio Architecture

## Overview

Vision Studio is a single-frontend web platform (`apps/frontend`) backed by a modular FastAPI backend (`apps/backend`), sharing TypeScript API contracts in `packages/shared-types`.

## Bounded Contexts

| Domain | Backend (`apps/backend/src/modules/`) | Frontend (`apps/frontend/src/features/`) |
| --- | --- | --- |
| `projects` | `projects/` | `projects/` |
| `media` | `media/` | `media/` |
| `labeling` | `labeling/` | `labeling/` |
| `datasets` | `datasets/` | `datasets/` |
| `augmentation` | `augmentation/` | `augmentation/` |
| `training` | `training/` | `training/` |
| `inference` | `inference/` | `inference/` |
| `mlops` | `mlops/` | `mlops/` |
| `geoai` | `geoai/` | `geoai/` |
| `system` | `system/` | `settings/`, `quick-start/` |

## Dependency Rules

- **Backend layers:** `interface -> application -> domain` and `infrastructure -> domain`. The `domain` layer must never import from `interface`, `infrastructure`, or FastAPI.
- **Frontend layers:** `pages -> components -> api/services`. Features may import from `@/shared/*`, `@/services/*`, and `@vision-studio/shared-types`, and should avoid importing internals of another feature.
- **Path aliases:** Frontend imports use `@/*` (`apps/frontend/src/*`). Backend imports use absolute `apps.backend.src.*` paths from the repository root (`PYTHONPATH=.`).

## Where to Put New Code

1. **New backend endpoint or domain logic:** Add it under `apps/backend/src/modules/<domain>/{domain,application,infrastructure,interface}/` and register the router in `apps/backend/src/main.py`.
2. **New UI page, component, or API hook:** Add it under `apps/frontend/src/features/<domain>/{pages,components,api}/`.
3. **Reusable UI primitive or cross-cutting utility:** Add it under `apps/frontend/src/shared/{components,lib}/`.
4. **Shared TypeScript contract:** Add it to `packages/shared-types/src/index.ts`.
