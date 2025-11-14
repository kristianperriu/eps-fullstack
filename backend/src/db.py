from collections.abc import AsyncGenerator
from fastapi.params import Depends
from sqlalchemy import Column, Text, DateTime, ForeignKey, String, Date
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, relationship
import uuid
from datetime import datetime
from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyUserDatabase
from pathlib import Path


# Use an absolute path for SQLite DB to avoid differences based on working directory
DB_PATH = Path(__file__).resolve().parents[1] / "test.db"  # backend/test.db
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH.as_posix()}"


class Base(DeclarativeBase):
    pass



class User(SQLAlchemyBaseUserTableUUID, Base):
    __tablename__ = "user" 
    # additional profile fields
    name = Column(String(length=255), nullable=False)
    surname = Column(String(length=255), nullable=False)
    birthday = Column(Date, nullable=True)
    hashed_password = Column(String, nullable=False)




engine = create_async_engine(DATABASE_URL)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def create_db_and_tables():
    async with engine.begin() as conn:
        # Only create tables if they don't exist (avoid dropping data on reload)
        await conn.run_sync(Base.metadata.create_all)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session


async def get_user_db(session: AsyncSession = Depends(get_async_session)):
    yield SQLAlchemyUserDatabase(session, User)
