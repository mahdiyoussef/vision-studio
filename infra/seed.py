import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy.future import select
from apps.backend.src.database.session import Base, async_session_maker, engine
from apps.backend.src.shared.models import Project, ProjectClass, User


async def seed_data():
    # Create tables if not existing
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session_maker() as session:
        # Check if default user exists
        stmt = select(User).where(User.username == "default_user")
        result = await session.execute(stmt)
        user = result.scalars().first()

        if not user:
            user = User(
                email="dev@visionstudio.ai",
                username="default_user"
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            print(f"Created default user: {user.username} ({user.id})")

        # Check if demo project exists
        stmt = select(Project).where(Project.user_id == user.id, Project.name == "Demo Object Detection")
        result = await session.execute(stmt)
        project = result.scalars().first()

        if not project:
            project = Project(
                user_id=user.id,
                name="Demo Object Detection",
                task_type="detection",
                description="Demo computer vision dataset for autonomous driving detection"
            )
            session.add(project)
            await session.commit()
            await session.refresh(project)

            # Add demo classes
            classes = [
                ProjectClass(project_id=project.id, name="car", color="#EF4444"),
                ProjectClass(project_id=project.id, name="pedestrian", color="#10B981"),
                ProjectClass(project_id=project.id, name="cyclist", color="#3B82F6"),
            ]
            session.add_all(classes)
            await session.commit()
            print(f"Created demo project '{project.name}' with 3 classes.")
        else:
            print(f"Demo project '{project.name}' already exists.")


if __name__ == "__main__":
    asyncio.run(seed_data())
