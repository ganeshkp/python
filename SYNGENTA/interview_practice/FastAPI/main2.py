import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import FastAPI, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, Integer, String, Text, select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 1. Database configuration

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./documents.db")

engine = create_async_engine(DATABASE_URL)

SessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


# 2. SQLAlchemy database model


class DocumentDB(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


# 3. Pydantic request/response models


class DocumentCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=1)


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    created_at: datetime


class DocumentList(BaseModel):
    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int


# 4. Application lifecycle


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Demo only; use Alembic migrations in production
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield

    await engine.dispose()


app = FastAPI(
    title="Enterprise Document API",
    version="1.0.0",
    lifespan=lifespan,
)


# 5. Database dependency


async def get_db():
    async with SessionLocal() as session:
        yield session


DBSession = Annotated[AsyncSession, Depends(get_db)]


# 6. Authentication dependency


def verify_token(x_api_key: Annotated[str | None, Header()] = None):
    expected = os.getenv("API_KEY")

    if not expected:
        raise HTTPException(status_code=503, detail="Authentication is not configured")

    if x_api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid API key")

    return x_api_key


Authenticated = Annotated[str, Depends(verify_token)]


# 7. Create document


@app.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_document(
    document: DocumentCreate,
    db: DBSession,
    _: Authenticated,
):
    new_document = DocumentDB(
        title=document.title,
        content=document.content,
    )

    db.add(new_document)

    await db.commit()
    await db.refresh(new_document)

    return new_document


# 8. Retrieve document


@app.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
)
async def get_document(
    document_id: int,
    db: DBSession,
    _: Authenticated,
):
    document = await db.get(DocumentDB, document_id)

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found",
        )

    return document


# 9. List documents with pagination


@app.get(
    "/documents",
    response_model=DocumentList,
)
async def list_documents(
    db: DBSession,
    _: Authenticated,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    offset = (page - 1) * page_size

    query = select(DocumentDB).order_by(DocumentDB.id).offset(offset).limit(page_size)

    result = await db.execute(query)
    documents = result.scalars().all()

    count_result = await db.execute(select(func.count()).select_from(DocumentDB))

    return DocumentList(
        items=[DocumentResponse.model_validate(doc) for doc in documents],
        total=count_result.scalar_one(),
        page=page,
        page_size=page_size,
    )


# 10. Health endpoint


@app.get("/health")
async def health():
    return {"status": "ok"}
