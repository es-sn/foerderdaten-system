from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from api.schemas.anfrage import AntragstellerTyp
from api.schemas.ki_herkunft import KiHerkunftFeld


class SuchprofilUpdate(BaseModel):
    antragsteller_typ: AntragstellerTyp | None = None
    titel: str | None = None
    themenfelder: list[str] | None = None
    foerderarten: list[str] | None = None
    region: str | None = None
    betrag_min: Decimal | None = None
    betrag_max: Decimal | None = None
    projektphase: str | None = None
    freitext_beschreibung: str | None = None
    alert_aktiv: bool | None = None
    ki_herkunft: dict[str, KiHerkunftFeld] | None = None


class SuchprofilCreate(BaseModel):
    anfrage_id: UUID | None = None
    organisations_id: UUID | None = None
    antragsteller_typ: AntragstellerTyp = "organisation"
    titel: str | None = None
    themenfelder: list[str]
    foerderarten: list[str] | None = None
    region: str | None = None
    betrag_min: Decimal | None = None
    betrag_max: Decimal | None = None
    projektphase: str | None = None
    freitext_beschreibung: str | None = None
    alert_aktiv: bool = True
    ki_herkunft: dict[str, KiHerkunftFeld] | None = None


class SuchprofilRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    anfrage_id: UUID | None
    organisations_id: UUID | None
    antragsteller_typ: str
    titel: str | None
    themenfelder: list[str]
    foerderarten: list[str] | None
    region: str | None
    betrag_min: Decimal | None
    betrag_max: Decimal | None
    projektphase: str | None
    freitext_beschreibung: str | None
    alert_aktiv: bool
    ki_konfidenz: dict[str, Any] | None
    ki_herkunft: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class SuchprofilListResponse(BaseModel):
    items: list[SuchprofilRead]
