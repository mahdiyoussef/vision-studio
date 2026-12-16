"""Focused tests for backlog items #17, #18, #21, #24, #25, and #40."""

import io
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from apps.backend.src.shared.models import (
    BenchmarkResult,
    CameraRecord,
    DatasetVersion,
    MediaAsset,
    MediaGeoReference,
    ModelEvaluation,
    Project,
)
from apps.backend.src.modules.datasets.application.active_learning_service import ActiveLearningService
from apps.backend.src.modules.datasets.domain.frozen_dataset import format_yolo_seg, manifest_hash, polygon_to_points
from apps.backend.src.modules.datasets.application.dataset_snapshot_service import freeze_dataset, materialize_training_snapshot
from apps.backend.src.modules.inference.infrastructure.local_embedding_service import (
    EMBEDDING_MODEL_VERSION,
    LocalEmbeddingService,
)
from apps.backend.src.modules.mlops.application.model_evaluation import Detection, box, summarize_detections
from apps.backend.src.modules.training.infrastructure.optuna_service import LocalHyperparameterSearchService
from apps.backend.src.modules.datasets.application.synthetic_data_service import SyntheticDataService


def _write_png(path: Path, color: tuple[int, int, int], size=(100, 100), marker=None) -> Path:
    img = Image.new("RGB", size, color)
    if marker:
        img.putpixel(marker, (0, 0, 0))
    img.save(path, format="PNG")
    return path


@pytest.mark.asyncio
async def test_active_learning_queue_ranks_and_suppresses_duplicates(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path,
):
    project = Project(name="al-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    # Two images in the same capture group (second should be suppressed) + one distinct image
    img1 = _write_png(tmp_path / "cg1_a.png", (200, 50, 50), marker=(10, 10))
    img2 = _write_png(tmp_path / "cg1_b.png", (200, 50, 50), marker=(10, 10))
    img3 = _write_png(tmp_path / "distinct.png", (20, 180, 220), marker=(90, 90))

    db_session.add_all([
        MediaAsset(
            project_id=project.id, filename="cg1_a.png", file_path=str(img1),
            width=100, height=100, annotation_status="unannotated", capture_group="burst-1",
        ),
        MediaAsset(
            project_id=project.id, filename="cg1_b.png", file_path=str(img2),
            width=100, height=100, annotation_status="unannotated", capture_group="burst-1",
        ),
        MediaAsset(
            project_id=project.id, filename="distinct.png", file_path=str(img3),
            width=100, height=100, annotation_status="pending", capture_group="burst-2",
        ),
    ])
    await db_session.commit()

    # Service-level ranking with detection confidences: distinct.png has lower max_conf -> higher score
    svc = ActiveLearningService()
    media_rows = (await db_session.execute(
        MediaAsset.__table__.select().where(MediaAsset.project_id == project.id)
    )).mappings().all()
    by_name = {r["filename"]: r["id"] for r in media_rows}

    ranked = await svc.rank_candidates(
        db_session,
        project.id,
        limit=10,
        detection_results={
            by_name["cg1_a.png"]: [{"confidence": 0.92}],
            by_name["distinct.png"]: [{"confidence": 0.25}, {"confidence": 0.24}],
        },
    )
    filenames = [c["filename"] for c in ranked]
    assert "cg1_b.png" not in filenames  # adjacent capture_group suppressed
    assert filenames[0] == "distinct.png"  # lower confidence + higher entropy ranked first
    assert "low max confidence" in ranked[0]["rationale"]

    # API route check
    resp = await client.get(f"/projects/{project.id}/active-learning/queue?limit=5")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["project_id"] == project.id
    assert payload["count"] == len(payload["candidates"])
    assert payload["count"] >= 1


def test_local_embedding_service_reports_backend_and_version(tmp_path: Path):
    svc = LocalEmbeddingService()
    assert svc.backend in {"clip", "perceptual"}
    if svc.backend == "perceptual":
        assert svc.model_version == EMBEDDING_MODEL_VERSION

    img_a = _write_png(tmp_path / "a.png", (255, 0, 0))
    img_b = _write_png(tmp_path / "b.png", (0, 0, 255))
    vec_a = svc.embed_image(str(img_a))
    vec_b = svc.embed_image(str(img_b))
    assert vec_a.shape == (svc.vector_dim,)
    assert svc.cosine_similarity(vec_a, vec_a) == pytest.approx(1.0, abs=1e-4)

    ranked = svc.rank_similar_images(vec_a, [{"id": "b", "vector": vec_b}, {"id": "a", "vector": vec_a}], top_k=2)
    assert ranked[0]["id"] == "a"


def test_segmentation_snapshot_materialization(tmp_path: Path):
    img_a = _write_png(tmp_path / "seg_a.png", (10, 20, 30), size=(100, 100))
    img_b = _write_png(tmp_path / "seg_b.png", (40, 50, 60), size=(100, 100))

    assert polygon_to_points({"segmentation": [[10, 10, 50, 10, 50, 50]]}) == [[10, 10], [50, 10], [50, 50]]
    assert format_yolo_seg(0, [[10, 20], [50, 60]], 100, 100) == "0 0.100000 0.200000 0.500000 0.600000\n"

    blobs = tmp_path / "blobs"
    manifest = freeze_dataset(
        {
            "images": [
                {"id": 1, "source_path": str(img_a), "file_name": "seg_a.png", "width": 100, "height": 100, "capture_group": "g1"},
                {"id": 2, "source_path": str(img_b), "file_name": "seg_b.png", "width": 100, "height": 100, "capture_group": "g2"},
            ],
            "annotations": [
                {"id": 1, "image_id": 1, "category_id": 1, "bbox": [10, 10, 40, 40], "segmentation": [[10, 10, 50, 10, 50, 50]]},
                {"id": 2, "image_id": 2, "category_id": 1, "bbox": [20, 20, 30, 30], "segmentation": [[20, 20, 50, 20, 50, 50]]},
            ],
            "categories": [{"id": 1, "name": "defect"}],
        },
        0.5,
        blobs,
    )
    digest = manifest_hash(manifest)
    out_dir = tmp_path / "seg_train"
    data_yaml = materialize_training_snapshot(manifest, digest, blobs, out_dir, task_type="segment")
    assert data_yaml.exists()

    label_files = list((out_dir / "labels").rglob("*.txt"))
    assert len(label_files) == 2
    for lf in label_files:
        parts = lf.read_text(encoding="utf-8").strip().split()
        assert parts[0] == "0"
        assert len(parts) == 7  # class + 3 (x, y) normalized pairs


@pytest.mark.asyncio
async def test_durable_hyperparameter_search_persists_across_calls(
    client: AsyncClient, db_session: AsyncSession,
):
    project = Project(name="hp-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    resp = await client.post(
        f"/projects/{project.id}/hp-searches",
        json={"search_space": {"lr0": [0.001, 0.01], "batch": [8, 16]}, "n_trials": 3, "maximize_metric": "val/mAP50"},
    )
    assert resp.status_code == 201
    created = resp.json()
    search_id = created["search_id"]
    assert created["completed_trials"] == 0
    assert created["best_value"] is None
    assert created["total_trials"] == 3
    assert created["status"] == "running"

    # Record completed trials through the same service the worker uses.
    svc = LocalHyperparameterSearchService()
    await svc.record_trial(db_session, search_id, {"lr0": 0.001, "batch": 8}, metric_value=0.68, epoch=5)
    t2 = await svc.record_trial(db_session, search_id, {"lr0": 0.005, "batch": 16}, metric_value=0.81, epoch=5)
    t3 = await svc.record_trial(db_session, search_id, {"lr0": 0.003, "batch": 8}, metric_value=0.77, epoch=5)
    assert t2["trial_id"] == 2
    assert t3["trial_id"] == 3

    status_resp = await client.get(f"/hp-searches/{search_id}/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["status"] == "completed"
    assert status_data["completed_trials"] == 3
    assert status_data["best_value"] == pytest.approx(0.81, abs=1e-4)
    assert [t["trial_id"] for t in status_data["trials"]] == [1, 2, 3]


def test_evaluation_error_slicing_reconciles_totals():
    images = [
        {"id": 1, "file_name": "site_a.png", "capture_group": "site_a"},
        {"id": 2, "file_name": "site_b.png", "capture_group": "site_b"},
    ]
    # Small GT box (10x10=100 < 1024) missed on image 1; Large FP box (100x100=10000 >= 9216) on image 2
    labels = {1: [Detection(0, box(0, 0, 10, 10), 1.0)], 2: []}
    predictions = {1: [], 2: [Detection(0, box(0, 0, 100, 100), 0.9)]}
    report = summarize_detections(["car"], images, labels, predictions, "holdout")

    assert report["size_bin_errors"]["small"]["misses"] == {"car": 1}
    assert report["size_bin_errors"]["large"]["false_positives"] == {"car": 1}
    assert report["capture_group_errors"]["site_a"]["misses"] == {"car": 1}
    assert report["capture_group_errors"]["site_b"]["false_positives"] == {"car": 1}


@pytest.mark.asyncio
async def test_external_model_artifact_validation_and_listing(
    client: AsyncClient, db_session: AsyncSession, monkeypatch, tmp_path: Path,
):
    monkeypatch.chdir(tmp_path)
    project = Project(name="ext-model-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    # Reject non-ONNX extension
    bad_ext = await client.post(
        f"/projects/{project.id}/external-model-artifacts",
        files={"file": ("weights.pt", io.BytesIO(b"123"), "application/octet-stream")},
    )
    assert bad_ext.status_code == 422

    # Reject empty file
    empty = await client.post(
        f"/projects/{project.id}/external-model-artifacts",
        files={"file": ("empty.onnx", io.BytesIO(b""), "application/octet-stream")},
    )
    assert empty.status_code == 422

    # List is initially empty
    listed = await client.get(f"/projects/{project.id}/external-model-artifacts")
    assert listed.status_code == 200
    assert listed.json() == []


def test_seeded_synthetic_batch_is_reproducible_and_tracks_provenance(tmp_path: Path):
    bg1 = _write_png(tmp_path / "bg1.png", (40, 80, 120), size=(320, 240))
    bg2 = _write_png(tmp_path / "bg2.png", (120, 80, 40), size=(320, 240))
    fg1 = _write_png(tmp_path / "fg1.png", (200, 200, 10), size=(60, 60))
    fg2 = _write_png(tmp_path / "fg2.png", (10, 200, 200), size=(60, 60))

    svc = SyntheticDataService()
    run1 = svc.generate_synthetic_batch(
        str(tmp_path / "out1"), count=4, bg_paths=[str(bg1), str(bg2)], fg_paths=[str(fg1), str(fg2)], seed=42,
    )
    run2 = svc.generate_synthetic_batch(
        str(tmp_path / "out2"), count=4, bg_paths=[str(bg1), str(bg2)], fg_paths=[str(fg1), str(fg2)], seed=42,
    )

    assert [r["image_sha256"] for r in run1] == [r["image_sha256"] for r in run2]
    assert [r["label_hash"] for r in run1] == [r["label_hash"] for r in run2]
    assert all(r["is_synthetic"] and r["provenance"]["seed"] == 42 for r in run1)
    assert len({r["provenance"]["bg_source"] for r in run1}) >= 1


@pytest.mark.asyncio
async def test_compare_models_on_identical_frozen_inputs(
    client: AsyncClient, db_session: AsyncSession,
):
    project = Project(name="cmp-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    b1 = BenchmarkResult(
        project_id=project.id, format="onnx",
        latency_ms=12.0, size_mb=5.0, device="cpu", map50=0.70, map50_95=0.50,
    )
    b2 = BenchmarkResult(
        project_id=project.id, format="onnx",
        latency_ms=10.0, size_mb=4.5, device="cpu", map50=0.85, map50_95=0.62,
    )
    db_session.add_all([b1, b2])
    await db_session.commit()

    shared_report_meta = {
        "evaluation_split": "holdout",
        "evaluation_images": 2,
        "confidence_threshold": 0.25,
        "iou_threshold": 0.5,
        "runtime": "ONNX Runtime (CPU)",
    }
    e1 = ModelEvaluation(
        benchmark_id=b1.id, dataset_sha256="a" * 64, checkpoint_sha256="b" * 64,
        artifact_sha256="c" * 64, artifact_path="/tmp/m1.onnx",
        report={
            **shared_report_meta,
            "map50": 0.70, "map50_95": 0.50, "latency_ms": 12.0, "size_mb": 5.0,
            "errors": [{"image_id": 1, "media_id": "m-1", "filename": "1.png", "misses": {"car": 1}, "false_positives": {}}],
        },
    )
    e2 = ModelEvaluation(
        benchmark_id=b2.id, dataset_sha256="a" * 64, checkpoint_sha256="d" * 64,
        artifact_sha256="e" * 64, artifact_path="/tmp/m2.onnx",
        report={
            **shared_report_meta,
            "map50": 0.85, "map50_95": 0.62, "latency_ms": 10.0, "size_mb": 4.5,
            "errors": [{"image_id": 1, "media_id": "m-1", "filename": "1.png", "misses": {}, "false_positives": {"car": 1}}],
        },
    )
    db_session.add_all([e1, e2])
    await db_session.commit()

    resp = await client.get(f"/projects/{project.id}/models/compare?baseline_id={b1.id}&candidate_id={b2.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["deltas"]["map50"] == pytest.approx(0.15, abs=1e-4)
    assert len(data["changes"]["fixed_misses"]) == 1
    assert data["changes"]["fixed_misses"][0]["media_id"] == "m-1"
    assert len(data["changes"]["new_false_positives"]) == 1


@pytest.mark.asyncio
async def test_dataset_datasheet_reports_splits_and_missing_release_metadata(
    client: AsyncClient, db_session: AsyncSession,
):
    project = Project(name="ds-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    manifest = {
        "format": "visionstudio.frozen-dataset.v2",
        "train_ratio": 0.7,
        "holdout_ratio": 0.15,
        "categories": [{"id": 1, "name": "defect"}],
        "images": [
            {"id": 1, "file_name": "a.png", "split": "train", "capture_group": "g1"},
            {"id": 2, "file_name": "b.png", "split": "val", "capture_group": "g2"},
            {"id": 3, "file_name": "c.png", "split": "holdout", "capture_group": "g3"},
        ],
        "annotations": [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [0, 0, 10, 10]}],
    }
    dv = DatasetVersion(
        project_id=project.id, version=1, sha256=manifest_hash(manifest),
        image_count=3, annotation_count=1, train_ratio=0.7, holdout_ratio=0.15,
        manifest=manifest,
    )
    db_session.add(dv)
    await db_session.commit()

    resp = await client.get(f"/dataset-versions/{dv.id}/datasheet")
    assert resp.status_code == 200
    sheet = resp.json()
    assert sheet["split_counts"] == {"train": 1, "val": 1, "holdout": 1}
    assert sheet["class_distribution"] == {"defect": 1}
    assert sheet["capture_group_count"] == 3
    assert set(sheet["missing_release_metadata"]) == {"license", "intended_use"}
    assert sheet["release_ready"] is False


@pytest.mark.asyncio
async def test_spatial_split_audit_flags_overlapping_bounds_and_buffer(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path,
):
    project = Project(name="geo-split-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    p1 = _write_png(tmp_path / "g1.png", (10, 20, 30))
    p2 = _write_png(tmp_path / "g2.png", (40, 50, 60))
    a1 = MediaAsset(project_id=project.id, filename="g1.png", file_path=str(p1), width=100, height=100, capture_group="site-a")
    a2 = MediaAsset(project_id=project.id, filename="g2.png", file_path=str(p2), width=100, height=100, capture_group="site-b")
    db_session.add_all([a1, a2])
    await db_session.commit()

    geo_manifest = {
        "format": "visionstudio.frozen-dataset.v2",
        "train_ratio": 0.5,
        "holdout_ratio": 0.5,
        "categories": [],
        "images": [
            {"id": 1, "media_id": a1.id, "file_name": "g1.png", "split": "train", "capture_group": "site-a"},
            {"id": 2, "media_id": a2.id, "file_name": "g2.png", "split": "holdout", "capture_group": "site-b"},
        ],
        "annotations": [],
    }
    db_session.add(
        DatasetVersion(
            project_id=project.id, version=1, sha256=manifest_hash(geo_manifest),
            image_count=2, annotation_count=0, train_ratio=0.5, holdout_ratio=0.5,
            manifest=geo_manifest,
        )
    )
    db_session.add_all([
        MediaGeoReference(media_id=a1.id, south=10.0, west=10.0, north=10.1, east=10.1),
        MediaGeoReference(media_id=a2.id, south=10.05, west=10.05, north=10.15, east=10.15),
    ])
    await db_session.commit()

    resp = await client.get(f"/projects/{project.id}/geo/spatial-split-audit?buffer_deg=0.0")
    assert resp.status_code == 200
    audit = resp.json()
    assert audit["checked_items"] == 2
    assert audit["has_spatial_leakage"] is True
    assert len(audit["overlapping_pairs"]) == 1


@pytest.mark.asyncio
async def test_deployment_drift_evaluation_triggers_alert_on_shift(
    client: AsyncClient, db_session: AsyncSession,
):
    project = Project(name="drift-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    baseline = {
        "model_version_id": "mv-1",
        "mean_confidence": 0.85,
        "class_counts": {"car": 80, "person": 20},
        "confidence_bins": {"high": 80, "low": 20},
    }
    stable = {
        "window_id": "win-stable",
        "mean_confidence": 0.84,
        "class_counts": {"car": 79, "person": 21},
        "confidence_bins": {"high": 78, "low": 22},
    }
    shifted = {
        "window_id": "win-shift",
        "mean_confidence": 0.52,
        "class_counts": {"car": 15, "person": 85},
        "confidence_bins": {"high": 20, "low": 80},
        "sample_media_ids": ["m-1", "m-2"],
    }

    ok_resp = await client.post(f"/projects/{project.id}/drift/evaluate", json={"baseline": baseline, "current": stable})
    assert ok_resp.status_code == 200
    assert ok_resp.json()["drift_detected"] is False

    alert_resp = await client.post(f"/projects/{project.id}/drift/evaluate", json={"baseline": baseline, "current": shifted})
    assert alert_resp.status_code == 200
    alert_data = alert_resp.json()
    assert alert_data["drift_detected"] is True
    assert alert_data["review_sample_ids"] == ["m-1", "m-2"]
    assert any(a["type"] == "distribution_shift" for a in alert_data["alerts"])


@pytest.mark.asyncio
async def test_camera_fleet_diagnostics_masks_credentials(
    client: AsyncClient, db_session: AsyncSession,
):
    project = Project(name="cam-diag-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    db_session.add(
        CameraRecord(
            project_id=project.id,
            name="gate-cam",
            rtsp_url="rtsp://admin:supersecret@192.168.1.50:554/stream1",
        )
    )
    await db_session.commit()

    resp = await client.get(f"/projects/{project.id}/cameras/diagnostics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_cameras"] == 1
    assert data["ready_count"] == 1
    cam = data["cameras"][0]
    assert "supersecret" not in cam["masked_url"]
    assert "admin" not in cam["masked_url"]
    assert cam["masked_url"] == "rtsp://192.168.1.50:554/stream1"


@pytest.mark.asyncio
async def test_stac_raster_publish_preserves_source_lineage(
    db_session: AsyncSession, monkeypatch, tmp_path: Path,
):
    import apps.backend.src.modules.geoai.interface.geoai_router as geoai_router
    from types import SimpleNamespace

    monkeypatch.setattr(geoai_router, "STORAGE_DIR", str(tmp_path / "storage"))
    project = Project(name="stac-lineage-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (10, 100, 200)).save(buf, format="PNG")
    raster = SimpleNamespace(
        png=buf.getvalue(),
        width=32,
        height=32,
        bounds={"south": 1.0, "west": 2.0, "north": 1.5, "east": 2.5},
        metadata={
            "sha256": "deadbeef" * 8,
            "crs": "EPSG:4326",
            "bands": 3,
            "license": "CC-BY-4.0",
            "collection": "sentinel-2-l2a",
            "item_id": "S2A_ITEM_1",
            "asset": "visual",
        },
    )
    res = await geoai_router._publish_raster(project.id, "S2A_ITEM_1", "test-key", raster, db_session)
    asset = await db_session.get(MediaAsset, res["media_id"])
    assert asset is not None
    assert asset.source_lineage["source_sha256"] == "deadbeef" * 8
    assert asset.source_lineage["license"] == "CC-BY-4.0"
    assert asset.source_lineage["stac_collection"] == "sentinel-2-l2a"
    assert asset.source_lineage["crs"] == "EPSG:4326"


@pytest.mark.asyncio
async def test_augmentation_survival_warnings_and_capture_profiles(
    db_session: AsyncSession, tmp_path: Path,
):
    from apps.backend.src.shared.models import Annotation, AugmentationRecipe, ProjectClass
    from apps.backend.src.modules.augmentation.application.batch_augmentation_service import (
        CAPTURE_CONDITION_PROFILES,
        run_batch_augmentation_preview,
    )

    assert {"low_light", "motion_blur", "weather_glare"}.issubset(CAPTURE_CONDITION_PROFILES)

    project = Project(name="aug-warn-proj", task_type="detection", user_id="test-user")
    db_session.add(project)
    await db_session.commit()

    cls = ProjectClass(project_id=project.id, name="tiny_defect", color="#ff0000")
    db_session.add(cls)
    await db_session.commit()

    img_path = _write_png(tmp_path / "aug.png", (50, 50, 50), size=(200, 200))
    media = MediaAsset(project_id=project.id, filename="aug.png", file_path=str(img_path), width=200, height=200)
    db_session.add(media)
    await db_session.commit()

    # Tiny box near the corner so RandomSizedCrop drops it
    db_session.add(
        Annotation(
            media_id=media.id, project_class_id=cls.id, annotation_type="bbox",
            bbox={"x": 0.0, "y": 0.0, "w": 15.0, "h": 15.0}, coordinates={},
        )
    )
    recipe = AugmentationRecipe(
        project_id=project.id, name="crop-test",
        pipeline_spec=[{"name": "Crop", "params": {"x_min": 50, "y_min": 50, "x_max": 180, "y_max": 180, "p": 1.0}}],
    )
    db_session.add(recipe)
    await db_session.commit()

    report = await run_batch_augmentation_preview(recipe.id, db_session, sample_limit=4, seed=7)
    assert len(report["survival_warnings"]) == 1
    assert report["survival_warnings"][0]["class_name"] == "tiny_defect"
    assert report["survival_warnings"][0]["severity"] == "critical"


def test_workflow_runner_reuses_unchanged_steps_and_invalidates_downstream(tmp_path: Path):
    from apps.backend.src.modules.system.application.workflow_runner import StepSpec, WorkflowRunner

    state_file = tmp_path / "workflow.json"
    calls = []

    def make_steps(train_ratio: float):
        return [
            StepSpec("validate", {"ok": True}, lambda _out: calls.append("validate") or {"valid": True}, writes=[]),
            StepSpec("snapshot", {"train_ratio": train_ratio}, lambda _out: calls.append("snapshot") or {"ratio": train_ratio}, writes=["dataset_versions"]),
            StepSpec("evaluate", {"split": "holdout"}, lambda out: calls.append("evaluate") or {"eval_of": out["snapshot"]["ratio"]}, writes=["model_evaluations"]),
        ]

    runner = WorkflowRunner(state_path=state_file)
    first = runner.run(make_steps(0.8))
    assert [s["status"] for s in first["steps"]] == ["executed", "executed", "executed"]
    assert calls == ["validate", "snapshot", "evaluate"]

    # Second run with identical params reuses all steps after reload
    calls.clear()
    reloaded = WorkflowRunner(state_path=state_file)
    second = reloaded.run(make_steps(0.8))
    assert [s["status"] for s in second["steps"]] == ["reused", "reused", "reused"]
    assert calls == []

    # Changing snapshot param reuses validate, re-executes snapshot AND invalidates downstream evaluate
    calls.clear()
    third = reloaded.run(make_steps(0.7))
    assert [s["status"] for s in third["steps"]] == ["reused", "executed", "executed"]
    assert calls == ["snapshot", "evaluate"]
