from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import Annotation, User, Project, ProjectClass
from apps.backend.src.shared.schemas import (
    ClassRetirementApply, ClassRetirementPlan, ClassRetirementRequest,
    ProjectClassRename, ProjectClassResponse, ProjectCreate, ProjectUpdate, ProjectResponse, RECIPE_TASKS,
)
from apps.backend.src.modules.projects.application.project_classes import apply_retirement, lock_project, plan_retirement, rename_class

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
    if project_in.recipe_id and RECIPE_TASKS[project_in.recipe_id] != project_in.task_type:
        raise HTTPException(422, "Choose the task type supported by this project recipe.")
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
        recipe_id=project_in.recipe_id,
        description=project_in.description
    )
    db.add(project)
    try:
        await db.flush()
        db.add_all([
            ProjectClass(project_id=project.id, name=label.name, color=label.color)
            for label in project_in.classes
        ])
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(409, "The project changed while it was being created. Refresh and try again.") from error
    await db.refresh(project)

    return ProjectResponse(
        id=project.id,
        user_id=project.user_id,
        name=project.name,
        task_type=project.task_type,
        recipe_id=project.recipe_id,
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
            recipe_id=p.recipe_id,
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
        recipe_id=project.recipe_id,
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
    try:
        await lock_project(db, project_id)
        stmt = (
            select(Project)
            .where(Project.id == project_id)
            .options(selectinload(Project.classes), selectinload(Project.media_assets))
            .execution_options(populate_existing=True)
        )
        project = (await db.execute(stmt)).scalar_one()

        if project_in.classes is not None:
            incoming = {item.name.strip().casefold(): item for item in project_in.classes}
            if not incoming or "" in incoming or len(incoming) != len(project_in.classes):
                raise HTTPException(400, "Provide at least one label with a unique, non-empty name.")
            previous = {row.name.casefold(): row for row in project.classes}
            removed = [row for row in project.classes if row.name.casefold() not in incoming]
            if removed and project.media_assets and not project_in.force:
                raise HTTPException(400, "Removing labels from a project with media requires force=true.")
            if removed and await db.scalar(
                select(func.count(Annotation.id)).where(Annotation.project_class_id.in_([row.id for row in removed]))
            ):
                raise HTTPException(409, "Preview a merge to move annotations before retiring an in-use label.")
            for row in removed:
                await db.delete(row)
            for name, item in incoming.items():
                if name in previous:
                    previous[name].name = item.name.strip()
                    previous[name].color = item.color
                else:
                    db.add(ProjectClass(project_id=project.id, name=item.name.strip(), color=item.color))

        if project_in.name is not None:
            if not project_in.name.strip():
                raise HTTPException(422, "Enter a project name.")
            project.name = project_in.name.strip()
        if project_in.description is not None:
            project.description = project_in.description
        await db.commit()
        await db.refresh(project)
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(409, "This project name is already in use.") from error
    except HTTPException:
        await db.rollback()
        raise

    return ProjectResponse(
        id=project.id,
        user_id=project.user_id,
        name=project.name,
        task_type=project.task_type,
        recipe_id=project.recipe_id,
        description=project.description,
        classes=project.classes,
        media_count=len(project.media_assets),
        created_at=project.created_at,
        updated_at=project.updated_at
    )


@router.patch("/{project_id}/classes/{class_id}", response_model=ProjectClassResponse)
async def rename_project_class(project_id: str, class_id: str, body: ProjectClassRename, db: AsyncSession = Depends(get_db)):
    try:
        return await rename_class(db, project_id, class_id, body.name)
    except HTTPException:
        await db.rollback()
        raise


@router.post("/{project_id}/classes/{class_id}/retirement-preview", response_model=ClassRetirementPlan)
async def preview_project_class_retirement(
    project_id: str, class_id: str, body: ClassRetirementRequest, db: AsyncSession = Depends(get_db),
):
    return await plan_retirement(db, project_id, class_id, body.destination_id)


@router.post("/{project_id}/classes/{class_id}/retire", response_model=ClassRetirementPlan)
async def retire_project_class(project_id: str, class_id: str, body: ClassRetirementApply, db: AsyncSession = Depends(get_db)):
    try:
        return await apply_retirement(db, project_id, class_id, body.destination_id, body.revision)
    except HTTPException:
        await db.rollback()
        raise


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
