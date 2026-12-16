import asyncio

from apps.backend.src.shared.models import TrainingRun
from apps.backend.src.modules.training.application.training_jobs import (
    cancel_training_job,
    claim_training_run,
    enqueue_training_run,
    finish_training_attempt,
    next_training_run,
    record_training_metric,
    renew_training_claim,
    training_events_after,
    training_stream_snapshot,
)
from apps.backend.src.modules.training.application.training_service import training_queue
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker


async def queued_demo(client, db_session):
    response = await client.post("/projects", json={
        "name": "Recovery QA", "task_type": "detection", "classes": [{"name": "Object"}],
    })
    assert response.status_code == 201
    run = TrainingRun(
        project_id=response.json()["id"], name="Recovery demo", status="queued",
        execution_mode="demo", config_yaml="epochs: 40",
    )
    await enqueue_training_run(db_session, run, None)
    return run.id


async def test_expired_claim_is_recovered_once_and_old_workers_cannot_write(client, db_session, db_engine):
    run_id = await queued_demo(client, db_session)
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)

    async def claim():
        async with sessions() as db:
            return await claim_training_run(db, run_id)

    first, second = await asyncio.gather(claim(), claim())
    winner, = [result for result in (first, second) if result is not None]
    assert winner.attempt == 1

    assert await renew_training_claim(db_session, run_id, winner.worker_token)
    assert await record_training_metric(db_session, run_id, winner.worker_token, 1, [{"epoch": 1}])
    assert await next_training_run(db_session) is None
    snapshot = await training_stream_snapshot(db_session, run_id)
    assert snapshot["metrics_history"] == [{"epoch": 1}]

    await db_session.execute(update(TrainingRun).where(TrainingRun.id == run_id).values(lease_expires_at=0))
    await db_session.commit()
    assert await next_training_run(db_session) == run_id
    recovered = await claim()
    assert recovered.attempt == 2
    assert recovered.metrics_history == []
    assert recovered.worker_token != winner.worker_token

    assert not await renew_training_claim(db_session, run_id, winner.worker_token)
    assert not await record_training_metric(db_session, run_id, winner.worker_token, 1, [{"epoch": 2}])
    assert not await finish_training_attempt(
        db_session, run_id, winner.worker_token, 1, "completed", checkpoint_path="/stale-checkpoint",
    )
    assert await record_training_metric(db_session, run_id, recovered.worker_token, 2, [{"epoch": 1}])
    assert await cancel_training_job(db_session, run_id)
    assert not await cancel_training_job(db_session, run_id)
    assert not await finish_training_attempt(db_session, run_id, recovered.worker_token, 2, "completed")
    assert await next_training_run(db_session) is None

    events = await training_events_after(db_session, run_id, snapshot["cursor"])
    assert [(event.get("status", "metric"), event["attempt"]) for event in events] == [
        ("running", 2), ("metric", 2), ("cancelled", 2),
    ]
    assert events[0]["reset_metrics"] is True
    assert len({event["cursor"] for event in events}) == len(events)
    assert (await training_stream_snapshot(db_session, run_id))["status"] == "cancelled"


async def test_graceful_shutdown_requeues_active_run_and_restart_retains_identity(client, db_session, db_engine):
    run_id = await queued_demo(client, db_session)
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)

    async def wait_for_epoch(attempt):
        async with asyncio.timeout(4):
            while True:
                async with sessions() as db:
                    view = await training_stream_snapshot(db, run_id)
                if view["attempt"] == attempt and view["metrics_history"]:
                    return view
                await asyncio.sleep(0.02)

    async with training_queue():
        first = await wait_for_epoch(1)
    parked = await training_stream_snapshot(db_session, run_id)
    assert parked["status"] == "queued"
    assert parked["metrics_history"][:1] == first["metrics_history"][:1]

    async with training_queue():
        recovered = await wait_for_epoch(2)
        assert recovered["metrics_history"][0]["epoch"] == 1
        await client.post(f"/training-runs/{run_id}/cancel")

    async with sessions() as db:
        row = await db.scalar(select(TrainingRun).where(TrainingRun.id == run_id))
    assert row.status == "cancelled"
    assert row.worker_token is None and row.lease_expires_at is None
    assert row.attempt == 2 and row.checkpoint_path is None


async def test_versioned_training_job_contract_supports_submit_reconnect_events_and_cancel(
    client, monkeypatch,
):
    from apps.backend.src.modules.training.interface import training_router as training_router

    monkeypatch.setattr(training_router, "enqueue_training_run", enqueue_training_run)
    project = await client.post("/projects", json={
        "name": "Versioned job API", "task_type": "detection", "classes": [{"name": "Object"}],
    })
    assert project.status_code == 201
    project_id = project.json()["id"]
    submitted = await client.post(f"/v1/projects/{project_id}/training-jobs", json={
        "name": "Rust client run", "model_variant": "yolov8n.pt",
        "config_yaml": "epochs: 1\nbatch: 8", "demo_mode": True,
    })
    assert submitted.status_code == 201, submitted.text
    body = submitted.json()
    assert body["protocol_version"] == 1
    run_id = body["job"]["id"]
    assert body["job"]["status"] == "queued"

    listed = await client.get(f"/v1/projects/{project_id}/training-jobs")
    assert listed.status_code == 200 and listed.json()["protocol_version"] == 1
    assert [job["id"] for job in listed.json()["jobs"]] == [run_id]
    assert (await client.get("/v1/projects/missing/training-jobs")).status_code == 404

    state = await client.get(f"/v1/training-jobs/{run_id}")
    assert state.status_code == 200 and state.json()["job"]["id"] == run_id
    replay = await client.get(f"/v1/training-jobs/{run_id}/events?after=0")
    assert replay.status_code == 200
    batch = replay.json()
    assert batch["protocol_version"] == 1
    assert batch["snapshot"]["status"] == "queued"
    assert batch["events"][0]["status"] == "queued"
    assert batch["next_cursor"] == batch["events"][-1]["cursor"]

    cancelled = await client.post(f"/v1/training-jobs/{run_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["protocol_version"] == 1
    assert cancelled.json()["job"]["status"] == "cancelled"
    later = await client.get(
        f"/v1/training-jobs/{run_id}/events?after={batch['next_cursor']}",
    )
    assert later.status_code == 200
    assert [event["status"] for event in later.json()["events"]] == ["cancelled"]
    assert (await client.get("/v1/training-jobs/missing")).status_code == 404
    assert (
        await client.get(f"/v1/training-jobs/{run_id}/events?after=999999")
    ).status_code == 409
