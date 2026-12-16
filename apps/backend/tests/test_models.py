import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from apps.backend.src.shared.models import User, Project, ProjectClass


@pytest.mark.asyncio
async def test_project_model_field_constraints(db_session: AsyncSession):
    # Create user
    user = User(email="test@example.com", username="testuser")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    # Create first project
    proj1 = Project(user_id=user.id, name="Unique Project Name", task_type="detection")
    db_session.add(proj1)
    await db_session.commit()

    # Attempt to create duplicate project name for same user
    proj2 = Project(user_id=user.id, name="Unique Project Name", task_type="segmentation")
    db_session.add(proj2)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    
    await db_session.rollback()


@pytest.mark.asyncio
async def test_project_class_relationship(db_session: AsyncSession):
    user = User(email="cls@example.com", username="clsuser")
    db_session.add(user)
    await db_session.commit()

    proj = Project(user_id=user.id, name="Class Test Project", task_type="detection")
    db_session.add(proj)
    await db_session.commit()

    cls1 = ProjectClass(project_id=proj.id, name="car", color="#FF0000")
    cls2 = ProjectClass(project_id=proj.id, name="person", color="#00FF00")
    db_session.add_all([cls1, cls2])
    await db_session.commit()

    await db_session.refresh(proj)
    assert len(proj.classes) == 2
    assert {c.name for c in proj.classes} == {"car", "person"}
