from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from api.schemas.ki_herkunft import KiHerkunftFeld


class OrganisationCreate(BaseModel):
    name: str
    rechtsform: str
    region: str
    themenfelder: list[str] = []
    zielgruppen: list[str] | None = None
    kurzbeschreibung: str | None = None
    website: str | None = None
    gruendungsjahr: int | None = None
    vereinsregister_nr: str | None = None
    ki_herkunft: dict[str, KiHerkunftFeld] | None = None


class OrganisationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    rechtsform: str
    region: str
    themenfelder: list[str]
    zielgruppen: list[str] | None
    kurzbeschreibung: str | None
    website: str | None
    gruendungsjahr: int | None
    vereinsregister_nr: str | None
    ki_herkunft: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class OrganisationUpdate(BaseModel):
    name: str
    rechtsform: str
    region: str
    themenfelder: list[str] = []
    zielgruppen: list[str] | None = None
    kurzbeschreibung: str | None = None
    website: str | None = None
    gruendungsjahr: int | None = None
    vereinsregister_nr: str | None = None
    ki_herkunft: dict[str, KiHerkunftFeld] | None = None


class OrganisationListResponse(BaseModel):
    items: list[OrganisationRead]


class AutofillRequest(BaseModel):
    url: str
    organisations_id: UUID | None = None


class AutofillFeld(BaseModel):
    wert: Any  # str | list[str] | int | None — je nach Feld
    konfidenz: float | None = None  # seit A-16 immer None: keine Selbsteinschätzung des Modells


class AutofillResponse(BaseModel):
    name: AutofillFeld | None = None
    rechtsform: AutofillFeld | None = None
    region: AutofillFeld | None = None
    themenfelder: AutofillFeld | None = None
    zielgruppen: AutofillFeld | None = None
    kurzbeschreibung: AutofillFeld | None = None
    website: AutofillFeld | None = None
    gruendungsjahr: AutofillFeld | None = None
    ki_quelle: str | None = None
    fehler: str | None = None