from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class EignungspruefungRequest(BaseModel):
    anfrage_id: UUID
    programm_ids: list[UUID] = Field(..., min_length=1, max_length=20)


class ProgrammEignung(BaseModel):
    """Zwei getrennte Achsen (A-08).

    `ampel` beantwortet „Darf diese Organisation hier überhaupt beantragen?", `passung`
    „Taugt dieses Programm für dieses Vorhaben?". Bewusst **nicht** zu einem Wert verrechnet:
    „darf nicht" und „darf, passt aber nicht" führen zu völlig verschiedenen Beratungsgesprächen.

    Die Passungsfelder sind optional, damit ein Bericht aus einer älteren Prüfung weiterhin als
    PDF exportierbar bleibt.
    """

    programm_id: UUID
    programm_name: str
    # "berechtigt" | "wahrscheinlich_berechtigt" | "nicht_berechtigt" | "nicht_geprueft"
    # (letzteres: Claude hat das Programm ausgelassen, E-14 Schritt 2)
    ampel: str
    begruendung: str
    ausschluss_kriterien: list[str]
    passung: str | None = None  # "passt" | "teilweise" | "passt_nicht"
    passung_begruendung: str | None = None
    # A-13: Die Programmangaben reichen für kein belastbares Urteil — die Beraterin muss an der
    # Quelle nachprüfen. Getrennt von der Ampel, weil „die Quelle sagt zu wenig" etwas anderes
    # ist als „die Quelle sagt, es passt nur halb".
    datenluecke: bool = False
    datenluecke_hinweis: str | None = None


class EignungspruefungResponse(BaseModel):
    anfrage_id: UUID
    organisations_name: str | None
    ergebnisse: list[ProgrammEignung]


class EignungspruefungPdfRequest(BaseModel):
    organisations_name: str
    # A-12 Teil 2: Wer den Bericht liest, entscheidet über Anrede, Hinweise und Fußzeile.
    # "intern" bleibt der Standard — ein Dokument geht nur auf ausdrückliche Wahl nach außen.
    adressat: Literal["intern", "organisation"] = "intern"
    # Nur für die Ansprechpartnerin im externen Bericht (anfragen.beraterin_id).
    anfrage_id: UUID | None = None
    anfrage_anliegen: str | None = None
    anfrage_projektidee: str | None = None
    anfrage_betrag: float | None = None
    anfrage_foerderarten: list[str] | None = None
    anfrage_datum: str | None = None  # ISO-Datum aus created_at
    ergebnisse: list[ProgrammEignung]