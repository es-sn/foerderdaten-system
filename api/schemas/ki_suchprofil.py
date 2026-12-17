from uuid import UUID

from pydantic import BaseModel


class SuchprofilAbleitenRequest(BaseModel):
    anfrage_id: UUID


# konfidenz ist seit B-28 immer None: die Selbsteinschätzung des Modells war binär (1.0/0.0)
# und damit ohne Aussage. Die regelbasierte Gesamt-Konfidenz steht in `gesamt_konfidenz`.
class KonfidenzFeldStr(BaseModel):
    wert: str | None
    konfidenz: float | None = None


class KonfidenzFeldListe(BaseModel):
    wert: list[str]
    konfidenz: float | None = None


class KonfidenzFeldFloat(BaseModel):
    wert: float | None
    konfidenz: float | None = None


class SuchprofilAbleitenResponse(BaseModel):
    # B-09: nicht KI-abgeleitet — aus der Anfrage durchgereicht, damit das Frontend
    # das SuchprofilForm konsistent vorbelegt.
    antragsteller_typ: str = "organisation"
    themenfelder: KonfidenzFeldListe
    foerderarten: KonfidenzFeldListe
    region: KonfidenzFeldStr
    betrag_min: KonfidenzFeldFloat
    betrag_max: KonfidenzFeldFloat
    projektphase: KonfidenzFeldStr
    freitext_beschreibung: KonfidenzFeldStr
    gesamt_konfidenz: float
    ki_quelle: str | None = None
    fehler: str | None = None