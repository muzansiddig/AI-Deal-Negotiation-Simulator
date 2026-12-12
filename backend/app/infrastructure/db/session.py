from collections.abc import Generator
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_settings = get_settings()
engine = create_engine(_settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def set_db_tenant_context(
    db: Session,
    *,
    organization_id: UUID | None = None,
    user_id: UUID | None = None,
) -> None:
    """Bind PostgreSQL Row-Level Security variables strictly to the active transaction."""
    if organization_id is not None:
        db.execute(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            {"org_id": str(organization_id)},
        )
    if user_id is not None:
        db.execute(
            text("SELECT set_config('app.current_user_id', :user_id, true)"),
            {"user_id": str(user_id)},
        )


def clear_db_tenant_context(db: Session) -> None:
    db.execute(text("SELECT set_config('app.current_org_id', '', true)"))
    db.execute(text("SELECT set_config('app.current_user_id', '', true)"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
