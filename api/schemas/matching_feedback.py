from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FeedbackCreate(BaseModel):
    """Upsert-Eingabe vom Frontend. Score-Felder sind der Snapshot des bewerteten Treffers."""
    suchprofil_id: UUID
    foerderprogramm_id: UUID
    bewertung: Literal["relevant", "nicht_relevant"]
    kommentar: str | None = None
    tag_score: float | None = None
    vektor_score: float | None = None
    ki_score: float | None = None
    gesamt_score: float | None = None


class FeedbackRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    suchprofil_id: UUID
    foerderprogramm_id: UUID
    bewertung: str
    kommentar: str | None
    created_at: datetime