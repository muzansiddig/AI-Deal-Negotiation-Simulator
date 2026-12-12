from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.core.errors import NotFoundError, ValidationDomainError
from app.infrastructure.ai.sanitizer import chunk_document_text
from app.infrastructure.db.models import DocumentChunk, KnowledgeDocument, Organization


def list_documents(db: Session, *, organization_id: UUID) -> list[dict]:
    docs = list(
        db.scalars(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.organization_id == organization_id,
                KnowledgeDocument.is_deleted.is_(False),
            )
            .order_by(KnowledgeDocument.updated_at.desc())
        ).all()
    )
    results: list[dict] = []
    for doc in docs:
        chunk_count = db.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.document_id == doc.id,
                DocumentChunk.version == doc.current_version,
            )
        )
        results.append({"document": doc, "chunk_count": int(chunk_count or 0)})
    return results


def create_document(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    title: str,
    source_type: str,
    content: str,
    ip_address: str | None = None,
) -> tuple[KnowledgeDocument, int]:
    chunks = chunk_document_text(content)
    if not chunks:
        raise ValidationDomainError("Document content cannot be empty.")

    org = db.scalar(select(Organization).where(Organization.id == organization_id))
    max_docs = int((org.usage_limits_json or {}).get("max_kb_documents", 50)) if org else 50
    current_docs = db.scalar(
        select(func.count(KnowledgeDocument.id)).where(
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.is_deleted.is_(False),
        )
    )
    if (current_docs or 0) >= max_docs:
        raise ValidationDomainError(f"Knowledge base document limit ({max_docs}) reached for current plan.")

    doc = KnowledgeDocument(
        organization_id=organization_id,
        title=title.strip(),
        source_type=source_type,
        current_version=1,
        is_deleted=False,
        created_by_user_id=actor_user_id,
    )
    db.add(doc)
    db.flush()

    for idx, chunk_text in enumerate(chunks):
        db.add(
            DocumentChunk(
                organization_id=organization_id,
                document_id=doc.id,
                version=1,
                chunk_index=idx,
                content=chunk_text,
            )
        )

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="knowledge.document_created",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        ip_address=ip_address,
        metadata={"title": doc.title, "chunks": len(chunks), "source_type": source_type},
    )
    db.flush()
    db.refresh(doc)
    db.commit()
    return doc, len(chunks)


def add_document_version(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    document_id: UUID,
    content: str,
    ip_address: str | None = None,
) -> tuple[KnowledgeDocument, int]:
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.is_deleted.is_(False),
        )
    )
    if doc is None:
        raise NotFoundError("Knowledge document not found.")

    chunks = chunk_document_text(content)
    if not chunks:
        raise ValidationDomainError("New version content cannot be empty.")

    next_ver = doc.current_version + 1
    doc.current_version = next_ver
    for idx, chunk_text in enumerate(chunks):
        db.add(
            DocumentChunk(
                organization_id=organization_id,
                document_id=doc.id,
                version=next_ver,
                chunk_index=idx,
                content=chunk_text,
            )
        )

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="knowledge.version_added",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        ip_address=ip_address,
        metadata={"version": next_ver, "chunks": len(chunks)},
    )
    db.flush()
    db.refresh(doc)
    db.commit()
    return doc, len(chunks)


def soft_delete_document(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    document_id: UUID,
    ip_address: str | None = None,
) -> None:
    doc = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.is_deleted.is_(False),
        )
    )
    if doc is None:
        raise NotFoundError("Knowledge document not found.")

    doc.is_deleted = True
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="knowledge.document_deleted",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        ip_address=ip_address,
        metadata={"title": doc.title},
    )
    db.flush()
    db.commit()


def search_knowledge_chunks(
    db: Session,
    *,
    organization_id: UUID,
    query_text: str,
    limit: int = 4,
) -> list[dict]:
    """
    Strictly tenant-scoped retrieval over active, latest-version chunks.
    Uses PostgreSQL Full-Text Search (tsvector) with token ILIKE fallback for multilingual/Arabic text.
    """
    q = (query_text or "").strip()
    if not q:
        return []

    fts_sql = text(
        """
        SELECT c.id, c.document_id, d.title, c.version, c.chunk_index, c.content,
               ts_rank(to_tsvector('english', c.content), plainto_tsquery('english', :q)) AS rank
        FROM document_chunks c
        JOIN knowledge_documents d ON d.id = c.document_id
        WHERE c.organization_id = :org_id
          AND d.organization_id = :org_id
          AND d.is_deleted = false
          AND c.version = d.current_version
          AND to_tsvector('english', c.content) @@ plainto_tsquery('english', :q)
        ORDER BY rank DESC, c.chunk_index ASC
        LIMIT :lim
        """
    )
    rows = db.execute(fts_sql, {"q": q, "org_id": str(organization_id), "lim": limit}).all()
    if rows:
        return [
            {
                "id": str(r[0]),
                "document_id": str(r[1]),
                "title": r[2],
                "version": r[3],
                "chunk_index": r[4],
                "content": r[5],
                "score": round(float(r[6]), 4),
            }
            for r in rows
        ]

    # Multilingual / keyword fallback (e.g., Arabic queries where English stemmer returns 0)
    tokens = [t for t in q.split() if len(t) >= 3][:5]
    if not tokens:
        return []
    conds = [DocumentChunk.content.ilike(f"%{tok}%") for tok in tokens]
    fallback_rows = db.execute(
        select(DocumentChunk, KnowledgeDocument.title)
        .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
        .where(
            DocumentChunk.organization_id == organization_id,
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.is_deleted.is_(False),
            DocumentChunk.version == KnowledgeDocument.current_version,
            or_(*conds),
        )
        .limit(limit)
    ).all()
    return [
        {
            "id": str(row[0].id),
            "document_id": str(row[0].document_id),
            "title": row[1],
            "version": row[0].version,
            "chunk_index": row[0].chunk_index,
            "content": row[0].content,
            "score": 0.5,
        }
        for row in fallback_rows
    ]
