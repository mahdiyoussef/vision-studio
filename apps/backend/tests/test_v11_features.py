import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from apps.backend.src.shared.models import (
    Project,
    ProjectClass,
    MediaAsset,
    Annotation,
    TrainingRun,
    AugmentationRecipe,
    MediaGeoReference,
)
from apps.backend.src.modules.labeling.domain.annotation_linter import compute_box_iou, lint_single_annotation
from apps.backend.src.modules.mlops.application.metrics_service import calculate_confusion_matrix, compute_pr_curve
from apps.backend.src.modules.media.application.annotation_import_service import parse_pascal_voc, parse_cvat_xml, parse_labelme_json
from apps.backend.src.modules.inference.infrastructure.sahi_service import generate_slices, map_slice_box_to_global, nms_detections


@pytest.mark.asyncio
async def test_box_iou_and_linter_rules():
    # 1. IoU calculation
    b1 = {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}
    b2 = {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}
    assert compute_box_iou(b1, b2) == pytest.approx(1.0)

    b3 = {"x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2}
    assert compute_box_iou(b1, b3) == 0.0

    # 2. Tiny Box rule
    ann_tiny = Annotation(
        media_id="m1",
        project_class_id="c1",
        annotation_type="box",
        coordinates={"x": 0.5, "y": 0.5, "w": 0.005, "h": 0.005},
        bbox={"x": 0.5, "y": 0.5, "w": 0.005, "h": 0.005},
    )
    flags = lint_single_annotation(ann_tiny)
    rules = [f[0] for f in flags]
    assert "TINY_BOX" in rules

    # 3. Truncated Box rule (touching border)
    ann_trunc = Annotation(
        media_id="m1",
        project_class_id="c1",
        annotation_type="box",
        coordinates={"x": 0.0, "y": 0.2, "w": 0.4, "h": 0.4},
        bbox={"x": 0.0, "y": 0.2, "w": 0.4, "h": 0.4},
    )
    flags = lint_single_annotation(ann_trunc)
    rules = [f[0] for f in flags]
    assert "TRUNCATED_BOX" in rules

    # 4. Aspect Ratio Outlier
    ann_skinny = Annotation(
        media_id="m1",
        project_class_id="c1",
        annotation_type="box",
        coordinates={"x": 0.2, "y": 0.2, "w": 0.02, "h": 0.5},
        bbox={"x": 0.2, "y": 0.2, "w": 0.02, "h": 0.5},
    )
    flags = lint_single_annotation(ann_skinny)
    rules = [f[0] for f in flags]
    assert "ASPECT_RATIO_OUTLIER" in rules


@pytest.mark.asyncio
async def test_linter_api_flow(client: AsyncClient, db_session: AsyncSession):
    # Setup project and annotations
    proj = Project(user_id="u1", name="Lint Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    cls = ProjectClass(project_id=proj.id, name="car", color="#FF0000")
    db_session.add(cls)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="test.jpg", file_path="/tmp/test.jpg", width=1000, height=1000)
    db_session.add(media)
    await db_session.flush()

    # Add duplicate annotations (same class, identical coords)
    ann1 = Annotation(media_id=media.id, project_class_id=cls.id, coordinates={}, bbox={"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3})
    ann2 = Annotation(media_id=media.id, project_class_id=cls.id, coordinates={}, bbox={"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3})
    db_session.add_all([ann1, ann2])
    await db_session.commit()

    # Run linter
    res = await client.post(f"/projects/{proj.id}/lint")
    assert res.status_code == 200
    data = res.json()
    assert data["total_flags"] >= 1
    dup_flags = [f for f in data["flags"] if f["rule"] == "DUPLICATE_BOX"]
    assert len(dup_flags) >= 1
    flag_id = dup_flags[0]["id"]

    # Dismiss flag
    patch_res = await client.patch(f"/projects/{proj.id}/lint/{flag_id}/dismiss")
    assert patch_res.status_code == 200
    assert patch_res.json()["dismissed"] is True


@pytest.mark.asyncio
async def test_task_aware_linter_rules_and_dismissal(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Segmentation Lint", task_type="segmentation")
    db_session.add(proj)
    await db_session.flush()
    cls = ProjectClass(project_id=proj.id, name="roof", color="#FF0000")
    db_session.add(cls)
    await db_session.flush()
    media = MediaAsset(project_id=proj.id, filename="roof.jpg", file_path="/tmp/roof.jpg",
                       width=100, height=100)
    db_session.add(media)
    await db_session.flush()
    db_session.add(MediaGeoReference(
        media_id=media.id,
        west=-8.0,
        south=30.0,
        east=-7.9,
        north=30.1,
        source_metadata={"georeference": "embedded"},
    ))
    box = Annotation(
        media_id=media.id,
        project_class_id=cls.id,
        annotation_type="box",
        coordinates={"x": 10, "y": 10, "w": 20, "h": 20},
        bbox={"x": 10, "y": 10, "w": 20, "h": 20},
        area=400,
    )
    db_session.add(box)
    await db_session.commit()

    first = await client.post(f"/projects/{proj.id}/lint")
    assert first.status_code == 200
    rules = {flag["rule"] for flag in first.json()["flags"]}
    assert "SEGMENTATION_NON_MASK_GEOMETRY" in rules
    assert "GEOAI_CRS_UNDECLARED" in rules
    assert all(flag["rule_version"] == 3 for flag in first.json()["flags"])

    segmentation_flag = next(
        flag for flag in first.json()["flags"]
        if flag["rule"] == "SEGMENTATION_NON_MASK_GEOMETRY"
    )
    dismissed = await client.patch(
        f"/projects/{proj.id}/lint/{segmentation_flag['id']}/dismiss",
        json={"reason": "Temporary detection-style review"},
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["dismissal_reason"] == "Temporary detection-style review"

    second = await client.post(f"/projects/{proj.id}/lint")
    assert second.status_code == 200
    assert "SEGMENTATION_NON_MASK_GEOMETRY" not in {
        flag["rule"] for flag in second.json()["flags"]
    }
    assert second.json()["dismissed_count"] >= 1


@pytest.mark.asyncio
async def test_confusion_matrix_and_pr_curve(client: AsyncClient, db_session: AsyncSession):
    classes = ["car", "pedestrian"]
    gt = [
        {"class_name": "car", "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}},
        {"class_name": "pedestrian", "bbox": {"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.3}},
    ]
    preds = [
        {"class_name": "car", "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}, "confidence": 0.9},
        {"class_name": "car", "bbox": {"x": 0.8, "y": 0.8, "w": 0.1, "h": 0.1}, "confidence": 0.4},  # background false positive
    ]

    cm = calculate_confusion_matrix(classes, gt, preds, iou_threshold=0.5)
    assert cm["matrix"][0][0] == 1  # true positive car
    assert cm["background_false_positives"][0] == 1  # 1 false positive car
    assert cm["background_false_negatives"][1] == 1  # 1 missed pedestrian

    pr = compute_pr_curve("car", [{"confidence": 0.9, "is_true_positive": True}], total_positives=1)
    assert pr["auc"] > 0.0
    assert len(pr["points"]) >= 1

    # Test API endpoints
    proj = Project(user_id="u1", name="Metrics Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    run = TrainingRun(project_id=proj.id, name="Run-1", config_yaml="epochs: 1", status="completed")
    db_session.add(run)
    await db_session.commit()

    res = await client.get(f"/training-runs/{run.id}/metrics/confusion-matrix")
    assert res.status_code == 409
    assert "measured ONNX benchmark" in res.json()["detail"]

    pr_res = await client.get(f"/training-runs/{run.id}/metrics/pr-curves/car")
    assert pr_res.status_code == 409
    assert "measured ONNX benchmark" in pr_res.json()["detail"]


@pytest.mark.asyncio
async def test_multi_format_annotation_parsers():
    # 1. Pascal VOC XML
    voc_xml = """<annotation>
        <size><width>1000</width><height>800</height></size>
        <object>
            <name>dog</name>
            <bndbox><xmin>100</xmin><ymin>200</ymin><xmax>300</xmax><ymax>500</ymax></bndbox>
        </object>
    </annotation>"""
    voc_items = parse_pascal_voc(voc_xml)
    assert len(voc_items) == 1
    assert voc_items[0]["class_name"] == "dog"
    assert voc_items[0]["bbox"]["x"] == 0.1
    assert voc_items[0]["bbox"]["y"] == 0.25
    assert voc_items[0]["bbox"]["w"] == 0.2
    assert voc_items[0]["bbox"]["h"] == 0.375

    # 2. CVAT XML
    cvat_xml = """<annotations>
        <image id="1" name="frame_1.jpg" width="1000" height="500">
            <box label="truck" xtl="200" ytl="100" xbr="500" ybr="300" />
        </image>
    </annotations>"""
    cvat_items = parse_cvat_xml(cvat_xml)
    assert len(cvat_items) == 1
    assert cvat_items[0]["class_name"] == "truck"
    assert cvat_items[0]["bbox"]["x"] == 0.2
    assert cvat_items[0]["bbox"]["w"] == 0.3

    # 3. LabelMe JSON
    labelme_json = """{
        "imageWidth": 800,
        "imageHeight": 600,
        "shapes": [
            {
                "label": "sign",
                "points": [[100, 150], [200, 250]],
                "shape_type": "rectangle"
            }
        ]
    }"""
    labelme_items = parse_labelme_json(labelme_json)
    assert len(labelme_items) == 1
    assert labelme_items[0]["class_name"] == "sign"


@pytest.mark.asyncio
async def test_sahi_sliced_inference_helpers():
    # 1. Slice grid generation
    slices = generate_slices(image_width=1920, image_height=1080, slice_width=640, slice_height=640, overlap_width_ratio=0.2, overlap_height_ratio=0.2)
    assert len(slices) >= 4
    for x1, y1, x2, y2 in slices:
        assert x1 >= 0 and y1 >= 0
        assert x2 <= 1920 and y2 <= 1080

    # 2. Coordinate mapping
    slice_box = {"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.1}
    first_slice = (0, 0, 640, 640)
    glob_box = map_slice_box_to_global(slice_box, first_slice, image_width=1000, image_height=1000)
    assert glob_box["x"] == pytest.approx(0.32, abs=0.01)

    # 3. NMS detection merging
    dets = [
        {"class_name": "car", "confidence": 0.9, "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}},
        {"class_name": "car", "confidence": 0.6, "bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}},  # duplicate
        {"class_name": "pedestrian", "confidence": 0.8, "bbox": {"x": 0.5, "y": 0.5, "w": 0.1, "h": 0.2}},
    ]
    merged = nms_detections(dets, iou_threshold=0.5)
    assert len(merged) == 2


@pytest.mark.asyncio
async def test_batch_augmentation_preview_api(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Batch Aug Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="sample.jpg", file_path="/tmp/sample.jpg", width=400, height=300)
    db_session.add(media)
    await db_session.flush()

    recipe = AugmentationRecipe(
        project_id=proj.id,
        name="Recipe-Flip",
        version=1,
        pipeline_spec=[{"name": "HorizontalFlip", "params": {"p": 1.0}}],
    )
    db_session.add(recipe)
    await db_session.commit()

    res = await client.post(f"/augmentation-recipes/{recipe.id}/batch-preview")
    assert res.status_code == 200
    data = res.json()
    assert "overall_survival_rate" in data
    assert "samples" in data
    assert len(data["samples"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "replay_status"), [("unknown", 409), ("demo", 201)])
async def test_reproducibility_snapshot_api(client: AsyncClient, db_session: AsyncSession, mode, replay_status):
    proj = Project(user_id="u1", name="Snapshot Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    run = TrainingRun(
        project_id=proj.id, name="Train-Snapshot", config_yaml="epochs: 1", status="completed", execution_mode=mode,
    )
    db_session.add(run)
    await db_session.commit()

    # Get snapshot
    res = await client.get(f"/training-runs/{run.id}/snapshot")
    assert res.status_code == 200
    data = res.json()
    assert "snapshot_data" in data
    assert "python_version" in data["snapshot_data"]
    assert "installed_packages" in data["snapshot_data"]

    # Re-run from snapshot
    re_res = await client.post(f"/training-runs/{run.id}/re-run")
    assert re_res.status_code == replay_status
    re_data = re_res.json()
    if mode == "demo":
        assert "Replay:" in re_data["name"]
        assert re_data["status"] == "queued"
        assert re_data["execution_mode"] == "demo"
    else:
        assert "no frozen dataset" in re_data["detail"]



@pytest.mark.asyncio
async def test_dataset_version_semantic_diff(client: AsyncClient, db_session: AsyncSession):
    from apps.backend.src.modules.datasets.application.dataset_version_service import compute_dataset_diff
    m1 = {
        "images": [{"id": "1", "file_name": "img1.jpg"}, {"id": "2", "file_name": "img2.jpg"}],
        "categories": [{"id": 1, "name": "car"}],
        "annotations": [{"id": "a1", "category_id": 1}, {"id": "a2", "category_id": 1}],
    }
    m2 = {
        "images": [{"id": "1", "file_name": "img1.jpg"}, {"id": "3", "file_name": "img3.jpg"}],
        "categories": [{"id": 1, "name": "car"}, {"id": 2, "name": "bus"}],
        "annotations": [{"id": "a1", "category_id": 1}, {"id": "a3", "category_id": 2}],
    }

    diff = compute_dataset_diff(m1, m2)
    assert "img3.jpg" in diff["added_images"]
    assert "img2.jpg" in diff["removed_images"]
    assert diff["common_images_count"] == 1
    assert diff["class_distribution_deltas"]["bus"] == 1
    assert diff["class_distribution_deltas"]["car"] == -1


@pytest.mark.asyncio
async def test_weighted_box_fusion():
    from apps.backend.src.modules.mlops.application.ensemble_service import weighted_box_fusion
    m1_preds = [
        {"bbox": {"x": 0.10, "y": 0.10, "w": 0.20, "h": 0.20}, "confidence": 0.90, "class_name": "car", "class_id": "c1"},
    ]
    m2_preds = [
        {"bbox": {"x": 0.12, "y": 0.12, "w": 0.20, "h": 0.20}, "confidence": 0.80, "class_name": "car", "class_id": "c1"},
    ]

    fused = weighted_box_fusion([m1_preds, m2_preds], weights=[1.0, 1.0], iou_threshold=0.5)
    assert len(fused) == 1
    f_box = fused[0]["bbox"]
    # Coords should be weighted between 0.10 and 0.12
    assert 0.10 < f_box["x"] < 0.12
    assert 0.10 < f_box["y"] < 0.12
    assert fused[0]["cluster_size"] == 2


@pytest.mark.asyncio
async def test_review_workflow_api(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Review Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="review_sample.jpg", file_path="/tmp/rev.jpg", width=400, height=300)
    db_session.add(media)
    await db_session.commit()

    # 1. Update review status
    res = await client.post(
        f"/projects/{proj.id}/media/{media.id}/review",
        json={"status": "changes_requested", "notes": "Bounding box on pedestrian is too tight"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "changes_requested"
    assert "too tight" in res.json()["notes"]

    # 2. Get review
    get_res = await client.get(f"/projects/{proj.id}/media/{media.id}/review")
    assert get_res.status_code == 200
    assert get_res.json()["status"] == "changes_requested"

    # 3. Check review queue
    queue_res = await client.get(f"/projects/{proj.id}/review-queue")
    assert queue_res.status_code == 200
    items = queue_res.json()
    assert len(items) >= 1
    assert items[0]["review_status"] == "changes_requested"


# --- F1: SAM 2 Auto-Segmentation Tests ---

@pytest.mark.asyncio
async def test_sam_mask_to_polygon_simplification_reduces_vertex_count():
    import numpy as np
    import cv2
    from apps.backend.src.modules.labeling.application.sam_service import mask_to_polygons

    # Create a dense circle mask
    mask = np.zeros((300, 300), dtype=np.uint8)
    cv2.circle(mask, (150, 150), 80, 255, -1)

    # Low tolerance vs high tolerance
    fine_polys = mask_to_polygons(mask, tolerance=0.5)
    coarse_polys = mask_to_polygons(mask, tolerance=4.0)

    assert len(fine_polys) == 1
    assert len(coarse_polys) == 1
    fine_count = len(fine_polys[0])
    coarse_count = len(coarse_polys[0])

    # Douglas-Peucker simplification should significantly reduce vertices
    assert coarse_count < fine_count
    assert coarse_count >= 3


@pytest.mark.asyncio
async def test_sam_predict_endpoint(client: AsyncClient, db_session: AsyncSession, tmp_path):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (400, 400), "black")
    ImageDraw.Draw(image).ellipse((170, 170, 230, 230), fill="white")
    image.save(tmp_path / "sam_test.jpg")
    proj = Project(user_id="u1", name="SAM Project", task_type="segmentation")
    db_session.add(proj)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="sam_test.jpg", file_path=str(tmp_path / "sam_test.jpg"), width=400, height=400)
    db_session.add(media)
    await db_session.commit()

    res = await client.post(
        f"/media/{media.id}/sam/predict",
        json={"points": [[200, 200]], "labels": [1], "tolerance": 2.0},
    )
    assert res.status_code == 200
    data = res.json()
    assert len(data["polygons"]) >= 1
    assert len(data["polygons"][0]) >= 3
    assert data["area"] > 0
    assert "x" in data["bbox"]
    assert data["scores"] == []


@pytest.mark.asyncio
async def test_sam_endpoint_reports_real_adapter_provenance(client: AsyncClient, db_session: AsyncSession, tmp_path, monkeypatch):
    from apps.backend.src.modules.labeling.application import sam_service
    proj = Project(user_id="u1", name="SAM Adapter", task_type="segmentation")
    db_session.add(proj)
    await db_session.flush()
    checkpoint = tmp_path / "sam-checkpoint.pt"
    checkpoint.write_bytes(b"sam fixture")
    from PIL import Image
    Image.new("RGB", (200, 200)).save(tmp_path / "sam-adapter.jpg")
    media = MediaAsset(project_id=proj.id, filename="sam-adapter.jpg",
                       file_path=str(tmp_path / "sam-adapter.jpg"), width=200, height=200)
    db_session.add(media)
    await db_session.commit()

    def adapter(image, points, labels, box_hint):
        import numpy as np
        mask = np.zeros((200, 200), dtype=np.uint8)
        mask[40:160, 50:150] = 255
        return mask, 0.91, "sam", str(checkpoint)

    monkeypatch.setattr(sam_service, "_predict_with_installed_sam", adapter)
    res = await client.post(
        f"/media/{media.id}/sam/predict",
        json={"points": [[100, 100], [10, 10]], "labels": [1, 0], "tolerance": 2.0},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["adapter"] == "sam"
    assert data["model_id"].startswith("sam:")
    assert len(data["checkpoint_sha256"]) == 64
    assert data["prompt"]["positive_points"] == 1
    assert data["prompt"]["negative_points"] == 1


# --- F5: Explainability & Grad-CAM Tests ---

@pytest.mark.asyncio
async def test_saliency_and_explainability(client: AsyncClient):
    from apps.backend.src.modules.mlops.application.saliency_service import GradCAMService

    service = GradCAMService(target_layer="backbone.cv3")
    assert service.get_target_layer() == "backbone.cv3"

    res = service.compute_saliency(image_path="/tmp/non_existent.jpg")
    assert res["cam_type"] == "GradCAM"
    assert res["image_width"] == 640
    assert res["image_height"] == 480
    assert res["base64_overlay"].startswith("data:image/png;base64,")

    # API Endpoint test
    api_res = await client.post(
        "/models/dummy_model/explain",
        json={"target_class": "vehicle", "layer": "backbone.cv3"},
    )
    assert api_res.status_code == 200
    data = api_res.json()
    assert data["cam_type"] == "GradCAM"
    assert data["target_layer"] == "backbone.cv3"


# --- F2: Video Label Propagation Tests ---

@pytest.mark.asyncio
async def test_video_box_propagation(client: AsyncClient, db_session: AsyncSession):
    from apps.backend.src.modules.labeling.application.video_tracking_service import VideoTrackingService

    tracker = VideoTrackingService(tracker_type="csrt")
    annots = [
        {"id": "a1", "bbox": {"x": 100, "y": 100, "w": 40, "h": 40}, "project_class_id": "c1", "vx": 3.0, "vy": 1.0},
        {"id": "a2", "bbox": {"x": 200, "y": 200, "w": 50, "h": 50}, "project_class_id": "c2", "vx": -2.0, "vy": 0.0},
    ]

    # Propagate 5 frames
    propagated = tracker.propagate_boxes(start_frame=0, end_frame=5, source_annotations=annots)
    assert len(propagated) == 10  # 2 boxes * 5 frames
    assert all(p["is_propagated"] is True for p in propagated)
    assert all(p["propagation_source_frame"] == 0 for p in propagated)

    # Frame 1 vs Frame 5 displacement
    f1 = [p for p in propagated if p["frame_index"] == 1 and p["project_class_id"] == "c1"][0]
    f5 = [p for p in propagated if p["frame_index"] == 5 and p["project_class_id"] == "c1"][0]
    assert f5["bbox"]["x"] > f1["bbox"]["x"]

    # API endpoint test
    proj = Project(user_id="u1", name="Video Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="video_frame0.jpg", file_path="/tmp/f0.jpg")
    db_session.add(media)
    await db_session.commit()

    api_res = await client.post(
        f"/media/video/{media.id}/propagate",
        json={"start_frame": 0, "end_frame": 3, "tracker": "csrt"},
    )
    assert api_res.status_code == 200
    data = api_res.json()
    assert data["propagated_count"] == 0


# --- F14: RTSP / IP Camera Connector Tests ---

@pytest.mark.asyncio
async def test_camera_rtsp_and_snapshots(client: AsyncClient, db_session: AsyncSession, monkeypatch):
    import numpy as np
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService

    # Exercise snapshot registration with a local generated frame instead of connecting to a camera.
    class FixtureCapture:
        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((40, 60, 3), dtype=np.uint8)

        def release(self):
            pass

    monkeypatch.setattr("apps.backend.src.modules.inference.application.inference_sources.cv2.VideoCapture", lambda *_: FixtureCapture())

    # 1. URL validation
    assert CameraService.validate_stream_url("rtsp://admin:pass@192.168.1.50:554/stream1") is True
    assert CameraService.validate_stream_url("rtsps://camera.local:322/live") is True
    assert CameraService.validate_stream_url("http://192.168.1.100/mjpg/video.mjpg") is True
    assert CameraService.validate_stream_url("ftp://192.168.1.50/file.mp4") is False
    assert CameraService.validate_stream_url("invalid_url") is False

    # 2. Credential encryption
    enc = CameraService.encrypt_credential("secret_password_123")
    assert enc != "secret_password_123"
    assert len(enc) == 64

    # 3. Create camera in project
    proj = Project(user_id="u1", name="Camera Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    res = await client.post(
        f"/projects/{proj.id}/cameras",
        json={
            "name": "Entrance IP Camera",
            "rtsp_url": "rtsp://192.168.1.120:554/ch0",
            "username": "admin",
            "password": "camera_password_xyz",
        },
    )
    assert res.status_code == 201
    cam_id = res.json()["id"]
    assert res.json()["has_credentials"] is True

    # 4. List cameras
    list_res = await client.get(f"/projects/{proj.id}/cameras")
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 1

    # 5. Grab snapshot
    snap_res = await client.post(f"/cameras/{cam_id}/snapshot")
    assert snap_res.status_code == 200
    snap_data = snap_res.json()
    assert snap_data["media_id"] is not None
    assert snap_data["width"] > 0


# --- F9: Edge Deploy Preset Generator Tests ---

@pytest.mark.asyncio
async def test_edge_export_presets(client: AsyncClient):
    from apps.backend.src.modules.mlops.application.edge_export_service import EdgeExportService

    presets = EdgeExportService.list_presets()
    preset_ids = [p["preset_id"] for p in presets]
    assert "jetson_orin" in preset_ids
    assert "coral_edge_tpu" in preset_ids
    assert "ncs2_openvino" in preset_ids
    assert "browser_onnx" in preset_ids

    readme = EdgeExportService.generate_deploy_readme("jetson_orin", "yolov8_traffic")
    assert "NVIDIA Jetson Orin" in readme
    assert "infer_sample.py" in readme

    # API Endpoints
    list_res = await client.get("/models/edge-presets")
    assert list_res.status_code == 200
    assert len(list_res.json()) >= 4

    export_res = await client.post(
        "/models/dummy_model_v1/export/edge",
        json={"target_preset": "jetson_orin"},
    )
    assert export_res.status_code == 200
    bundle = export_res.json()
    assert bundle["format"] == "engine"
    assert "infer_sample.py" in bundle["readme_md"]
    assert "run_inference" in bundle["infer_script_py"]


# --- F4: Hyperparameter Search Optuna Tests ---

@pytest.mark.asyncio
async def test_hyperparameter_search_service(client: AsyncClient, db_session: AsyncSession):
    from apps.backend.src.modules.training.infrastructure.optuna_service import LocalHyperparameterSearchService

    svc = LocalHyperparameterSearchService()
    search_space = {"lr": [1e-4, 1e-2], "batch": [8, 16, 32], "momentum": [0.85, 0.95]}

    params = svc.sample_parameters(search_space)
    assert 1e-4 <= params["lr"] <= 1e-2
    assert params["batch"] in [8, 16, 32]
    assert 0.85 <= params["momentum"] <= 0.95

    # API Workflow
    proj = Project(user_id="u1", name="HP Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    create_res = await client.post(
        f"/projects/{proj.id}/hp-searches",
        json={"search_space": search_space, "n_trials": 5, "maximize_metric": "val/mAP50"},
    )
    assert create_res.status_code == 201
    search_id = create_res.json()["search_id"]

    status_res = await client.get(f"/hp-searches/{search_id}/status")
    assert status_res.status_code == 200
    data = status_res.json()
    assert data["completed_trials"] == 0
    assert data["best_params"] is None


# --- F11: Synthetic Data Generator Tests ---

@pytest.mark.asyncio
async def test_synthetic_data_generation(client: AsyncClient, db_session: AsyncSession):
    import numpy as np
    from apps.backend.src.modules.datasets.application.synthetic_data_service import SyntheticDataService

    svc = SyntheticDataService()
    bg = np.zeros((300, 400, 3), dtype=np.uint8)
    fg = np.ones((50, 50, 3), dtype=np.uint8) * 200

    comp, bbox = svc.composite_object(bg, fg, (200, 150), scale=1.0)
    assert comp.shape == (300, 400, 3)
    assert 0.0 <= bbox["x"] <= 1.0
    assert 0.0 <= bbox["y"] <= 1.0
    assert bbox["w"] > 0
    assert bbox["h"] > 0

    # API Endpoint
    proj = Project(user_id="u1", name="Synth Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    res = await client.post(
        f"/projects/{proj.id}/synthetic-batches",
        json={"count": 3},
    )
    assert res.status_code == 201
    data = res.json()
    assert data["count"] == 3
    assert len(data["samples"]) == 3
    assert data["samples"][0]["is_synthetic"] is True


# --- F12: Inter-Annotator Agreement (IAA) Tests ---

@pytest.mark.asyncio
async def test_iaa_scoring_service_and_api(client: AsyncClient, db_session: AsyncSession):
    from apps.backend.src.modules.labeling.application.iaa_service import IAAService

    svc = IAAService()

    # 1. Cohen's Kappa
    identical_a = ["cat", "dog", "bird"]
    identical_b = ["cat", "dog", "bird"]
    assert svc.compute_cohens_kappa(identical_a, identical_b) == 1.0

    mixed_a = ["cat", "dog", "cat", "dog"]
    mixed_b = ["cat", "cat", "dog", "dog"]
    kappa = svc.compute_cohens_kappa(mixed_a, mixed_b)
    assert -1.0 <= kappa <= 1.0

    # 2. Pairwise Box IoU
    box1 = {"bbox": {"x": 10, "y": 10, "w": 20, "h": 20}}
    box2 = {"bbox": {"x": 10, "y": 10, "w": 20, "h": 20}}
    stats = svc.compute_pairwise_detection_agreement([box1], [box2], iou_threshold=0.5)
    assert stats["mean_iou"] == pytest.approx(1.0)
    assert stats["match_rate"] == 1.0

    # 3. API Endpoint
    proj = Project(user_id="u1", name="IAA Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    api_res = await client.post(
        f"/projects/{proj.id}/iaa-report",
        json={"annotator_a": "ann1", "annotator_b": "ann2", "iou_threshold": 0.5},
    )
    assert api_res.status_code == 200
    res_data = api_res.json()
    assert "cohens_kappa" in res_data
    assert "mean_box_iou" in res_data
    assert "match_rate" in res_data


# --- F13: Model Distillation Pipeline Tests ---

@pytest.mark.asyncio
async def test_model_distillation(client: AsyncClient, db_session: AsyncSession):
    import numpy as np
    from apps.backend.src.modules.mlops.application.distillation_service import DistillationService

    s_logits = np.array([2.0, 1.0, 0.1])
    t_logits = np.array([3.0, 0.8, 0.2])

    # Temperature scaling softening
    p_t1 = DistillationService.softmax_with_temperature(t_logits, temperature=1.0)
    p_t3 = DistillationService.softmax_with_temperature(t_logits, temperature=3.0)
    # Higher temperature distribution should have higher entropy (max prob is lower)
    assert np.max(p_t3) < np.max(p_t1)

    # Combined KD loss
    loss_dict = DistillationService.compute_kd_loss(
        student_logits=s_logits,
        teacher_logits=t_logits,
        hard_target_index=0,
        temperature=2.0,
        alpha=0.5,
    )
    assert loss_dict["total_loss"] > 0
    assert loss_dict["kd_loss"] > 0

    # API Endpoint
    proj = Project(user_id="u1", name="Distill Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    api_res = await client.post(
        f"/projects/{proj.id}/distillation-runs",
        json={"teacher_model_id": "m_teacher", "student_variant": "yolov8n.pt", "epochs": 20, "temperature": 2.0, "alpha": 0.5},
    )
    assert api_res.status_code == 201
    plan = api_res.json()
    assert plan["student_variant"] == "yolov8n.pt"
    assert plan["temperature"] == 2.0


# --- F18: Custom Model Adapter Plugins Tests ---

@pytest.mark.asyncio
async def test_plugin_adapter_service_and_api(client: AsyncClient, monkeypatch):
    from apps.backend.src.modules.system.application.plugin_adapter_service import CVStudioModelAdapter, plugin_manager

    class TestAdapter(CVStudioModelAdapter):
        def train(self, config, dataset_path, output_dir):
            return {}

        def val(self, checkpoint, dataset_path):
            return {}

        def infer(self, checkpoint, image_path, conf=0.25):
            return []

        def export(self, checkpoint, format, **kwargs):
            return f"{checkpoint}.{format}"

    with pytest.raises(TypeError):
        plugin_manager.register_plugin("invalid", object())

    api_res = await client.get("/plugins")
    assert api_res.status_code == 200
    assert api_res.json() == []
    monkeypatch.setattr(plugin_manager, "_plugins", {})
    adapter = TestAdapter()
    plugin_manager.register_plugin("registered_detector", adapter)
    assert plugin_manager.get_plugin("registered_detector") is adapter
    assert (await client.get("/plugins")).json() == [
        {"plugin_name": "registered_detector", "plugin_class": "TestAdapter", "status": "active"},
    ]


# --- F20: Local Semantic Search & Clustering Tests ---

@pytest.mark.asyncio
async def test_semantic_search_and_clustering(client: AsyncClient, db_session: AsyncSession):
    import numpy as np
    from apps.backend.src.modules.inference.infrastructure.local_embedding_service import local_embedding_service

    # 1. Unit Normalization
    vec = local_embedding_service.embed_image("/tmp/dummy.jpg")
    assert len(vec) == 512
    norm = np.linalg.norm(vec)
    assert norm == pytest.approx(1.0, abs=1e-4)

    # 2. Cosine similarity
    sim_self = local_embedding_service.cosine_similarity(vec, vec)
    assert sim_self == pytest.approx(1.0, abs=1e-4)

    # 3. API Endpoints
    proj = Project(user_id="u1", name="Search Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    m1 = MediaAsset(project_id=proj.id, filename="img1.jpg", file_path="/tmp/img1.jpg")
    m2 = MediaAsset(project_id=proj.id, filename="img2.jpg", file_path="/tmp/img2.jpg")
    db_session.add_all([m1, m2])
    await db_session.commit()

    # Search
    search_res = await client.post(
        f"/projects/{proj.id}/search",
        json={"query": "pedestrian crossing", "top_k": 2},
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total_results"] == 2
    assert "similarity_score" in search_data["results"][0]

    # Clusters
    cluster_res = await client.get(f"/projects/{proj.id}/clusters?num_clusters=2")
    assert cluster_res.status_code == 200
    cluster_data = cluster_res.json()
    assert len(cluster_data["clusters"]) >= 1


@pytest.mark.asyncio
async def test_independent_review_assignments_submissions_iaa_and_adjudication(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Adjudication", task_type="detection")
    db_session.add(proj)
    await db_session.flush()
    cls = ProjectClass(project_id=proj.id, name="car", color="#FF0000")
    db_session.add(cls)
    await db_session.flush()
    media = MediaAsset(project_id=proj.id, filename="review.png", file_path="/tmp/review.png",
                       width=100, height=100)
    db_session.add(media)
    await db_session.commit()

    revision = (await client.get(f"/media/{media.id}/annotations")).headers["ETag"]
    assignment_a = await client.post(
        f"/projects/{proj.id}/review-assignments",
        json={"media_id": media.id, "reviewer_name": "Reviewer A"},
    )
    assert assignment_a.status_code == 200, assignment_a.text
    assignment_b = await client.post(
        f"/projects/{proj.id}/review-assignments",
        json={"media_id": media.id, "reviewer_name": "Reviewer B"},
    )
    assert assignment_b.status_code == 200

    box_a = {
        "project_class_id": cls.id,
        "annotation_type": "box",
        "coordinates": {"x": 10, "y": 10, "w": 20, "h": 20},
        "bbox": {"x": 10, "y": 10, "w": 20, "h": 20},
        "area": 400,
    }
    box_b = {
        **box_a,
        "coordinates": {"x": 12, "y": 12, "w": 20, "h": 20},
        "bbox": {"x": 12, "y": 12, "w": 20, "h": 20},
    }
    submitted_a = await client.post(
        f"/projects/{proj.id}/review-assignments/{assignment_a.json()['id']}/submissions",
        json={"annotation_revision": revision, "annotations": [box_a]},
    )
    submitted_b = await client.post(
        f"/projects/{proj.id}/review-assignments/{assignment_b.json()['id']}/submissions",
        json={"annotation_revision": revision, "annotations": [box_b]},
    )
    assert submitted_a.status_code == 200
    assert submitted_b.status_code == 200

    duplicate = await client.post(
        f"/projects/{proj.id}/review-assignments/{assignment_a.json()['id']}/submissions",
        json={"annotation_revision": revision, "annotations": [box_a]},
    )
    assert duplicate.status_code == 409

    iaa = await client.post(
        f"/projects/{proj.id}/iaa-report",
        json={"annotator_a": "Reviewer A", "annotator_b": "Reviewer B", "iou_threshold": 0.5},
    )
    assert iaa.status_code == 200
    report = iaa.json()
    assert report["total_comparisons"] == 1
    assert report["match_rate"] == 1.0
    assert report["mean_box_iou"] > 0.5

    adjudicated = await client.post(
        f"/projects/{proj.id}/media/{media.id}/adjudicate",
        json={
            "reviewer_name": "Lead Reviewer",
            "chosen_submission_id": submitted_b.json()["id"],
            "annotation_revision": revision,
            "notes": "Reviewer B geometry is preferred.",
        },
    )
    assert adjudicated.status_code == 200, adjudicated.text
    saved = await client.get(f"/media/{media.id}/annotations")
    assert saved.status_code == 200
    assert saved.json()[0]["bbox"] == {"x": 12.0, "y": 12.0, "w": 20.0, "h": 20.0}


@pytest.mark.asyncio
async def test_training_preflight_and_environment_drift(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Training Preflight", task_type="detection")
    db_session.add(proj)
    await db_session.flush()
    run = TrainingRun(
        project_id=proj.id,
        name="Preflight run",
        config_yaml="epochs: 2\nbatch: 4\nimgsz: 320",
        status="completed",
        execution_mode="demo",
    )
    db_session.add(run)
    await db_session.commit()

    preflight = await client.post(
        f"/projects/{proj.id}/training-preflight",
        json={
            "name": "Preflight run",
            "model_variant": "yolov8n.pt",
            "config_yaml": "epochs: 2\nbatch: 4\nimgsz: 320",
            "demo_mode": True,
        },
    )
    assert preflight.status_code == 200, preflight.text
    report = preflight.json()
    assert report["ready"] is True
    assert report["mode"] == "demo"
    assert report["resolved_config"]["epochs"] == 2

    drift = await client.get(f"/training-runs/{run.id}/environment-drift")
    assert drift.status_code == 200
    drift_report = drift.json()
    assert "python" in drift_report
    assert "git_commit" in drift_report
    assert "packages" in drift_report


