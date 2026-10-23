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
