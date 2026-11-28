import hashlib
import io
from pathlib import Path

import pytest
import yaml
from PIL import Image
from services.api.models import AugmentationRecipe, TrainingRecipeSnapshot
from services.api.routers import training as training_routes
from services.api.services import dataset_version_service, training_jobs, yolo_runner
from services.api.services.frozen_dataset import (
    freeze_dataset,
    manifest_hash,
    materialize_training_snapshot,
    validate_training_snapshot,
)
from services.api.services.training_service import run_training_job_background


def png_bytes(color, *, flipped=False):
    stream = io.BytesIO()
    image = Image.new("RGB", (100, 50), color)
    image.putpixel((99 if flipped else 0, 0), (0, 0, 0))
    image.save(stream, format="PNG")
    return stream.getvalue()


def test_snapshot_keeps_duplicate_images_together_and_verifies_archived_bytes(tmp_path):
    colors = ["red", "red", "blue"]
    images = []
    for index, color in enumerate(colors):
        path = tmp_path / f"{index}.png"
        path.write_bytes(png_bytes(color))
        images.append({
            "id": index + 1, "source_path": str(path), "file_name": path.name, "width": 100, "height": 50,
        })
    blobs = tmp_path / "blobs"
    manifest = freeze_dataset({"images": images, "annotations": [], "categories": []}, 0.8, blobs)
    assert len(list(blobs.iterdir())) == 2
    first, second, third = manifest["images"]
    assert first["sha256"] == second["sha256"]
    assert first["split"] == second["split"] != third["split"]
    assert all("source_path" not in image for image in manifest["images"])
    revision = manifest_hash(manifest)
    validate_training_snapshot(manifest, revision)
    (blobs / third["sha256"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="frozen image.*failed its integrity check"):
        materialize_training_snapshot(manifest, revision, blobs, tmp_path / "training")
    with pytest.raises(ValueError, match="manifest failed its integrity check"):
        validate_training_snapshot({**manifest, "train_ratio": 0.5}, revision)


@pytest.mark.asyncio
@pytest.mark.parametrize(("select_version", "with_recipe"), [(True, False), (False, False), (True, True)])
async def test_training_inputs_survive_live_annotation_changes_and_source_removal(
    client, db_session, monkeypatch, tmp_path, select_version, with_recipe,
):
    blobs = tmp_path / "snapshot-blobs"
    monkeypatch.setattr(dataset_version_service, "SNAPSHOT_BLOBS", blobs)

    monkeypatch.setattr(training_routes, "enqueue_training_run", training_jobs.enqueue_training_run)
    monkeypatch.setattr(yolo_runner, "is_ultralytics_available", lambda: True)
    monkeypatch.setattr(yolo_runner, "detect_device", lambda _device: "cpu")
    consumed = {}

    async def fake_yolo(**kwargs):
        data = yaml.safe_load(Path(kwargs["data_yaml_path"]).read_text())
        root = Path(data["path"])
        for split in ("train", "val"):
            [image] = (root / "images" / split).iterdir()
            [labels] = (root / "labels" / split).iterdir()
            consumed[hashlib.sha256(image.read_bytes()).hexdigest()] = labels.read_text()
        return {"checkpoint_path": None, "device": "cpu"}

    monkeypatch.setattr(yolo_runner, "run_epochs", fake_yolo)
    project = (await client.post("/projects", json={
        "name": "Frozen training", "task_type": "detection", "classes": [{"name": "Object"}],
    })).json()
    project_path = f"/projects/{project['id']}"
    upload = await client.post(f"{project_path}/media", files=[
        ("files", ("red.png", png_bytes("red"), "image/png")),
        ("files", ("blue.png", png_bytes("blue"), "image/png")),
    ])
    red, blue = upload.json()["media_assets"]
    annotation_path = f"/media/{red['id']}/annotations"
    original_box = {"x": 5, "y": 10, "w": 20, "h": 10}
    annotation = {"project_class_id": project["classes"][0]["id"], "bbox": original_box, "coordinates": original_box, "area": 200}
    assert (await client.post(annotation_path, json=[annotation])).is_success
    annotation_blue = f"/media/{blue['id']}/annotations"
    if with_recipe:
        assert (await client.post(annotation_blue, json=[annotation])).is_success
    body = {"name": "Frozen run", "config_yaml": "epochs: 1\nseed: 123"}
    if with_recipe:
        created = await client.post(f"{project_path}/augmentation-recipes", json={
            "name": "Mirror", "pipeline_spec": [{"name": "HorizontalFlip", "params": {"p": 1}}],
        })
        assert created.is_success, created.text
        body["augmentation_recipe_id"] = created.json()["id"]
    if select_version:
        version = await client.post(f"{project_path}/dataset-versions", json={})
        assert version.is_success, version.text
        body["dataset_version_id"] = version.json()["id"]

    submitted = await client.post(f"{project_path}/training-runs", json=body)
    assert submitted.status_code == 201, submitted.text
    run = submitted.json()
    if select_version:
        assert run["dataset_version_id"] == body["dataset_version_id"]
    manifest = (await client.get(f"/dataset-versions/{run['dataset_version_id']}/manifest")).json()["manifest"]
    assert manifest["images"][0]["media_id"] in {red["id"], blue["id"]}
    assert "annotation_id" in manifest["annotations"][0]

    if with_recipe:
        pinned_recipe = (await db_session.get(TrainingRecipeSnapshot, run["id"])).recipe
        assert pinned_recipe["seed"] == 123
        assert pinned_recipe["version"] == 1
        recipe = await db_session.get(AugmentationRecipe, body["augmentation_recipe_id"])
        recipe.version = 2
        recipe.pipeline_spec = [{"name": "VerticalFlip", "params": {"p": 1}}]
        await db_session.commit()

    assert (await client.post(annotation_path, json=[])).is_success
    Path(red["file_path"]).unlink()
    Path(blue["file_path"]).write_bytes(png_bytes("green"))
    await run_training_job_background(run["id"])
    completed = (await client.get(f"/training-runs/{run['id']}")).json()
    assert completed["status"] == "completed", completed
    expected = {}
    for color, media in [("red", red), ("blue", blue)]:
        image = next(item for item in manifest["images"] if item["media_id"] == media["id"])
        flipped = with_recipe and image["split"] == "train"
        target = hashlib.sha256(png_bytes(color, flipped=flipped)).hexdigest()
        center = "0.850000" if flipped else "0.150000"
        expected[target] = f"0 {center} 0.300000 0.200000 0.200000\n" if color == "red" or with_recipe else ""
    assert consumed == expected

    if with_recipe:
        replay = await client.post(f"/training-runs/{run['id']}/re-run")
        assert replay.status_code == 201, replay.text
        replay_record = await db_session.get(TrainingRecipeSnapshot, replay.json()["id"])
        assert replay_record.recipe == pinned_recipe
        assert replay.json()["dataset_version_id"] == run["dataset_version_id"]


def test_snapshot_groups_capture_sequences_transitively(tmp_path):
    inputs = [("red", "sequence A"), ("blue", "sequence a"), ("blue", "sequence B"), ("green", None)]
    rows = []
    for index, (color, group) in enumerate(inputs):
        source = tmp_path / f"{index}.png"
        source.write_bytes(png_bytes(color))
        rows.append({
            "id": index + 1, "source_path": str(source), "file_name": source.name, "width": 100,
            "height": 50, "capture_group": group,
        })
    manifest = freeze_dataset({"images": rows, "annotations": [], "categories": []}, 0.8, tmp_path / "blobs")
    first, second, third, independent = manifest["images"]
    assert first["split"] == second["split"] == third["split"]
    assert independent["split"] != third["split"]


def test_dataset_diff_tracks_saved_annotation_ids_across_reordering():
    from services.api.services.dataset_version_service import compute_dataset_diff
    from services.api.services.frozen_dataset import FORMAT

    image = {"id": 1, "media_id": "media-id", "file_name": "frame.png", "sha256": "hash", "split": "train"}
    annotation = {"id": 2, "annotation_id": "annotation-id", "image_id": 1, "category_id": 7, "bbox": [1, 2, 3, 4]}
    first = {"format": FORMAT, "images": [image], "annotations": [annotation], "categories": [{"id": 7, "name": "Object"}]}
    second = {**first, "images": [{**image, "id": 2, "capture_group": "First sequence"}],
              "annotations": [{**annotation, "id": 6, "image_id": 2, "bbox": [2, 2, 3, 4]}]}
    changed, = compute_dataset_diff(first, second)["changed_images"]
    assert changed["media_id"] == "media-id"
    assert changed["reasons"] == ["Capture group changed"]
    assert changed["annotations"] == [{"id": "annotation-id", "label": "Object", "change": "edited"}]
