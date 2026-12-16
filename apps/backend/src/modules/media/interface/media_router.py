from fastapi import APIRouter

from apps.backend.src.modules.media.interface import media_assets_router
from apps.backend.src.modules.labeling.interface import annotations_router
from apps.backend.src.modules.datasets.interface import dataset_media_router
from apps.backend.src.modules.labeling.interface import review_router
from apps.backend.src.modules.inference.interface import camera_router
from apps.backend.src.modules.inference.interface import semantic_search_router

router = APIRouter()
router.include_router(media_assets_router.router)
router.include_router(annotations_router.router)
router.include_router(dataset_media_router.router)
router.include_router(annotations_router.imports_router)
router.include_router(review_router.router)
router.include_router(annotations_router.assist_router)
router.include_router(camera_router.router)
router.include_router(dataset_media_router.synthetic_router)
router.include_router(annotations_router.agreement_router)
router.include_router(semantic_search_router.router)
