from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from api.schemas.ki_herkunft import KiHerkunftFeld


class FoerderprogrammListItem(BaseModel):
    """Kompaktes Schema für die Listenansicht — ohne Beschreibungstext und seltene Felder."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    foerdergeber: str
    foerderarten: list[str]
    themenfelder: list[str]
    region: list[str]
    betrag_min: Decimal | None
    betrag_max: Decimal | None
    frist: date | None
    antragsstatus: str
    quellen_id: UUID | None
    quelle_name: str | None = None  # per JOIN befüllt, nicht aus dem ORM-Objekt
    quellen_url: str | None
    vorfilter_relevant: bool | None
    konfidenz_score: float | None
    manuell_gepflegt: bool
    # D-14: „zuletzt abgerufen" (Crawler) bzw. „zuletzt geprüft" (Fachbereich, bei manuell_gepflegt).
    zuletzt_geprueft: date | None
    updated_at: datetime


class FoerderprogrammRead(BaseModel):
    """Vollständiges Schema für die Detailansicht."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    foerdergeber: str
    beschreibung: str | None
    foerderarten: list[str]
    themenfelder: list[str]
    zielgruppen: list[str]
    region: list[str]
    betrag_min: Decimal | None
    betrag_max: Decimal | None
    eigenanteil_erforderlich: bool | None
    eigenanteil_text: str | None
    eigenanteil_quote_prozent: Decimal | None
    frist: date | None
    antragsstatus: str
    begleitdokumente: dict[str, Any] | None
    quellen_url: str | None
    url_aktiv: bool
    vorfilter_relevant: bool | None
    konfidenz_score: float | None
    manuell_gepflegt: bool
    # D-21: gesetzt heißt, ein kuratierter Datensatz vertritt diesen hier (Sensor/Dublette).
    ersetzt_durch: UUID | None
    zuletzt_geprueft: date | None
    ki_herkunft: dict[str, Any] | None
    letzter_crawl: datetime | None
    created_at: datetime
    updated_at: datetime


class FoerderprogrammListResponse(BaseModel):
    items: list[FoerderprogrammListItem]
    total: int
    skip: int
    limit: int


class QuellenZaehlung(BaseModel):
    """Anzahl Programme je Quelle — für die Übersichts-Leiste."""

    quellen_id: UUID | None
    quelle_name: str | None  # None = Programme ohne zugeordnete Quelle
    anzahl: int


class FoerderprogrammStatistik(BaseModel):
    gesamt: int
    nach_quelle: list[QuellenZaehlung]


# ── E-03/AP-27: Kuratierte Programm-Direkteingabe ────────────────────────────

class FoerderprogrammAutofillRequest(BaseModel):
    url: str


class FoerderprogrammAutofillFeld(BaseModel):
    wert: Any  # str | list[str] | float | None — je nach Feld
    konfidenz: float | None = None  # seit A-16 immer None: keine Selbsteinschätzung des Modells


class FoerderprogrammAutofillResponse(BaseModel):
    name: FoerderprogrammAutofillFeld | None = None
    foerdergeber: FoerderprogrammAutofillFeld | None = None
    beschreibung: FoerderprogrammAutofillFeld | None = None
    foerderarten: FoerderprogrammAutofillFeld | None = None
    themenfelder: FoerderprogrammAutofillFeld | None = None
    zielgruppen: FoerderprogrammAutofillFeld | None = None
    region: FoerderprogrammAutofillFeld | None = None
    betrag_max: FoerderprogrammAutofillFeld | None = None
    frist: FoerderprogrammAutofillFeld | None = None
    ki_quelle: str | None = None
    fehler: str | None = None


class FoerderprogrammManuellBase(BaseModel):
    """Gemeinsame Felder für manuelle Anlage + Bearbeitung.

    Nur name + foerdergeber + quellen_url sind Pflicht (Adoptions-Risiko: 15 Pflichtfelder
    → niemand pflegt ein). Der Rest ist optional; dünne Daten führen zu niedrigem
    konfidenz_score, das ist gewollt.
    """
    name: str
    foerdergeber: str
    quellen_url: str
    beschreibung: str | None = None
    foerderarten: list[str] = []
    themenfelder: list[str] = []
    zielgruppen: list[str] = []
    region: list[str] = []
    betrag_min: Decimal | None = None
    betrag_max: Decimal | None = None
    frist: date | None = None
    zuletzt_geprueft: date | None = None
    ki_herkunft: dict[str, KiHerkunftFeld] | None = None

    @field_validator("name", "foerdergeber", "quellen_url")
    @classmethod
    def nicht_leer(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Pflichtfeld darf nicht leer sein")
        return v.strip()


class FoerderprogrammCreate(FoerderprogrammManuellBase):
    pass


class FoerderprogrammUpdate(FoerderprogrammManuellBase):
    pass


class DublettenCheckRequest(BaseModel):
    name: str
    beschreibung: str | None = None


class DublettenKandidat(BaseModel):
    id: UUID
    name: str
    foerdergeber: str
    quellen_url: str | None
    aehnlichkeit: float  # 0.0–1.0 (1 - Cosine-Distanz)


class DublettenCheckResponse(BaseModel):
    kandidaten: list[DublettenKandidat]