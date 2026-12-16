from fastapi import APIRouter

from apps.backend.src.modules.datasets.interface.dataset_health_router import router as dataset_health_router
from apps.backend.src.modules.labeling.interface.lint_router import router as lint_router

router = APIRouter()
router.include_router(dataset_health_router)
router.include_router(lint_router)
