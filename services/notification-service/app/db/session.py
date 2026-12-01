from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# Conexión a notification_db con el usuario notification_svc (solo tiene permisos en SU base).
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,   # revisa que la conexión siga viva antes de usarla
    pool_size=5,
    max_overflow=10,
    echo=False,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)
