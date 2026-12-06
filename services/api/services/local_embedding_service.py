"""Local Embedding & Semantic Search Service.

Supports two backends:
1. CLIP (via ``transformers`` / ``sentence-transformers``) when installed — real
   aligned image/text semantics, model-versioned.
2. Deterministic color/gradient perceptual features — honest "visual similarity"
   fallback, clearly labelled.

The backend in use is reported alongside results so callers can distinguish
aligned semantic search from perceptual similarity.
"""

import hashlib
import os
from typing import List, Dict, Any, Optional
import cv2
import numpy as np

EMBEDDING_MODEL_VERSION = "visionstudio-perceptual-v1"
CLIP_MODEL_NAME = "sentence-transformers/clip-ViT-B-32"


class LocalEmbeddingService:
    """
    100% Offline Local Embedding & Semantic Search Service.

    Attempts to load a real CLIP model for aligned image/text semantics.
    Falls back to deterministic perceptual features when CLIP is unavailable.
    """

    def __init__(self, vector_dim: int = 512):
        self.vector_dim = vector_dim
        self._clip = None
        self._clip_processor = None
        self._backend = "perceptual"
        self._model_version = EMBEDDING_MODEL_VERSION
        self._try_load_clip()

    # ------------------------------------------------------------------
    # Backend selection
    # ------------------------------------------------------------------

    def _try_load_clip(self) -> None:
        """Try to load CLIP via sentence-transformers; degrade gracefully."""
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
            model = SentenceTransformer(CLIP_MODEL_NAME)
            self._clip = model
            self._backend = "clip"
            self._model_version = f"clip:{CLIP_MODEL_NAME}"
        except Exception:
            self._clip = None
            self._backend = "perceptual"
            self._model_version = EMBEDDING_MODEL_VERSION

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def model_version(self) -> str:
        return self._model_version

    # ------------------------------------------------------------------
    # Perceptual fallback (existing behavior, preserved)
    # ------------------------------------------------------------------

    def _embed_image_perceptual(self, image_path: str) -> np.ndarray:
        if os.path.exists(image_path):
            img = cv2.imread(image_path)
        else:
            img = np.zeros((224, 224, 3), dtype=np.uint8)
            cv2.circle(img, (112, 112), 50, (200, 150, 100), -1)

        if img is None:
            img = np.zeros((224, 224, 3), dtype=np.uint8)

        resized = cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA)

        hists = []
        for c in range(3):
            h = cv2.calcHist([resized], [c], None, [64], [0, 256]).flatten()
            hists.append(h)

        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3).flatten()
        step = max(1, len(gx) // 320)
        grad_features = gx[::step][:320]
        if len(grad_features) < 320:
            grad_features = np.pad(grad_features, (0, 320 - len(grad_features)))

        raw_vec = np.concatenate([hists[0], hists[1], hists[2], grad_features])
        assert len(raw_vec) == self.vector_dim

        norm = np.linalg.norm(raw_vec)
        if norm < 1e-9:
            vec = np.ones(self.vector_dim, dtype=np.float32) / np.sqrt(self.vector_dim)
        else:
            vec = (raw_vec / norm).astype(np.float32)

        return vec

    def _embed_text_perceptual(self, text: str) -> np.ndarray:
        """Deterministic text pseudo-embedding for local offline query matching."""
        hasher = hashlib.sha256()
        hasher.update(text.lower().strip().encode("utf-8"))
        seed = int(hasher.hexdigest()[:8], 16)
        rng = np.random.RandomState(seed)
        vec = rng.randn(self.vector_dim).astype(np.float32)
        return vec / np.linalg.norm(vec)

    # ------------------------------------------------------------------
    # CLIP-backed path
    # ------------------------------------------------------------------

    def _embed_image_clip(self, image_path: str) -> np.ndarray:
        assert self._clip is not None
        from PIL import Image  # type: ignore
        image = Image.open(image_path).convert("RGB")
        vec = self._clip.encode(image, convert_to_numpy=True, normalize_embeddings=True)
        return vec.astype(np.float32)

    def _embed_text_clip(self, text: str) -> np.ndarray:
        assert self._clip is not None
        vec = self._clip.encode(text, convert_to_numpy=True, normalize_embeddings=True)
        return vec.astype(np.float32)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def embed_image(self, image_path: str) -> np.ndarray:
        """Extracts a unit-normalized feature vector from an image."""
        if self._backend == "clip" and self._clip is not None:
            return self._embed_image_clip(image_path)
        return self._embed_image_perceptual(image_path)

    def embed_text(self, text: str) -> np.ndarray:
        """Converts search query text into the embedding space."""
        if self._backend == "clip" and self._clip is not None:
            return self._embed_text_clip(text)
        return self._embed_text_perceptual(text)

    @staticmethod
    def cosine_similarity(v1: np.ndarray, v2: np.ndarray) -> float:
        """Computes cosine similarity between two vectors."""
        dot = np.dot(v1, v2)
        norm1 = np.linalg.norm(v1)
        norm2 = np.linalg.norm(v2)
        if norm1 < 1e-9 or norm2 < 1e-9:
            return 0.0
        return float(dot / (norm1 * norm2))

    def rank_similar_images(
        self,
        query_vector: np.ndarray,
        corpus: List[Dict[str, Any]],
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """Ranks a list of {id, vector, ...} items by cosine similarity to query_vector."""
        scored = []
        for item in corpus:
            vec = item.get("vector")
            if vec is None:
                continue
            sim = self.cosine_similarity(query_vector, vec)
            scored.append({**item, "similarity_score": round(sim, 4)})

        scored.sort(key=lambda x: x["similarity_score"], reverse=True)
        return scored[:top_k]

    def cluster_embeddings(
        self,
        items: List[Dict[str, Any]],
        num_clusters: int = 3,
    ) -> List[Dict[str, Any]]:
        """Performs simple offline K-means clustering on image vectors."""
        if not items:
            return []

        vectors = np.array([item["vector"] for item in items if "vector" in item])
        if len(vectors) < num_clusters:
            num_clusters = max(1, len(vectors))

        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
        flags = cv2.KMEANS_RANDOM_CENTERS
        _compactness, labels, _centers = cv2.kmeans(
            vectors.astype(np.float32), num_clusters, None, criteria, 5, flags
        )

        clusters = []
        for c_id in range(num_clusters):
            assigned = [items[i]["id"] for i, lbl in enumerate(labels.flatten()) if lbl == c_id]
            clusters.append({
                "cluster_id": c_id,
                "size": len(assigned),
                "member_ids": assigned,
            })
        return clusters


# Singleton instance
local_embedding_service = LocalEmbeddingService()
