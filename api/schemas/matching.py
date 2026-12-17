from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class MatchingRequest(BaseModel):
    suchprofil_id: UUID
    # F-05 Teil b — Schnell-Modus: False überspringt Stufe 4 (Claude-Reranking).
    # Antwort dann < 100 ms statt 24–50 s und ohne API-Kosten, dafür bis zu 50 Treffer
    # statt 20, sortiert allein nach Tag-Overlap und Vektorähnlichkeit.
    ki_reranking: bool = True


class MatchingFortschritt(BaseModel):
    phase: Literal["suche", "bewertung"]
    bewertet: int
    gesamt: int


class AuchGelistet(BaseModel):
    """D-09: dasselbe Angebot aus einer anderen Quelle, unter dem Haupttreffer zusammengefasst."""
    foerderprogramm_id: UUID
    name: str
    quellen_url: str | None


class MatchingTreffer(BaseModel):
    foerderprogramm_id: UUID
    name: str
    foerdergeber: str
    region: list[str]
    themenfelder: list[str]
    foerderarten: list[str]
    betrag_min: Decimal | None
    betrag_max: Decimal | None
    frist: date | None
    antragsstatus: str
    quellen_url: str | None
    # D-21: bei kuratierten Programmen zeigt quellen_url auf den Richtlinientext. Die Adresse,
    # unter der tatsächlich beantragt wird, steht in begleitdokumente und gehört in die Trefferliste.
    # Default None, damit gespeicherte Läufe ohne das Feld weiter gelesen werden können (B-04).
    antragsseite: str | None = None
    # D-14: Alter der Angaben. Default None wie oben — gespeicherte Läufe kennen das Feld nicht.
    zuletzt_geprueft: date | None = None
    manuell_gepflegt: bool = False
    tag_score: float
    vektor_score: float
    ki_score: float | None
    gesamt_score: float
    begruendung: str | None
    # Default [], damit gespeicherte Läufe ohne das Feld weiter gelesen werden können (B-04).
    auch_gelistet: list[AuchGelistet] = []


class MatchingResponse(BaseModel):
    suchprofil_id: UUID
    treffer: list[MatchingTreffer]
    anzahl_treffer: int
    stufe1_count: int
    stufe2_count: int
    stufe3_count: int
    laufzeit_ms: int
    ki_reranking_aktiv: bool          # war Stufe 4 angefordert?
    # C-15: ist sie auch gelaufen? Faellt Claude aus, liefert das Matching weiter
    # Ergebnisse - nur schlechter sortiert und ohne Begruendungen. Der Unterschied
    # muss im Ergebnis sichtbar sein, nicht nur im Log.
    ki_reranking_gelaufen: bool = False
    ki_hinweis: str | None = None     # Klartext fuer die Beraterin, wenn Stufe 4 fehlte
    # B-04: Persistierung + Fingerprint-Cache
    aus_cache: bool = False          # True = Fingerprint-Cache-Hit, kein API-Call
    letzter_lauf_at: datetime | None = None  # Zeitstempel des gespeicherten Laufs