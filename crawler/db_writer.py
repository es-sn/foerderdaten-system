"""Persistiert gescrapte Rohdatensätze in foerderprogramme + quellen.

Wie ein Java Repository-Service: nimmt RawRecord-Objekte entgegen und
führt INSERT, UPDATE oder SKIP durch — abhängig von quellen_url und inhalts_hash.

  quellen_url  → eindeutiger Identifikator (wie ein Natural Key)
  inhalts_hash → Fingerabdruck des Inhalts, erkennt Änderungen
"""
import hashlib
import logging
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from crawler.base import QuelleInfo, RawRecord
from db.models import Foerderprogramm, Quelle
from utils.prompt_schutz import injection_verdacht
from utils.taxonomie import normalisiere_region

# Rollierende Programme: frist ist None, aber der Bewerbungsfrist-Rohtext signalisiert
# fortlaufende Antragstellung → antragsstatus "offen" (S3, regelbasiert statt LLM).
_ROLLING_KEYWORDS = (
    "fortlaufend", "jederzeit", "laufend", "kontinuierlich",
    "ganzjährig", "rollierend", "keine frist", "ohne frist",
)


def _leite_antragsstatus(frist: date | None, bewerbungsfrist_text: str | None) -> str:
    """Leitet antragsstatus deterministisch ab (kein LLM, Fix S3).

    frist gesetzt → offen/geschlossen je nach Datum;
    frist None + Rolling-Keyword → offen; sonst unbekannt.
    """
    if frist is not None:
        return "offen" if frist >= date.today() else "geschlossen"
    text = (bewerbungsfrist_text or "").lower()
    if any(kw in text for kw in _ROLLING_KEYWORDS):
        return "offen"
    return "unbekannt"


def schliesse_abgelaufene(db: Session) -> int:
    """Setzt Programme mit abgelaufener Frist auf „geschlossen" (D-23). Gibt die Anzahl zurück.

    `_leite_antragsstatus` rechnet nur beim Anlegen und bei geändertem Inhalt. Läuft eine Frist
    ab, während die Quellseite gleich bleibt, rechnet sonst niemand nach. Gilt auch für
    kuratierte Datensätze — ihre Frist ist belegt, der Status folgt ihr. „unbekannt" mit
    vergangener Frist wird ebenfalls geschlossen: dieselbe Regel wie in `_leite_antragsstatus`
    (Frist gesetzt → Datum entscheidet). Nur in diese Richtung: Wiedereröffnen braucht eine
    neue Frist, und die kommt über Crawl oder Kuratierung.
    """
    anzahl = (
        db.query(Foerderprogramm)
        .filter(
            Foerderprogramm.frist < date.today(),
            Foerderprogramm.antragsstatus.in_(("offen", "unbekannt")),
        )
        .update({Foerderprogramm.antragsstatus: "geschlossen"}, synchronize_session=False)
    )
    db.commit()
    logging.info("Antragsstatus nachgerechnet: %s Programme mit abgelaufener Frist geschlossen", anzahl)
    return anzahl


def _content_hash(record: RawRecord) -> str:
    """SHA-256 über die inhaltlichen Kernfelder — ändert sich wenn die Seite aktualisiert wird."""
    parts = [
        record.titel or "",
        record.foerdergeber or "",
        record.beschreibung or "",
        str(record.betrag_max or ""),
        str(record.frist or ""),
        ",".join(sorted(record.region)),
        ",".join(sorted(record.themenfelder)),
        ",".join(sorted(record.foerderarten)),
        ",".join(sorted(record.zielgruppen)),
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def _host(url: str | None) -> str:
    return (urlparse(url or "").hostname or "").lower().removeprefix("www.")


def _ist_ursprungsquelle(programm_url: str, quelle: Quelle) -> bool:
    """Liegt die Programm-URL auf der Domain der Quelle selbst (SAB-Seite von der SAB gecrawlt)?"""
    host = _host(programm_url)
    return bool(host) and host == _host(quelle.url)


def _pruefe_injection(record: RawRecord) -> None:
    """C-16: Titel und Beschreibung landen in LLM-Prompts — Anweisungsversuche protokollieren."""
    fund = injection_verdacht(f"{record.titel or ''}\n{record.beschreibung or ''}")
    if fund:
        logging.warning("Verdacht auf Prompt Injection in %s: „%s\"", record.quellen_url, fund)


def get_or_create_quelle(db: Session, info: QuelleInfo) -> Quelle:
    """Gibt die Quellenzeile zurück oder legt sie neu an."""
    quelle = db.query(Quelle).filter_by(url=info.url).first()
    if quelle:
        return quelle

    logging.info("Lege neue Quelle an: %s", info.name)
    quelle = Quelle(name=info.name, url=info.url, typ=info.typ, robots_txt_geprueft=False, aktiv=True)
    db.add(quelle)
    db.flush()
    return quelle


def write_records(
    db: Session, records: list[RawRecord], quelle_info: QuelleInfo,
    vorfilter_skip: bool = False,
) -> tuple[int, int, int, int]:
    """Schreibt Förderprogramme in die DB mit INSERT / UPDATE / SKIP-Logik.

    Nach dem Schreiben werden Programme dieser Quelle, deren URL nicht mehr
    im Crawl auftaucht, als inaktiv markiert (url_aktiv=False).

    vorfilter_skip: Bei kuratierten Quellen (z. B. DSEE, ~99,6 % Passrate) den Vorfilter
    (Stufe 1) überspringen — Programme direkt als relevant markieren (vorfilter_relevant=True),
    statt sie für die ~30 s/Programm teure Relevanz-Klassifikation auf NULL zu lassen (S1).

    Returns:
        (inserted, updated, skipped, inaktiv_markiert)
    """
    quelle = get_or_create_quelle(db, quelle_info)
    # True → Stufe 1 überspringt (verarbeitet nur vorfilter_relevant IS NULL); None → Vorfilter läuft.
    vorfilter_default: bool | None = True if vorfilter_skip else None
    inserted = 0
    updated = 0
    skipped = 0
    kollisionen = 0
    now = datetime.now(tz=timezone.utc)
    heute = now.date()

    for record in records:
        # Hash über die Rohwerte, gespeichert wird normiert: Ginge die Normierung in den Hash,
        # galten alle Bestände mit „Bundesweit" beim nächsten Lauf als geändert — und verlören
        # Vorfilter-Urteil und Embedding, ohne dass sich an der Quelle etwas geändert hat.
        new_hash = _content_hash(record)
        region = normalisiere_region(record.region)
        _pruefe_injection(record)

        existing: Foerderprogramm | None = (
            db.query(Foerderprogramm)
            .filter_by(quellen_url=record.quellen_url)
            .first()
        )

        # E-03/AP-27 Schutzflag: manuell gepflegte Programme sind kuratiertes Beraterinnen-
        # Wissen — der Crawler darf sie bei URL-Kollision NICHT überschreiben (analog zur
        # ki_ursprung-Invariante). Unangetastet lassen, als „unverändert" zählen.
        if existing is not None and existing.manuell_gepflegt:
            skipped += 1
            continue

        # D-24: Dieselbe URL aus einer zweiten Quelle. Früher überschrieb jeder Crawl den Inhalt
        # des anderen (samt Embedding-Reset), die Quellenzuordnung blieb beim Ersteinfüger.
        # Regel: Die Quelle, auf deren Domain die URL liegt, ist Eigentümer und übernimmt den
        # Datensatz; ein Aggregator lässt fremde Datensätze in Ruhe.
        if existing is not None and existing.quellen_id != quelle.id:
            if _ist_ursprungsquelle(record.quellen_url, quelle):
                logging.info("URL-Kollision: %s wechselt zur Ursprungsquelle %s",
                             record.quellen_url, quelle.name)
                existing.quellen_id = quelle.id
                existing.inhalts_hash = None  # erzwingt den Update-Zweig mit dem Inhalt der Ursprungsquelle
            else:
                logging.warning("URL-Kollision: %s gehört schon zu einer anderen Quelle — nicht überschrieben",
                                record.quellen_url)
                kollisionen += 1
                continue

        if existing is None:
            db.add(Foerderprogramm(
                quellen_id=quelle.id,
                quellen_url=record.quellen_url,
                name=record.titel,
                foerdergeber=record.foerdergeber,
                beschreibung=record.beschreibung,
                foerderarten=record.foerderarten,
                themenfelder=record.themenfelder,
                zielgruppen=record.zielgruppen,
                region=region,
                betrag_max=record.betrag_max,
                frist=record.frist,
                antragsstatus=_leite_antragsstatus(record.frist, record.extra.get("bewerbungsfrist_text")),
                vorfilter_relevant=vorfilter_default,
                inhalts_hash=new_hash,
                letzter_crawl=now,
                zuletzt_geprueft=heute,
                begleitdokumente=record.extra if record.extra else None,
            ))
            inserted += 1

        elif existing.inhalts_hash != new_hash:
            # Rohdaten aktualisieren
            existing.name = record.titel
            existing.foerdergeber = record.foerdergeber
            existing.beschreibung = record.beschreibung
            existing.foerderarten = record.foerderarten
            existing.themenfelder = record.themenfelder
            existing.zielgruppen = record.zielgruppen
            existing.region = region
            existing.betrag_max = record.betrag_max
            existing.frist = record.frist
            existing.inhalts_hash = new_hash
            existing.letzter_crawl = now
            existing.zuletzt_geprueft = heute
            existing.begleitdokumente = record.extra if record.extra else None
            # KI-Felder zurücksetzen — Inhalt hat sich geändert, Extraktion muss neu laufen.
            # Bei kuratierten Quellen Vorfilter überspringen (direkt relevant statt NULL).
            existing.vorfilter_relevant = vorfilter_default
            existing.konfidenz_score = None
            existing.beschreibung_embedding = None
            existing.betrag_min = None
            existing.antragsstatus = _leite_antragsstatus(record.frist, record.extra.get("bewerbungsfrist_text"))
            existing.url_aktiv = True
            updated += 1

        else:
            # D-14: letzter_crawl heißt „zuletzt geändert", zuletzt_geprueft „zuletzt abgerufen".
            # Nur so unterscheidet sich „seit Monaten stabil" von „seit Monaten nicht angesehen".
            # Kuratierte Datensätze erreichen diesen Zweig nie (continue oben) — dort bleibt das
            # Feld das Prüfdatum des Fachbereichs.
            existing.url_aktiv = True  # ggf. reaktivieren falls vorher inaktiv
            existing.zuletzt_geprueft = heute
            skipped += 1

    # Programme dieser Quelle markieren die nicht mehr auf der Quellseite sind
    crawled_urls = {r.quellen_url for r in records}
    inaktiv_markiert = 0
    for prog in db.query(Foerderprogramm).filter_by(quellen_id=quelle.id).all():
        if prog.quellen_url not in crawled_urls:
            if prog.url_aktiv:
                prog.url_aktiv = False
                inaktiv_markiert += 1
                logging.info("Nicht mehr verfügbar: %s", prog.name[:70])

    db.commit()
    logging.info(
        "DB-Write: %s neu | %s aktualisiert | %s unverändert | %s als inaktiv markiert | "
        "%s fremde URLs übersprungen (D-24)",
        inserted, updated, skipped, inaktiv_markiert, kollisionen,
    )
    return inserted, updated, skipped + kollisionen, inaktiv_markiert