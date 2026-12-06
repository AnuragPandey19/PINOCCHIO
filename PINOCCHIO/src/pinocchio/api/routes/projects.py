"""Project Management Routes."""

from __future__ import annotations

import uuid
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status

from pinocchio.api.models import ProjectCreateRequest, ProjectResponse
from pinocchio.storage.database import StorageEngine

router = APIRouter(prefix="/projects", tags=["Projects"])


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(req: ProjectCreateRequest, storage: StorageEngine = Depends(get_storage)):
    project_id = f"proj_{uuid.uuid4().hex[:12]}"
    created = storage.create_project(
        project_id=project_id,
        name=req.name,
        description=req.description,
        repo_id=req.repository_id,
    )
    if created:
        created["tags"] = req.tags
    return created


@router.get("", response_model=List[ProjectResponse])
def list_projects(storage: StorageEngine = Depends(get_storage)):
    return storage.list_projects()


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, storage: StorageEngine = Depends(get_storage)):
    proj = storage.get_project(project_id)
    if not proj:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return proj


class ProjectUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    repository_id: Optional[str] = None
    tags: Optional[List[str]] = None


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    req: ProjectUpdateRequest,
    storage: StorageEngine = Depends(get_storage),
):
    updated = storage.update_project(
        project_id=project_id,
        name=req.name,
        description=req.description,
        repo_id=req.repository_id,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    updated["tags"] = req.tags or []
    return updated


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, storage: StorageEngine = Depends(get_storage)):
    deleted = storage.delete_project(project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found")
    return None
