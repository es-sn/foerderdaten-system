"""Fortschritt laufender Matchings für die Anzeige im Frontend (E-14 Maßnahme 9).

Im Speicher des API-Prozesses, nicht in der DB: Der Stand lebt nur so lange wie die Anfrage, und
die API läuft mit einem uvicorn-Worker. Mit mehreren Workern sähe die Abfrage oft einen anderen
Prozess als den rechnenden — dann gehört der Stand in die DB oder nach Redis.

Wie ein `ConcurrentHashMap` als Singleton-Bean: Der Router legt den Eintrag an und räumt ihn weg,
die Engine meldet nur in bestehende Einträge. So schreibt das Eval-Skript, das die Engine direkt
aufruft, nichts hinein.
"""

from dataclasses import asdict, dataclass
from uuid import UUID


@dataclass
class Fortschritt:
    phase: str  # "suche" (Stufe 1–3) oder "bewertung" (Claude)
    bewertet: int = 0
    gesamt: int = 0


_laufende: dict[UUID, Fortschritt] = {}


def beginne(suchprofil_id: UUID) -> None:
    _laufende[suchprofil_id] = Fortschritt(phase="suche")


def beende(suchprofil_id: UUID) -> None:
    _laufende.pop(suchprofil_id, None)


def starte_bewertung(suchprofil_id: UUID, gesamt: int) -> None:
    if (f := _laufende.get(suchprofil_id)) is not None:
        f.phase, f.bewertet, f.gesamt = "bewertung", 0, gesamt


def melde_bewertet(suchprofil_id: UUID, anzahl: int) -> None:
    if (f := _laufende.get(suchprofil_id)) is not None:
        f.bewertet = min(f.bewertet + anzahl, f.gesamt)


def lese(suchprofil_id: UUID) -> dict | None:
    f = _laufende.get(suchprofil_id)
    return asdict(f) if f is not None else None
