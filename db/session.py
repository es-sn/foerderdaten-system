"""Datenbankverbindung und Session-Management"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


class DbSettings(BaseSettings):
    # Absoluter Pfad statt ".env": Crawler, Pipeline und Skripte starten aus verschiedenen
    # Verzeichnissen. Im Container gewinnt die Umgebungsvariable aus docker-compose.yml.
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parent.parent / ".env", extra="ignore")

    postgres_url: str = "postgresql://foerder:@localhost:5432/foerderdb"


POSTGRES_URL = DbSettings().postgres_url
# asyncpg braucht postgresql+asyncpg://, sync braucht postgresql://
SYNC_URL = POSTGRES_URL.replace("postgresql+asyncpg://", "postgresql://")

engine = create_engine(SYNC_URL, echo=False)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
