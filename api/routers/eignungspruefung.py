"""Router für AP-12 Eignungsprüfung: POST /eignungspruefung + PDF-Export."""
import asyncio
import io
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.ki_eignungspruefung import EignungspruefungFehler, pruefe_eignung
from api.pdf_export import ProgrammStammdaten, erstelle_eignungspruefung_pdf
from api.schemas.eignungspruefung import EignungspruefungPdfRequest, EignungspruefungRequest, EignungspruefungResponse
from db.models import Anfrage, Foerderprogramm, KiKostenLog, Organisation, User
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten

router = APIRouter(prefix="/eignungspruefung", tags=["Eignungsprüfung"])
_log = logging.getLogger(__name__)


async def _lade_daten(
    anfrage_id: UUID,
    programm_ids: list[UUID],
    db: AsyncSession,
) -> tuple[Anfrage, Organisation | None, list[Foerderprogramm]]:
    anfrage_result = await db.execute(select(Anfrage).where(Anfrage.id == anfrage_id))
    anfrage = anfrage_result.scalar_one_or_none()
    if anfrage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anfrage nicht gefunden")

    organisation: Organisation | None = None
    if anfrage.organisations_id:
        org_result = await db.execute(
            select(Organisation).where(Organisation.id == anfrage.organisations_id)
        )
        organisation = org_result.scalar_one_or_none()

    programme_result = await db.execute(
        select(Foerderprogramm).where(Foerderprogramm.id.in_(programm_ids))
    )
    programme = list(programme_result.scalars().all())

    return anfrage, organisation, programme


@router.post("", response_model=EignungspruefungResponse)
async def eignungspruefung(
    body: EignungspruefungRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    anfrage, organisation, programme = await _lade_daten(body.anfrage_id, body.programm_ids, db)

    if not programme:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Keine der angegebenen Förderprogramme gefunden",
        )

    org_dict = _organisation_als_dict(organisation)
    programm_dicts = [_programm_als_dict(p) for p in programme]

    try:
        ergebnisse, input_tok, output_tok = await asyncio.to_thread(
            pruefe_eignung, org_dict, programm_dicts, _vorhaben_als_dict(anfrage)
        )
    except EignungspruefungFehler as exc:
        if exc.input_tok is not None and exc.output_tok is not None:
            await _logge_kosten(db, exc.input_tok, exc.output_tok, body.anfrage_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Eignungsprüfung fehlgeschlagen — {exc}",
        ) from exc

    await _logge_kosten(db, input_tok, output_tok, body.anfrage_id)

    return EignungspruefungResponse(
        anfrage_id=anfrage.id,
        organisations_name=organisation.name if organisation else None,
        ergebnisse=ergebnisse,
    )


async def _logge_kosten(db: AsyncSession, input_tok: int, output_tok: int, anfrage_id: UUID) -> None:
    db.add(KiKostenLog(
        aufruf_typ="eignungspruefung",
        modell=_CLAUDE_MODELL,
        input_tokens=input_tok,
        output_tokens=output_tok,
        kosten_usd=_berechne_kosten(input_tok, output_tok),
        anfrage_id=anfrage_id,
    ))
    await db.commit()


async def _lade_stammdaten(
    programm_ids: list[UUID], db: AsyncSession
) -> dict[str, ProgrammStammdaten]:
    """Kenndaten je Programm für den Bericht (A-12 Teil 1).

    Bewusst aus der Datenbank und nicht aus dem Request-Body: Der Bericht verlässt das Haus,
    seine Zahlen dürfen nicht aus dem Browser stammen. Der Verzicht aus AP-12 galt dem zweiten
    *Claude*-Aufruf — eine Abfrage kostet nichts.
    """
    if not programm_ids:
        return {}
    result = await db.execute(
        select(Foerderprogramm).where(Foerderprogramm.id.in_(programm_ids))
    )
    stammdaten: dict[str, ProgrammStammdaten] = {}
    for p in result.scalars().all():
        # Nur kuratierte Programme führen die Antragsseite getrennt vom Richtlinientext (D-21).
        antragsseite = (p.begleitdokumente or {}).get("antragsseite")
        stammdaten[str(p.id)] = ProgrammStammdaten(
            foerdergeber=p.foerdergeber,
            antragsstatus=p.antragsstatus,
            frist=p.frist,
            betrag_min=float(p.betrag_min) if p.betrag_min else None,
            betrag_max=float(p.betrag_max) if p.betrag_max else None,
            quellen_url=p.quellen_url,
            antragsseite=antragsseite if isinstance(antragsseite, str) else None,
            zuletzt_geprueft=p.zuletzt_geprueft,
            manuell_gepflegt=p.manuell_gepflegt,
        )
    fehlend = len(programm_ids) - len(stammdaten)
    if fehlend:
        _log.warning("PDF-Export: %d von %d Programmen nicht mehr im Bestand", fehlend, len(programm_ids))
    return stammdaten


async def _lade_beraterin(
    anfrage_id: UUID | None, db: AsyncSession
) -> tuple[str, str] | None:
    """Ansprechpartnerin für den Bericht an die Organisation (A-12 Teil 2).

    Fehlt sie, bleibt der Bericht ohne Kontaktzeile — das ist besser als ein erfundener Name.
    """
    if anfrage_id is None:
        return None
    result = await db.execute(
        select(User.name, User.email)
        .join(Anfrage, Anfrage.beraterin_id == User.id)
        .where(Anfrage.id == anfrage_id)
    )
    zeile = result.first()
    if zeile is None:
        _log.info("PDF-Export für die Organisation: keine Beraterin an Anfrage %s", anfrage_id)
        return None
    return zeile[0], zeile[1]


@router.post("/pdf")
async def eignungspruefung_pdf(
    body: EignungspruefungPdfRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Generiert PDF aus bereits vorliegenden Ergebnissen — kein Claude-Aufruf."""
    stammdaten = await _lade_stammdaten([e.programm_id for e in body.ergebnisse], db)
    beraterin = await _lade_beraterin(body.anfrage_id, db) if body.adressat == "organisation" else None
    pdf_bytes = erstelle_eignungspruefung_pdf(
        organisations_name=body.organisations_name,
        ergebnisse=body.ergebnisse,
        anfrage_anliegen=body.anfrage_anliegen,
        anfrage_projektidee=body.anfrage_projektidee,
        anfrage_betrag=body.anfrage_betrag,
        anfrage_foerderarten=body.anfrage_foerderarten,
        anfrage_datum=body.anfrage_datum,
        stammdaten=stammdaten,
        adressat=body.adressat,
        beraterin_name=beraterin[0] if beraterin else None,
        beraterin_email=beraterin[1] if beraterin else None,
    )

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="eignungspruefung.pdf"'},
    )


def _organisation_als_dict(org: Organisation | None) -> dict:
    if org is None:
        return {"name": "Unbekannt", "rechtsform": "–", "region": "–", "themenfelder": [], "zielgruppen": [], "kurzbeschreibung": None}
    return {
        "id": str(org.id),
        "name": org.name,
        "rechtsform": org.rechtsform,
        "region": org.region,
        "themenfelder": org.themenfelder or [],
        "zielgruppen": org.zielgruppen or [],
        "kurzbeschreibung": org.kurzbeschreibung,
    }


def _programm_als_dict(p: Foerderprogramm) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "foerdergeber": p.foerdergeber,
        "beschreibung": p.beschreibung,
        "foerderarten": p.foerderarten or [],
        "themenfelder": p.themenfelder or [],
        "zielgruppen": p.zielgruppen or [],
        "region": p.region or [],
        # A-10: betrag_min, quellen_url und begleitdokumente fehlten hier ganz; frist und
        # betrag_max kamen bis hierher und wurden erst im Prompt-Text fallen gelassen.
        "betrag_min": float(p.betrag_min) if p.betrag_min else None,
        "betrag_max": float(p.betrag_max) if p.betrag_max else None,
        "frist": p.frist.isoformat() if p.frist else None,
        "quellen_url": p.quellen_url,
        "begleitdokumente": p.begleitdokumente or {},
        # E-14 Maßnahme 4: Text der Originalseite als Fallback für die Förderbedingungen
        "seitentext": p.seitentext,
    }


def _vorhaben_als_dict(anfrage: Anfrage) -> dict:
    """Was der Verein vorhat (A-08) — bis 2026-09-16 erreichte davon nichts die Prüfung."""
    return {
        "anliegen": anfrage.anliegen_freitext,
        "projektidee": anfrage.projektidee_freitext,
        "gewuenschter_betrag": float(anfrage.gewuenschter_betrag) if anfrage.gewuenschter_betrag else None,
        "foerderart_wunsch": anfrage.foerderart_wunsch or [],
    }