from sqlalchemy import create_engine, Column, Integer, String
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from config import settings
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError


SQLALCHEMY_DATABASE_URL = settings.database_url
database_url = make_url(SQLALCHEMY_DATABASE_URL)

if database_url.get_backend_name() == "sqlite":
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False},
    )
else:
    engine = create_engine(database_url)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


Base = declarative_base()

def get_db():
    db=SessionLocal()

    try:
        yield db

    finally:
        db.close()

def unique_constraint_name(error: IntegrityError) -> str | None:
    if getattr(error.orig, "sqlstate", None) != "23505":
        return None

    diagnostics = getattr(error.orig, "diag", None)
    return getattr(diagnostics, "constraint_name", None)
