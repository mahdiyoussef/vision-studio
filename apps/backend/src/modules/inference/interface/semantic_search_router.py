from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import (
    MediaAsset,
)
from apps.backend.src.shared.schemas import (
    ClusterListResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Media & Annotations"])


@router.post("/projects/{project_id}/search", response_model=SemanticSearchResponse)
async def search_semantic_images(
    project_id: str,
    body: SemanticSearchRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Performs 100% offline semantic image search using local normalized feature embeddings.
    """
    from apps.backend.src.modules.inference.infrastructure.local_embedding_service import (
        local_embedding_service,
    )

    media_items = (await db.execute(select(MediaAsset).where(MediaAsset.project_id == project_id))).scalars().all()

    query_vec = local_embedding_service.embed_text(body.query)

    corpus = []
    for m in media_items:
        # In a full run vectors are stored in column; here we generate on the fly
        vec = local_embedding_service.embed_image(m.file_path)
        corpus.append({
            "id": m.id,
            "filename": m.filename,
            "vector": vec,
        })

    ranked = local_embedding_service.rank_similar_images(query_vec, corpus, top_k=body.top_k)
    # Remove vector numpy array before returning JSON
    for r in ranked:
        r.pop("vector", None)

    return SemanticSearchResponse(
        query=body.query,
        total_results=len(ranked),
        results=ranked,
    )


@router.get("/projects/{project_id}/clusters", response_model=ClusterListResponse)
async def list_image_clusters(
    project_id: str,
    num_clusters: int = 3,
    db: AsyncSession = Depends(get_db)
):
    """
    Performs local clustering of project image embeddings to spot visual distribution gaps.
    """
    from apps.backend.src.modules.inference.infrastructure.local_embedding_service import (
        local_embedding_service,
    )

    media_items = (await db.execute(select(MediaAsset).where(MediaAsset.project_id == project_id))).scalars().all()

    items = []
    for m in media_items:
        vec = local_embedding_service.embed_image(m.file_path)
        items.append({"id": m.id, "vector": vec})

    clusters = local_embedding_service.cluster_embeddings(items, num_clusters=num_clusters)
    return ClusterListResponse(
        project_id=project_id,
        clusters=clusters,
    )
