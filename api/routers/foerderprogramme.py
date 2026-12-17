import asyncio
import logging
from datetime import date
from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.deps import get_current_user, get_db
from api.matching.engine import _cosine, _erzeuge_embedding
from api.schemas.foerderprogramm import (
    DublettenCheckRequest,
    DublettenCheckResponse,
    DublettenKandidat,
    FoerderprogrammAutofillFeld,
    FoerderprogrammAutofillRequest,
    FoerderprogrammAutofillResponse,
    FoerderprogrammCreate,
    FoerderprogrammListItem,
    FoerderprogrammListResponse,
    FoerderprogrammRead,
    FoerderprogrammStatistik,
    FoerderprogrammUpdate,
    QuellenZaehlung,
)
from api.schemas.ki_herkunft import merge_ki_herkunft
from db.models import Foerderprogramm, KiKostenLog, Quelle, User
from ki_pipeline.extraktion import konfidenz_aus_datensatz
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten

router = APIRouter(prefix="/foerderprogramme", tags=["Förderprogramme"])
_log = logging.getLogger(__name__)

# Natural Key der manuellen Sammelquelle (Design-Entscheidung: „der Mensch ist der Vorfilter").
_MANUELLE_QUELLE_URL = "berater:manuell"
_MANUELLE_QUELLE_NAME = "Manuell (Beraterin)"
# Ab dieser Cosine-Ähnlichkeit wird ein bestehendes Programm als möglicher Dublette-Kandidat gemeldet.
_DUBLETTEN_SCHWELLE = 0.60


def _leite_antragsstatus_manuell(frist: date | None) -> str:
    """Antragsstatus für manuell gepflegte Programme.

    Abweichung zum Crawler (db_writer._leite_antragsstatus): ohne Frist gilt „offen"
    statt „unbekannt" — eine Beraterin pflegt bewusst ein aktuell offenes Programm ein,
    das im Matching-Hartfilter (verlangt antragsstatus='offen') auffindbar sein soll.
    """
    if frist is None:
        return "offen"
    return "offen" if frist >= date.today() else "geschlossen"


def _berechne_konfidenz_manuell(data: FoerderprogrammCreate | FoerderprogrammUpdate, antragsstatus: str) -> float:
    """Konfidenz für ein von Hand gepflegtes Programm — dieselbe Regel wie in der Pipeline.

    C-18: Die Gewichte standen hier früher ein zweites Mal im Code und liefen darum auseinander.
    Jetzt rechnet `konfidenz_aus_datensatz` auch hier; der Request-Body wird dafür auf die
    Feldnamen des Datensatzes abgebildet.
    """
    return konfidenz_aus_datensatz(SimpleNamespace(
        foerderarten=data.foerderarten,
        themenfelder=data.themenfelder,
        zielgruppen=data.zielgruppen,
        region=data.region,
        betrag_min=data.betrag_min,
        betrag_max=data.betrag_max,
        frist=data.frist,
        antragsstatus=antragsstatus,
    ))


def _embedding_text(programm: Foerderprogramm) -> str:
    """Wie ki_pipeline.run._build_embedding_text: Name + Tags + Beschreibung."""
    parts: list[str] = [programm.name]
    tags = [*programm.foerderarten, *programm.themenfelder, *programm.zielgruppen, *programm.region]
    if tags:
        parts.append(", ".join(tags))
    if programm.beschreibung:
        parts.append(programm.beschreibung)
    return "\n".join(parts)


async def _setze_embedding(programm: Foerderprogramm) -> None:
    """Erzeugt dense+sparse synchron, damit das Programm sofort matchbar ist (Stufe 3)."""
    dense, sparse = await _erzeuge_embedding(_embedding_text(programm), settings.bge_service_url)
    if dense is not None:
        programm.beschreibung_embedding = dense
        programm.beschreibung_sparse = sparse
    else:
        # Kein harter Fehler — die Pipeline (Stufe 3) holt das Embedding beim nächsten Lauf nach.
        _log.warning("Embedding für manuelles Programm '%s' fehlgeschlagen — Stufe 3 holt nach", programm.name)


async def _get_or_create_manuelle_quelle(db: AsyncSession) -> Quelle:
    result = await db.execute(select(Quelle).where(Quelle.url == _MANUELLE_QUELLE_URL))
    quelle = result.scalar_one_or_none()
    if quelle is None:
        quelle = Quelle(
            name=_MANUELLE_QUELLE_NAME, url=_MANUELLE_QUELLE_URL, typ="manuell",
            robots_txt_geprueft=True, aktiv=True,
        )
        db.add(quelle)
        await db.flush()
    return quelle


@router.post("/autofill", response_model=FoerderprogrammAutofillResponse)
async def autofill_foerderprogramm(
    body: FoerderprogrammAutofillRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """URL → KI-Autofill der Programmfelder (E-03/AP-27, rekombiniert AP-13)."""
    from api.ki_autofill import crawle_url
    from api.ki_programm_autofill import extrahiere_programm

    text = await asyncio.to_thread(crawle_url, body.url)
    if text is None:
        return FoerderprogrammAutofillResponse(fehler="Website konnte nicht geladen werden. Bitte URL prüfen.")

    ergebnis, input_tok, output_tok = await asyncio.to_thread(extrahiere_programm, text, body.url)
    # Vor der Fehlerprüfung: auch eine unbrauchbare Antwort ist abgerechnet (C-20)
    if input_tok is not None and output_tok is not None:
        kosten = _berechne_kosten(input_tok, output_tok)
        # foerderprogramm_id bleibt null — das Programm existiert bei der Extraktion noch nicht.
        db.add(KiKostenLog(
            aufruf_typ="programm_autofill",
            modell=_CLAUDE_MODELL,
            input_tokens=input_tok,
            output_tokens=output_tok,
            kosten_usd=kosten,
        ))
        await db.commit()
        _log.info("Programm-Autofill [%s]: %d+%d Tokens | $%.4f", body.url, input_tok, output_tok, kosten)

    if ergebnis is None:
        return FoerderprogrammAutofillResponse(fehler="KI-Extraktion fehlgeschlagen. Felder bitte manuell ausfüllen.")

    return FoerderprogrammAutofillResponse(
        **{k: FoerderprogrammAutofillFeld(**v) for k, v in ergebnis.items()},
        ki_quelle=_CLAUDE_MODELL,
    )


@router.post("/dubletten-check", response_model=DublettenCheckResponse)
async def dubletten_check(
    body: DublettenCheckRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Prüft per Vektorsuche, ob es bereits ähnliche Programme gibt (Design-Entscheidung 3).

    Exakter Python-Cosine-Full-Scan (wie das Matching) — kein IVFFlat-Index, dessen
    Recall bei Default-probes für die Dublettensuche zu niedrig wäre (Memory ivfflat_recall).
    """
    text = body.name + (("\n" + body.beschreibung) if body.beschreibung else "")
    dense, _sparse = await _erzeuge_embedding(text, settings.bge_service_url)
    if dense is None:
        return DublettenCheckResponse(kandidaten=[])

    result = await db.execute(
        select(Foerderprogramm).where(Foerderprogramm.beschreibung_embedding.isnot(None))
    )
    bewertet: list[tuple[float, Foerderprogramm]] = []
    for prog in result.scalars().all():
        sim = _cosine(dense, list(prog.beschreibung_embedding))
        if sim >= _DUBLETTEN_SCHWELLE:
            bewertet.append((sim, prog))

    bewertet.sort(key=lambda x: x[0], reverse=True)
    kandidaten = [
        DublettenKandidat(
            id=prog.id, name=prog.name, foerdergeber=prog.foerdergeber,
            quellen_url=prog.quellen_url, aehnlichkeit=round(sim, 3),
        )
        for sim, prog in bewertet[:5]
    ]
    return DublettenCheckResponse(kandidaten=kandidaten)


@router.post("", response_model=FoerderprogrammRead, status_code=status.HTTP_201_CREATED)
async def create_foerderprogramm(
    body: FoerderprogrammCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Manuelle Anlage eines Förderprogramms durch eine Beraterin (E-03/AP-27 Phase 1)."""
    quelle = await _get_or_create_manuelle_quelle(db)
    antragsstatus = _leite_antragsstatus_manuell(body.frist)
    herkunft = {k: v.model_dump() for k, v in body.ki_herkunft.items()} if body.ki_herkunft else None

    programm = Foerderprogramm(
        quellen_id=quelle.id,
        quellen_url=body.quellen_url,
        name=body.name,
        foerdergeber=body.foerdergeber,
        beschreibung=body.beschreibung,
        foerderarten=body.foerderarten,
        themenfelder=body.themenfelder,
        zielgruppen=body.zielgruppen,
        region=body.region,
        betrag_min=body.betrag_min,
        betrag_max=body.betrag_max,
        frist=body.frist,
        antragsstatus=antragsstatus,
        zuletzt_geprueft=body.zuletzt_geprueft,
        ki_herkunft=herkunft,
        manuell_gepflegt=True,
        # Der Mensch IST der Vorfilter — kein KI-Vorfilter (Stufe 1) über manuelle Programme.
        vorfilter_relevant=True,
        url_aktiv=True,
        konfidenz_score=_berechne_konfidenz_manuell(body, antragsstatus),
    )
    await _setze_embedding(programm)
    db.add(programm)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ein Programm mit dieser URL existiert bereits.",
        )
    await db.refresh(programm)
    return FoerderprogrammRead.model_validate(programm)


@router.get("", response_model=FoerderprogrammListResponse)
async def list_foerderprogramme(
    q: str | None = Query(None, description="Freitextsuche in Name und Fördergeber"),
    antragsstatus: str | None = Query(None, description="Filter: offen | geschlossen"),
    vorfilter_relevant: bool | None = Query(None, description="Filter: KI-Vorfilter-Ergebnis"),
    quellen_id: UUID | None = Query(None, description="Filter: Quelle"),
    themenfeld: str | None = Query(None, description="Filter: einzelnes Themenfeld (DSEE-Taxonomie)"),
    bundesland: str | None = Query(None, description="Filter: einzelnes Bundesland (exakt, region enthält den Wert)"),
    zeige_ersetzte: bool = Query(
        False,
        description=(
            "True zeigt auch Datensätze, die ein kuratiertes Programm vertritt "
            "(SAB-Sensoren, bestätigte Dubletten). Standard: ausgeblendet."
        ),
    ),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    # outerjoin: Programme ohne Quelle (quellen_id NULL) bleiben in der Liste
    query = (
        select(Foerderprogramm, Quelle.name)
        .outerjoin(Quelle, Foerderprogramm.quellen_id == Quelle.id)
        .order_by(Foerderprogramm.updated_at.desc())
    )

    if q:
        pattern = f"%{q}%"
        query = query.where(
            or_(
                Foerderprogramm.name.ilike(pattern),
                Foerderprogramm.foerdergeber.ilike(pattern),
            )
        )
    if antragsstatus:
        query = query.where(Foerderprogramm.antragsstatus == antragsstatus)
    if vorfilter_relevant is not None:
        query = query.where(Foerderprogramm.vorfilter_relevant == vorfilter_relevant)
    if quellen_id is not None:
        query = query.where(Foerderprogramm.quellen_id == quellen_id)
    if themenfeld:
        # PostgreSQL: themenfeld = ANY(themenfelder) — Array enthält das Element
        query = query.where(Foerderprogramm.themenfelder.any(themenfeld))
    if bundesland:
        # exakte Übereinstimmung: bundesweite Programme werden NICHT mit eingeschlossen
        query = query.where(Foerderprogramm.region.any(bundesland))
    if not zeige_ersetzte:
        # D-21: Sensor und bestätigte Dublette stünden sonst neben der kuratierten Fassung
        # desselben Programms — beim Nachschlagen genauso verwirrend wie im Matching.
        query = query.where(Foerderprogramm.ersetzt_durch.is_(None))

    # Gesamtanzahl vor Pagination — nötig für "X von Y" und "Mehr laden"
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    result = await db.execute(query.offset(skip).limit(limit))

    items: list[FoerderprogrammListItem] = []
    for programm, quelle_name in result.all():
        item = FoerderprogrammListItem.model_validate(programm)
        item.quelle_name = quelle_name
        items.append(item)

    return FoerderprogrammListResponse(
        items=items,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/statistik", response_model=FoerderprogrammStatistik)
async def foerderprogramm_statistik(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Anzahl Programme je Quelle — Gesamtbestand, unabhängig von Listenfiltern.

    Ersetzte Datensätze bleiben draußen, damit die Zahl in der Quellenleiste zu dem passt,
    was die Liste zeigt (D-21).
    """
    stmt = (
        select(Foerderprogramm.quellen_id, Quelle.name, func.count())
        .outerjoin(Quelle, Foerderprogramm.quellen_id == Quelle.id)
        .where(Foerderprogramm.ersetzt_durch.is_(None))
        .group_by(Foerderprogramm.quellen_id, Quelle.name)
        .order_by(func.count().desc())
    )
    rows = (await db.execute(stmt)).all()
    nach_quelle = [
        QuellenZaehlung(quellen_id=quellen_id, quelle_name=quelle_name, anzahl=anzahl)
        for quellen_id, quelle_name, anzahl in rows
    ]
    return FoerderprogrammStatistik(
        gesamt=sum(z.anzahl for z in nach_quelle),
        nach_quelle=nach_quelle,
    )


@router.get("/{programm_id}", response_model=FoerderprogrammRead)
async def get_foerderprogramm(
    programm_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Foerderprogramm).where(Foerderprogramm.id == programm_id)
    )
    programm = result.scalar_one_or_none()
    if programm is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Förderprogramm nicht gefunden",
        )
    return FoerderprogrammRead.model_validate(programm)


@router.patch("/{programm_id}", response_model=FoerderprogrammRead)
async def update_foerderprogramm(
    programm_id: UUID,
    body: FoerderprogrammUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Bearbeitet ein manuell gepflegtes Programm.

    Crawler-erzeugte Programme bleiben read-only (403) — sie werden vom Crawler+KI
    geschrieben (AP-11). Nur manuell gepflegte Programme sind editierbar.
    """
    result = await db.execute(select(Foerderprogramm).where(Foerderprogramm.id == programm_id))
    programm = result.scalar_one_or_none()
    if programm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Förderprogramm nicht gefunden")
    if not programm.manuell_gepflegt:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur manuell gepflegte Programme sind editierbar (Crawler-Programme sind read-only).",
        )

    antragsstatus = _leite_antragsstatus_manuell(body.frist)
    programm.quellen_url = body.quellen_url
    programm.name = body.name
    programm.foerdergeber = body.foerdergeber
    programm.beschreibung = body.beschreibung
    programm.foerderarten = body.foerderarten
    programm.themenfelder = body.themenfelder
    programm.zielgruppen = body.zielgruppen
    programm.region = body.region
    programm.betrag_min = body.betrag_min
    programm.betrag_max = body.betrag_max
    programm.frist = body.frist
    programm.antragsstatus = antragsstatus
    programm.zuletzt_geprueft = body.zuletzt_geprueft
    programm.konfidenz_score = _berechne_konfidenz_manuell(body, antragsstatus)

    incoming = {k: v.model_dump() for k, v in body.ki_herkunft.items()} if body.ki_herkunft else None
    programm.ki_herkunft = merge_ki_herkunft(programm.ki_herkunft, incoming)

    # Inhalt kann sich geändert haben → Embedding neu rechnen (sofort matchbar bleiben).
    await _setze_embedding(programm)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ein anderes Programm mit dieser URL existiert bereits.",
        )
    await db.refresh(programm)
    return FoerderprogrammRead.model_validate(programm)