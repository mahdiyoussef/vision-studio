"""Durable claims and events for local training jobs."""

from time import time
from uuid import uuid4

from apps.backend.src.shared.models import TrainingEvent, TrainingRecipeSnapshot, TrainingRun
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

LEASE_SECONDS = 12
TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


def _recoverable(now: int):
    return or_(
        TrainingRun.status == "queued",
        and_(TrainingRun.status == "running", or_(
            TrainingRun.lease_expires_at.is_(None), TrainingRun.lease_expires_at <= now,
        )),
    )


def _owned(run_id: str, token: str, now: int):
    return (
        TrainingRun.id == run_id, TrainingRun.status == "running",
        TrainingRun.worker_token == token, TrainingRun.lease_expires_at > now,
    )


def _event(db: AsyncSession, run_id: str, payload: dict):
    db.add(TrainingEvent(training_run_id=run_id, payload=payload))


async def enqueue_training_run(db: AsyncSession, run: TrainingRun, recipe: dict | None):
    db.add(run)
    await db.flush()
    if recipe is not None:
        db.add(TrainingRecipeSnapshot(training_run_id=run.id, recipe=recipe))
    _event(db, run.id, {"type": "status", "status": "queued", "attempt": 0})
    await db.commit()
    await db.refresh(run)


async def next_training_run(db: AsyncSession) -> str | None:
    return await db.scalar(
        select(TrainingRun.id)
        .where(_recoverable(int(time())))
        .order_by(TrainingRun.created_at, TrainingRun.id)
        .limit(1)
    )


async def claim_training_run(db: AsyncSession, run_id: str) -> TrainingRun | None:
    now = int(time())
    token = str(uuid4())
    attempt = await db.scalar(
        update(TrainingRun).where(TrainingRun.id == run_id, _recoverable(now))
        .values(
            status="running", attempt=TrainingRun.attempt + 1, worker_token=token,
            lease_expires_at=now + LEASE_SECONDS, metrics_history=[], checkpoint_path=None,
            device=None, best_metric=None, error_message=None,
        )
        .returning(TrainingRun.attempt)
        .execution_options(synchronize_session=False)
    )
    if attempt is None:
        await db.rollback()
        return None
    _event(db, run_id, {"type": "status", "status": "running", "attempt": attempt, "reset_metrics": True})
    await db.commit()
    run = await db.get(TrainingRun, run_id, populate_existing=True)
    return run if run is not None and run.status == "running" and run.worker_token == token else None


async def renew_training_claim(db: AsyncSession, run_id: str, token: str) -> bool:
    now = int(time())
    change = await db.execute(
        update(TrainingRun).where(*_owned(run_id, token, now))
        .values(lease_expires_at=now + LEASE_SECONDS, updated_at=TrainingRun.updated_at)
    )
    await db.commit()
    return change.rowcount == 1


async def record_training_metric(db: AsyncSession, run_id: str, token: str, attempt: int, history: list) -> bool:
    change = await db.execute(
        update(TrainingRun).where(*_owned(run_id, token, int(time())))
        .values(metrics_history=history)
        .execution_options(synchronize_session=False)
    )
    if change.rowcount == 1:
        _event(db, run_id, {"type": "metric", "data": history[-1], "attempt": attempt})
    await db.commit()
    return change.rowcount == 1


async def finish_training_attempt(
    db: AsyncSession, run_id: str, token: str, attempt: int, status: str, **fields,
) -> bool:
    change = await db.execute(
        update(TrainingRun).where(*_owned(run_id, token, int(time())))
        .values(status=status, worker_token=None, lease_expires_at=None, **fields)
        .execution_options(synchronize_session=False)
    )
    if change.rowcount == 1:
        _event(db, run_id, {
            "type": "status", "status": status, "attempt": attempt,
            "error": fields.get("error_message"), "checkpoint_path": fields.get("checkpoint_path"),
        })
    await db.commit()
    return change.rowcount == 1


async def cancel_training_job(db: AsyncSession, run_id: str) -> bool:
    attempt = await db.scalar(
        update(TrainingRun)
        .where(TrainingRun.id == run_id, TrainingRun.status.in_(("queued", "running")))
        .values(status="cancelled", worker_token=None, lease_expires_at=None)
        .returning(TrainingRun.attempt)
        .execution_options(synchronize_session=False)
    )
    if attempt is not None:
        _event(db, run_id, {"type": "status", "status": "cancelled", "attempt": attempt})
    await db.commit()
    return attempt is not None


async def training_stream_snapshot(db: AsyncSession, run_id: str) -> dict | None:
    cursor = select(func.coalesce(func.max(TrainingEvent.id), 0)).where(TrainingEvent.training_run_id == run_id)
    row = (await db.execute(select(
        TrainingRun.status, TrainingRun.attempt, TrainingRun.metrics_history,
        TrainingRun.error_message, TrainingRun.checkpoint_path, cursor.scalar_subquery().label("cursor"),
    ).where(TrainingRun.id == run_id))).one_or_none()
    await db.rollback()
    if row is None:
        return None
    return {
        "type": "status", "status": row.status, "attempt": row.attempt, "cursor": row.cursor,
        "metrics_history": row.metrics_history, "error": row.error_message, "checkpoint_path": row.checkpoint_path,
    }


async def training_events_after(db: AsyncSession, run_id: str, cursor: int) -> list[dict]:
    rows = (await db.execute(
        select(TrainingEvent.id, TrainingEvent.payload)
        .where(TrainingEvent.training_run_id == run_id, TrainingEvent.id > cursor)
        .order_by(TrainingEvent.id)
        .limit(128)
    )).all()
    await db.rollback()
    return [{**row.payload, "cursor": row.id} for row in rows]
