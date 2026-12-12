from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.application import knowledge_service
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class DocumentCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=250)
    source_type: str = Field(default="MANUAL", pattern="^(MANUAL|TXT|CSV|PDF|DOCX|STRUCTURED_RECORD)$")
    content: str = Field(min_length=5, max_length=100_000)


class DocumentVersionRequest(BaseModel):
    content: str = Field(min_length=5, max_length=100_000)


class DocumentResponse(BaseModel):
    id: UUID
    organization_id: UUID
    title: str
    source_type: str
    current_version: int
    chunk_count: int
    created_at: datetime
    updated_at: datetime


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    items = knowledge_service.list_documents(db, organization_id=ctx.organization_id)
    return [
        DocumentResponse(
            id=x["document"].id,
            organization_id=x["document"].organization_id,
            title=x["document"].title,
            source_type=x["document"].source_type,
            current_version=x["document"].current_version,
            chunk_count=x["chunk_count"],
            created_at=x["document"].created_at,
            updated_at=x["document"].updated_at,
        )
        for x in items
    ]


@router.post("/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
def create_document(
    payload: DocumentCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.KB_MANAGE)),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    doc, count = knowledge_service.create_document(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        title=payload.title,
        source_type=payload.source_type,
        content=payload.content,
        ip_address=ctx.ip_address,
    )
    return DocumentResponse(
        id=doc.id,
        organization_id=doc.organization_id,
        title=doc.title,
        source_type=doc.source_type,
        current_version=doc.current_version,
        chunk_count=count,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.post("/documents/{document_id}/versions", response_model=DocumentResponse)
def add_version(
    document_id: UUID,
    payload: DocumentVersionRequest,
    ctx: TenantContext = Depends(require_permission(Permission.KB_MANAGE)),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    doc, count = knowledge_service.add_document_version(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        document_id=document_id,
        content=payload.content,
        ip_address=ctx.ip_address,
    )
    return DocumentResponse(
        id=doc.id,
        organization_id=doc.organization_id,
        title=doc.title,
        source_type=doc.source_type,
        current_version=doc.current_version,
        chunk_count=count,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.delete("/documents/{document_id}", response_model=dict)
def delete_document(
    document_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.KB_MANAGE)),
    db: Session = Depends(get_db),
) -> dict:
    knowledge_service.soft_delete_document(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        document_id=document_id,
        ip_address=ctx.ip_address,
    )
    return {"deleted": True}


@router.get("/search", response_model=list[dict[str, Any]])
def search_kb(
    q: str = Query(min_length=1, max_length=300),
    limit: int = Query(default=4, ge=1, le=20),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return knowledge_service.search_knowledge_chunks(
        db, organization_id=ctx.organization_id, query_text=q, limit=limit
    )
