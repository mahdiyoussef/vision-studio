import asyncio
import pytest
from typing import AsyncGenerator
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from apps.backend.src.main import app
from apps.backend.src.database.session import Base, get_db

@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="function")
async def db_engine(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'catalog.db'}", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture(scope="function")
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session


@pytest.fixture(scope="function")
async def client(db_session) -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
async def isolate_training_jobs(db_engine, monkeypatch):
    """Background jobs share test fixtures' database isolation."""
    from apps.backend.src.modules.training.application import training_jobs
    from apps.backend.src.modules.training.application import training_service
    from apps.backend.src.modules.training.interface import training_router as training

    factory = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    monkeypatch.setattr(training_service, "async_session_maker", factory)
    tasks = set()

    async def track(run_id):
        task = asyncio.current_task()
        tasks.add(task)
        try:
            await training_service.run_training_job_background(run_id)
        finally:
            tasks.discard(task)

    async def enqueue_and_launch(db, run, recipe):
        await training_jobs.enqueue_training_run(db, run, recipe)
        task = asyncio.create_task(track(run.id))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    monkeypatch.setattr(training, "enqueue_training_run", enqueue_and_launch)
    yield
    if tasks:
        await asyncio.wait_for(asyncio.gather(*tasks), timeout=5)
