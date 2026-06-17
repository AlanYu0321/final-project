from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings


engine = create_engine(settings.database_url, future=True, pool_pre_ping=True,     connect_args={
        "options": f"-csearch_path={settings.db_schema}"
    })
sessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db():
    """Yield a database session and close it after the request finishes."""
    db = sessionLocal()
    try:
        yield db
    finally:
        db.close()
    