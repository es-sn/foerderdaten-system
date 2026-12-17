"""Matching-Router (AP-06 + B-04).

POST /matching       — führt Matching aus, speichert Ergebnis, nutzt Fingerprint-Cache
GET  /matching/last  — liefert zuletzt gespeichertes Ergebnis für ein Suchprofil
GET  /matching/fortschritt — Stand eines laufenden Matchings
"""
import hashlib
import json
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.deps import get_current_user, get_db
from api.matching import fortschritt
from api.matching.engine import _DUBLETTEN_SCHWELLE, run_matching
from api.schemas.matching import (
    AuchGelistet,
    MatchingFortschritt,
    MatchingRequest,
    MatchingResponse,
    MatchingTreffer,
)
from api.schemas.matching_feedback import FeedbackCreate, FeedbackRead
from db.models import Foerderprogramm, MatchingFeedback, MatchingLauf, Suchprofil, User

log = logging.getLogger(__name__)

router = APIRouter(prefix="/matching", tags=["Matching"])


async def _berechne_fingerprint(
    suchprofil_id: UUID, db: AsyncSession, ki_reranking: bool = True
) -> str | None:
    """SHA-256 über den aktuellen Stand von Suchprofil + Förderprogramm-Daten.

    Identischer Hash → gleiche Datenbasis → gecachtes Ergebnis verwenden.
    Einflussgrößen: Suchprofil-Felder (via updated_at + Felder selbst) und
    MAX(foerderprogramme.updated_at) der aktiven, relevanten Programme.

    `ki_reranking` gehört mit in den Hash (F-05 Teil b): Schnell-Modus und voller Lauf
    liefern für dieselbe Datenbasis UNTERSCHIEDLICHE Ergebnisse (bis zu 50 statt 20 Treffer,
    ohne ki_score). Ohne diese Einflussgröße bekäme ein Schnell-Lauf das gecachte
    KI-Ergebnis zurück — und umgekehrt der nächste volle Lauf das KI-lose.
    """
    sp_result = await db.execute(select(Suchprofil).where(Suchprofil.id == suchprofil_id))
    sp = sp_result.scalar_one_or_none()
    if sp is None:
        return None

    max_result = await db.execute(
        select(func.max(Foerderprogramm.updated_at))
        # Kein Vorfilter-Kriterium: seit B-22 nehmen auch verworfene Programme am Matching teil.
        .where(Foerderprogramm.url_aktiv == True)           # noqa: E712
        # Wie der Hartfilter in Stufe 1 (D-21): ein aktualisierter Sensor darf den
        # Cache-Schlüssel nicht ändern, er nimmt am Matching gar nicht teil.
        .where(Foerderprogramm.ersetzt_durch.is_(None))
    )
    max_programm_updated = max_result.scalar_one_or_none()

    # Alle matchingrelevanten Felder einfließen lassen — sort_keys für deterministischen Hash
    data = {
        "suchprofil_updated_at": sp.updated_at.isoformat() if sp.updated_at else None,
        "themenfelder": sorted(sp.themenfelder or []),
        "foerderarten": sorted(sp.foerderarten or []),
        "region": sp.region,
        "betrag_min": str(sp.betrag_min) if sp.betrag_min is not None else None,
        "betrag_max": str(sp.betrag_max) if sp.betrag_max is not None else None,
        "freitext_beschreibung": sp.freitext_beschreibung,
        "max_programm_updated_at": max_programm_updated.isoformat() if max_programm_updated else None,
        "ki_reranking": ki_reranking,
        # D-09: ältere Läufe wurden ohne Dubletten-Zusammenfassung gespeichert
        "dubletten_schwelle": _DUBLETTEN_SCHWELLE,
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _treffer_zu_dicts(treffer: list[MatchingTreffer]) -> list[dict]:
    """Serialisiert Treffer für JSONB-Speicherung (Decimal/date → JSON-kompatibel)."""
    return [t.model_dump(mode="json") for t in treffer]


def _lauf_zu_response(lauf: MatchingLauf, aus_cache: bool) -> MatchingResponse:
    treffer = [MatchingTreffer.model_validate(d) for d in (lauf.treffer or [])]
    # C-15: Ob Stufe 4 wirklich lief, steht nicht in `ki_reranking_aktiv` (das hält nur fest,
    # ob sie angefordert war) — wohl aber in den Treffern selbst: ohne Claude gibt es keinen
    # `ki_score`. So überlebt der Hinweis auch einen Reload aus dem gespeicherten Lauf, ohne
    # dass dafür eine zusätzliche Spalte nötig wäre.
    gelaufen = any(t.ki_score is not None for t in treffer)
    return MatchingResponse(
        suchprofil_id=lauf.suchprofil_id,
        treffer=treffer,
        anzahl_treffer=lauf.anzahl_treffer,
        stufe1_count=lauf.stufe1_count,
        stufe2_count=lauf.stufe2_count,
        stufe3_count=lauf.stufe3_count,
        laufzeit_ms=lauf.laufzeit_ms,
        ki_reranking_aktiv=lauf.ki_reranking_aktiv,
        ki_reranking_gelaufen=gelaufen,
        ki_hinweis=_ki_hinweis(lauf.ki_reranking_aktiv, gelaufen, None),
        aus_cache=aus_cache,
        letzter_lauf_at=lauf.created_at,
    )


def _ki_hinweis(angefordert: bool, gelaufen: bool, fehler: str | None) -> str | None:
    """Klartext fuer die Beraterin, wenn Stufe 4 angefordert war, aber nicht lief (C-15).

    Der stille Fallback ist Absicht — ein Ergebnis ohne KI-Bewertung ist besser als keins.
    Stumm darf er nicht sein: Ohne Hinweis sieht eine Trefferliste ohne Claude-Urteil genauso
    aus wie eine mit, nur schlechter sortiert und ohne Begruendungen.
    """
    if not angefordert:
        return None
    if gelaufen:
        # B-25: Teilausfall — Stufe 4 lief, hat aber nicht das ganze Fenster bewertet. Ohne
        # diesen Zweig verschwände die Meldung, weil `gelaufen` True ist. Der Text aus der
        # Engine ist bereits Klartext für die Beraterin.
        return fehler
    grund = (fehler or "").lower()
    if "credit balance" in grund:
        return ("KI-Bewertung nicht verfügbar: Das Anthropic-Guthaben ist aufgebraucht. "
                "Die Treffer sind nach Themen- und Textähnlichkeit sortiert, nicht KI-geprüft.")
    if "usage limit" in grund:
        return ("KI-Bewertung nicht verfügbar: Das API-Limit des Monats ist erreicht. "
                "Die Treffer sind nach Themen- und Textähnlichkeit sortiert, nicht KI-geprüft.")
    if "api_key" in grund or "api-key" in grund:
        return ("KI-Bewertung nicht verfügbar: Kein API-Schlüssel konfiguriert. "
                "Die Treffer sind nach Themen- und Textähnlichkeit sortiert, nicht KI-geprüft.")
    return ("KI-Bewertung fehlgeschlagen — die Treffer sind nach Themen- und Textähnlichkeit "
            "sortiert, nicht KI-geprüft. Reihenfolge und Begründungen fehlen.")


@router.post("", response_model=MatchingResponse)
async def matching_ausfuehren(
    body: MatchingRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Führt das 4-stufige Matching aus.

    Fingerprint-Cache (B-04 Strategie C): Wenn sich weder das Suchprofil noch
    die Förderprogramme seit dem letzten Lauf geändert haben, wird das gespeicherte
    Ergebnis zurückgegeben — kein Claude-API-Aufruf, keine Wartezeit.
    """
    # Fingerprint berechnen und Cache prüfen
    fingerprint = await _berechne_fingerprint(body.suchprofil_id, db, body.ki_reranking)
    if fingerprint:
        cache_result = await db.execute(
            select(MatchingLauf)
            .where(MatchingLauf.suchprofil_id == body.suchprofil_id)
            .order_by(MatchingLauf.created_at.desc())
            .limit(1)
        )
        letzter_lauf = cache_result.scalar_one_or_none()
        if letzter_lauf and letzter_lauf.fingerprint == fingerprint:
            log.info("Fingerprint-Cache-Hit für Suchprofil %s", body.suchprofil_id)
            return _lauf_zu_response(letzter_lauf, aus_cache=True)

    # Volles Matching ausführen
    fortschritt.beginne(body.suchprofil_id)
    try:
        ergebnis = await run_matching(
            suchprofil_id=body.suchprofil_id,
            db=db,
            claude_api_key=settings.claude_api_key,
            bge_service_url=settings.bge_service_url,
            ki_reranking=body.ki_reranking,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    finally:
        fortschritt.beende(body.suchprofil_id)

    ki_aktiv = any(t.ki_score is not None for t in ergebnis.treffer)
    treffer_out = [
        MatchingTreffer(
            foerderprogramm_id=t.programm.id,
            name=t.programm.name,
            foerdergeber=t.programm.foerdergeber,
            region=t.programm.region,
            themenfelder=t.programm.themenfelder,
            foerderarten=t.programm.foerderarten,
            betrag_min=t.programm.betrag_min,
            betrag_max=t.programm.betrag_max,
            frist=t.programm.frist,
            antragsstatus=t.programm.antragsstatus,
            quellen_url=t.programm.quellen_url,
            antragsseite=(t.programm.begleitdokumente or {}).get("antragsseite"),
            zuletzt_geprueft=t.programm.zuletzt_geprueft,
            manuell_gepflegt=t.programm.manuell_gepflegt,
            tag_score=round(t.tag_score, 4),
            vektor_score=round(t.vektor_score, 4),
            ki_score=round(t.ki_score, 4) if t.ki_score is not None else None,
            gesamt_score=round(t.gesamt_score, 4),
            begruendung=t.begruendung,
            auch_gelistet=[
                AuchGelistet(foerderprogramm_id=p.id, name=p.name, quellen_url=p.quellen_url)
                for p in t.auch_gelistet
            ],
        )
        for t in ergebnis.treffer
    ]

    # Ergebnis persistieren (B-04 Strategie B)
    lauf = MatchingLauf(
        suchprofil_id=ergebnis.suchprofil_id,
        fingerprint=fingerprint,
        treffer=_treffer_zu_dicts(treffer_out),
        anzahl_treffer=len(treffer_out),
        stufe1_count=ergebnis.stufe1_count,
        stufe2_count=ergebnis.stufe2_count,
        stufe3_count=ergebnis.stufe3_count,
        laufzeit_ms=ergebnis.laufzeit_ms,
        ki_reranking_aktiv=ki_aktiv,
    )
    db.add(lauf)
    await db.commit()
    await db.refresh(lauf)

    return MatchingResponse(
        suchprofil_id=ergebnis.suchprofil_id,
        treffer=treffer_out,
        anzahl_treffer=len(treffer_out),
        stufe1_count=ergebnis.stufe1_count,
        stufe2_count=ergebnis.stufe2_count,
        stufe3_count=ergebnis.stufe3_count,
        laufzeit_ms=ergebnis.laufzeit_ms,
        ki_reranking_aktiv=ki_aktiv,
        ki_reranking_gelaufen=ergebnis.ki_reranking_gelaufen,
        ki_hinweis=_ki_hinweis(ki_aktiv, ergebnis.ki_reranking_gelaufen, ergebnis.ki_fehler),
        aus_cache=False,
        letzter_lauf_at=lauf.created_at,
    )


@router.get("/fortschritt", response_model=MatchingFortschritt | None)
async def matching_fortschritt(
    suchprofil_id: UUID = Query(..., description="ID des Suchprofils"),
    _: User = Depends(get_current_user),
):
    """Stand eines laufenden Matchings (E-14 Maßnahme 9). None, wenn keines läuft.

    Das Frontend fragt ihn jede Sekunde ab, solange POST /matching wartet.
    """
    return fortschritt.lese(suchprofil_id)


@router.get("/last", response_model=MatchingResponse | None)
async def letztes_matching(
    suchprofil_id: UUID = Query(..., description="ID des Suchprofils"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Liefert das zuletzt gespeicherte Matching-Ergebnis für ein Suchprofil.

    Gibt None (HTTP 200) zurück wenn noch kein Lauf existiert.
    Das Frontend nutzt diesen Endpunkt beim Seitenaufruf, um sofort das letzte
    Ergebnis anzuzeigen ohne ein neues Matching auszulösen.
    """
    result = await db.execute(
        select(MatchingLauf)
        .where(MatchingLauf.suchprofil_id == suchprofil_id)
        .order_by(MatchingLauf.created_at.desc())
        .limit(1)
    )
    lauf = result.scalar_one_or_none()
    if lauf is None:
        return None
    return _lauf_zu_response(lauf, aus_cache=False)


@router.post("/feedback", response_model=FeedbackRead)
async def feedback_setzen(
    body: FeedbackCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Setzt oder aktualisiert das Relevanz-Feedback der Beraterin für einen Treffer (Upsert).

    Eine Stimme je (Suchprofil, Programm, Beraterin) — erneutes Senden überschreibt sie.
    """
    result = await db.execute(
        select(MatchingFeedback).where(
            MatchingFeedback.suchprofil_id == body.suchprofil_id,
            MatchingFeedback.foerderprogramm_id == body.foerderprogramm_id,
            MatchingFeedback.user_id == user.id,
        )
    )
    feedback = result.scalar_one_or_none()

    if feedback is None:
        feedback = MatchingFeedback(
            suchprofil_id=body.suchprofil_id,
            foerderprogramm_id=body.foerderprogramm_id,
            user_id=user.id,
        )
        db.add(feedback)

    feedback.bewertung = body.bewertung
    feedback.kommentar = body.kommentar
    feedback.tag_score = body.tag_score
    feedback.vektor_score = body.vektor_score
    feedback.ki_score = body.ki_score
    feedback.gesamt_score = body.gesamt_score

    await db.commit()
    await db.refresh(feedback)
    return FeedbackRead.model_validate(feedback)


@router.get("/feedback", response_model=list[FeedbackRead])
async def feedback_liste(
    suchprofil_id: UUID = Query(..., description="ID des Suchprofils"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Liefert das Feedback der aktuellen Beraterin für ein Suchprofil (für den UI-Zustand)."""
    result = await db.execute(
        select(MatchingFeedback).where(
            MatchingFeedback.suchprofil_id == suchprofil_id,
            MatchingFeedback.user_id == user.id,
        )
    )
    return [FeedbackRead.model_validate(f) for f in result.scalars().all()]


@router.delete("/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def feedback_loeschen(
    suchprofil_id: UUID = Query(...),
    foerderprogramm_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Zieht das Feedback zurück (Toggle: gleiche Bewertung erneut klicken = entfernen)."""
    result = await db.execute(
        select(MatchingFeedback).where(
            MatchingFeedback.suchprofil_id == suchprofil_id,
            MatchingFeedback.foerderprogramm_id == foerderprogramm_id,
            MatchingFeedback.user_id == user.id,
        )
    )
    feedback = result.scalar_one_or_none()
    if feedback is not None:
        await db.delete(feedback)
        await db.commit()