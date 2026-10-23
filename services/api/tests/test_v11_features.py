import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from services.api.models import Project, ProjectClass, MediaAsset, Annotation, TrainingRun, AugmentationRecipe
from services.api.services.annotation_linter import compute_box_iou, lint_single_annotation
from services.api.services.metrics_service import calculate_confusion_matrix, compute_pr_curve
from services.api.services.annotation_import_service import parse_pascal_voc, parse_cvat_xml, parse_labelme_json
from services.api.services.sahi_service import generate_slices, map_slice_box_to_global, nms_detections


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
    assert res.status_code == 200
    assert "matrix" in res.json()

    pr_res = await client.get(f"/training-runs/{run.id}/metrics/pr-curves/car")
    assert pr_res.status_code == 200
    assert "auc" in pr_res.json()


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
async def test_reproducibility_snapshot_api(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="Snapshot Project", task_type="detection")
    db_session.add(proj)
    await db_session.flush()

    run = TrainingRun(project_id=proj.id, name="Train-Snapshot", config_yaml="epochs: 1", status="completed")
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
    assert re_res.status_code == 201
    re_data = re_res.json()
    assert "Replay:" in re_data["name"]
    assert re_data["status"] == "queued"



@pytest.mark.asyncio
async def test_dataset_version_semantic_diff(client: AsyncClient, db_session: AsyncSession):
    from services.api.services.dataset_version_service import compute_dataset_diff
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
    from services.api.services.ensemble_service import weighted_box_fusion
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
    from services.api.services.sam_service import mask_to_polygons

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
async def test_sam_predict_endpoint(client: AsyncClient, db_session: AsyncSession):
    proj = Project(user_id="u1", name="SAM Project", task_type="segmentation")
    db_session.add(proj)
    await db_session.flush()

    media = MediaAsset(project_id=proj.id, filename="sam_test.jpg", file_path="/tmp/sam_test.jpg", width=400, height=400)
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


# --- F5: Explainability & Grad-CAM Tests ---

@pytest.mark.asyncio
async def test_saliency_and_explainability(client: AsyncClient):
    from services.api.services.saliency_service import GradCAMService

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
    from services.api.services.video_tracking_service import VideoTrackingService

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
    assert data["propagated_count"] > 0


# --- F14: RTSP / IP Camera Connector Tests ---

@pytest.mark.asyncio
async def test_camera_rtsp_and_snapshots(client: AsyncClient, db_session: AsyncSession):
    from services.api.services.camera_service import CameraService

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
    from services.api.services.edge_export_service import EdgeExportService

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
    from services.api.services.optuna_service import LocalHyperparameterSearchService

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
    assert data["completed_trials"] >= 1
    assert data["best_params"] is not None

