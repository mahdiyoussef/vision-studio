from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from services.api.database import get_db
from services.api.models import User, Project, ProjectClass, MediaAsset
from services.api.schemas import ProjectCreate, ProjectUpdate, ProjectResponse

router = APIRouter(prefix="/projects", tags=["Projects"])


async def get_default_user(session: AsyncSession) -> User:
    stmt = select(User).where(User.username == "default_user")
    result = await session.execute(stmt)
    user = result.scalars().first()
    if not user:
        user = User(email="dev@visionstudio.ai", username="default_user")
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return user


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    project_in: ProjectCreate,
    db: AsyncSession = Depends(get_db)
):
    if not project_in.classes or len(project_in.classes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A project must have at least one class defined."
        )

    user = await get_default_user(db)

    # Check for duplicate project name for this user
    stmt = select(Project).where(Project.user_id == user.id, Project.name == project_in.name)
    existing = await db.execute(stmt)
    if existing.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project with name '{project_in.name}' already exists."
        )

    # Create Project
    project = Project(
        user_id=user.id,
        name=project_in.name,
        task_type=project_in.task_type,
        description=project_in.description
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    # Add Classes
    classes = [
        ProjectClass(project_id=project.id, name=c.name, color=c.color)
        for c in project_in.classes
    ]
    db.add_all(classes)
    await db.commit()
    await db.refresh(project)

    return ProjectResponse(
        id=project.id,
        user_id=project.user_id,
        name=project.name,
        task_type=project.task_type,
        description=project.description,
        classes=project.classes,
        media_count=0,
        created_at=project.created_at,
        updated_at=project.updated_at
    )


@router.get("", response_model=List[ProjectResponse])
async def list_projects(db: AsyncSession = Depends(get_db)):
    user = await get_default_user(db)
    stmt = (
        select(Project)
        .where(Project.user_id == user.id)
        .options(selectinload(Project.classes), selectinload(Project.media_assets))
        .order_by(Project.created_at.desc())
    )
    result = await db.execute(stmt)
    projects = result.scalars().all()

    return [
        ProjectResponse(
            id=p.id,
            user_id=p.user_id,
            name=p.name,
            task_type=p.task_type,
            description=p.description,
            classes=p.classes,
            media_count=len(p.media_assets),
            created_at=p.created_at,
            updated_at=p.updated_at
        )
        for p in projects
    ]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.classes), selectinload(Project.media_assets))
    )
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    return ProjectResponse(
        id=project.id,
        user_id=project.user_id,
        name=project.name,
        task_type=project.task_type,
        description=project.description,
        classes=project.classes,
        media_count=len(project.media_assets),
        created_at=project.created_at,
        updated_at=project.updated_at
    )


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: str,
    project_in: ProjectUpdate,
    db: AsyncSession = Depends(get_db)
):
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.classes), selectinload(Project.media_assets))
    )
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if project_in.name is not None:
        project.name = project_in.name
    if project_in.description is not None:
        project.description = project_in.description

    if project_in.classes is not None:
        if len(project_in.classes) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A project must have at least one class."
            )

        existing_class_names = {c.name for c in project.classes}
        new_class_names = {c.name for c in project_in.classes}
        removed_class_names = existing_class_names - new_class_names

        # Check if project has media assets and class removal requires force flag
        if removed_class_names and len(project.media_assets) > 0 and not project_in.force:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Removing classes {list(removed_class_names)} from a project with existing media assets requires force=true flag."
            )

        # Update classes: clear old and add new
        for old_cls in project.classes:
            await db.delete(old_cls)

        new_classes = [
            ProjectClass(project_id=project.id, name=c.name, color=c.color)
            for c in project_in.classes
        ]
        db.add_all(new_classes)

    await db.commit()
    await db.refresh(project)

    return ProjectResponse(
        id=project.id,
        user_id=project.user_id,
        name=project.name,
        task_type=project.task_type,
        description=project.description,
        classes=project.classes,
        media_count=len(project.media_assets),
        created_at=project.created_at,
        updated_at=project.updated_at
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(Project).where(Project.id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    await db.delete(project)
    await db.commit()
    return None
