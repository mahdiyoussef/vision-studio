# Vision Studio Frontend (`@vision-studio/frontend`)

React 18 + Vite + TypeScript + Tailwind CSS web application.

## Structure

- `src/features/<domain>/`: Bounded-context feature slices (`projects`, `media`, `labeling`, `datasets`, `augmentation`, `training`, `inference`, `mlops`, `geoai`, `settings`, `quick-start`).
  - `api/` — HTTP/WebSocket calls for this feature.
  - `components/` — Feature-specific UI components and co-located tests.
  - `pages/` — Top-level workspace views and co-located tests.
- `src/shared/`: Cross-feature UI primitives (`components/ui/`), shell layout (`Header`, `Sidebar`, `HealthIndicator`, `AppErrorBoundary`, `WorkspaceCommands`), and pure utilities (`lib/`).
- `src/services/`: Transport and runtime configuration (`apiClient.ts`, `runtimeOrigin.ts`, `runtimeSettings.ts`, `studioApi.ts`).

## Commands

```bash
npm run lint:frontend   # TypeScript typecheck
npm run test:frontend   # Vitest unit & component tests
npm run build           # Production Vite bundle -> dist/
```
