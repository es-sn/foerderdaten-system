"""Abstrakte Basisklasse für alle Crawler — wie eine Java Abstract Class."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class QuelleInfo:
    """Metadaten zur Crawling-Quelle — wird in der Tabelle `quellen` gespeichert."""

    name: str
    url: str
    typ: str  # static | js | api | pdf


@dataclass
class RawRecord:
    """Rohes Scraping-Ergebnis eines Förderprogramms, vor DB-Mapping.

    Wie ein Java-DTO: trägt die Daten zwischen Scraping-Schicht und DB-Schicht.
    """

    titel: str
    foerdergeber: str
    quellen_url: str
    beschreibung: str | None = None
    region: list[str] = field(default_factory=list)
    themenfelder: list[str] = field(default_factory=list)
    foerderarten: list[str] = field(default_factory=list)
    zielgruppen: list[str] = field(default_factory=list)
    betrag_max: float | None = None
    frist: date | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class BaseCrawler(ABC):
    """Abstrakte Basisklasse für alle Crawler.

    Jede Quelle (DSEE, Bundesförderung, …) implementiert diese Klasse —
    ähnlich einem Java Interface mit zwei zu implementierenden Methoden.
    """

    @property
    @abstractmethod
    def quelle_info(self) -> QuelleInfo:
        """Metadaten dieser Quelle für die `quellen`-Tabelle."""
        ...

    @abstractmethod
    def crawl(self) -> list[RawRecord]:
        """Scrapt alle Programme der Quelle und gibt Rohdatensätze zurück."""
        ...

    def write(self, db, records: list[RawRecord], vorfilter_skip: bool = False) -> tuple[int, int, int, int]:
        """Schreibt die Rohdatensätze in die DB. Rückgabe: (neu, aktualisiert, unverändert, inaktiv).

        Überschreibbarer Haken (Template Method): der Normalfall ist `db_writer.write_records`.
        Der kuratierte Import braucht einen eigenen Weg, weil er Felder setzt, die kein
        Crawler kennt (manuell_gepflegt, ersetzt_durch, Eigenanteil, Antragsstatus).
        """
        from crawler.db_writer import write_records

        return write_records(db, records, self.quelle_info, vorfilter_skip=vorfilter_skip)
