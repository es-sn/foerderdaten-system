from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MerklisteCreate(BaseModel):
    anfrage_id: UUID
    foerderprogramm_id: UUID
    notiz: str | None = None


class MerklisteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    anfrage_id: UUID
    foerderprogramm_id: UUID
    foerderprogramm_name: str | None = None
    # B-14: Ein gemerktes Programm kann ablaufen, ohne dass es jemandem auffällt — die Merkliste
    # ist genau die Stelle, an der die Beraterin es wiedersieht. Beide per JOIN, nicht aus dem ORM.
    frist: date | None = None
    antragsstatus: str | None = None
    notiz: str | None
    created_at: datetime
