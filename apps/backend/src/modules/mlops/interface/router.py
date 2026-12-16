from fastapi import APIRouter

from apps.backend.src.modules.mlops.interface import (
    benchmark_router,
    experiment_router,
    export_router,
    registry_router,
)

router = APIRouter()
router.include_router(registry_router.router)
router.include_router(benchmark_router.router)
router.include_router(export_router.router)
router.include_router(experiment_router.router)
