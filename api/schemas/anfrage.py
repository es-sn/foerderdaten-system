from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

# B-09: fachliche Antragsteller-Achse — steuert den Matching-Hartfilter (Stufe 1).
AntragstellerTyp = Literal["organisation", "ehrenamtlich", "initiative"]


class AnfrageProjektidee(BaseModel):
    """Strukturierte, geschärfte Projektidee (F-03) — persistiert als anfragen.projektidee (JSONB).

    Spiegelt die 7 inhaltlichen Felder aus ProjektideeSchaerfenResponse (ohne hinweis_foerderarten,
    das in foerderart_wunsch der Anfrage lebt). Quelle für die Suchprofil-Ableitung.
    """
    projekttitel: str | None = None
    kurzbeschreibung: str | None = None
    zielgruppe: str | None = None
    massnahmen: list[str] = []
    wirkung: str | None = None
    laufzeit_monate: float | None = None
    budget_schaetzung: float | None = None


class AnfrageCreate(BaseModel):
    organisations_id: UUID | None = None
    antragsteller_typ: AntragstellerTyp = "organisation"
    anliegen_freitext: str
    projektidee_freitext: str | None = None
    projektidee: AnfrageProjektidee | None = None
    gewuenschter_betrag: Decimal | None = None
    foerderart_wunsch: list[str] | None = None
    notizen: str | None = None


class AnfrageUpdate(BaseModel):
    organisations_id: UUID | None = None
    antragsteller_typ: AntragstellerTyp | None = None
    anliegen_freitext: str | None = None
    projektidee_freitext: str | None = None
    projektidee: AnfrageProjektidee | None = None
    gewuenschter_betrag: Decimal | None = None
    foerderart_wunsch: list[str] | None = None
    status: str | None = None
    notizen: str | None = None
    ki_einschaetzung: dict[str, Any] | None = None


class AnfrageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisations_id: UUID | None
    antragsteller_typ: str
    beraterin_id: UUID | None
    status: str
    anliegen_freitext: str
    projektidee_freitext: str | None
    projektidee: AnfrageProjektidee | None
    gewuenschter_betrag: Decimal | None
    foerderart_wunsch: list[str] | None
    ki_einschaetzung: dict[str, Any] | None
    notizen: str | None
    created_at: datetime
    updated_at: datetime


class AnfrageListResponse(BaseModel):
    items: list[AnfrageRead]
    total: int
    skip: int
    limit: int
