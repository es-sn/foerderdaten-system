import asyncio
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.schemas.ki_herkunft import merge_ki_herkunft
from api.schemas.ki_suchprofil import SuchprofilAbleitenRequest, SuchprofilAbleitenResponse
from api.schemas.suchprofil import SuchprofilCreate, SuchprofilListResponse, SuchprofilRead, SuchprofilUpdate
from db.models import Anfrage, KiKostenLog, Organisation, Suchprofil, User
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten
from utils.taxonomie import THEMENFELDER_SET

_log = logging.getLogger(__name__)

router = APIRouter(prefix="/suchprofile", tags=["Suchprofile"])


@router.get("", response_model=SuchprofilListResponse)
async def list_suchprofile(
    anfrage_id: UUID | None = Query(None),
    organisations_id: UUID | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Suchprofil).order_by(Suchprofil.created_at.desc())
    if anfrage_id:
        query = query.where(Suchprofil.anfrage_id == anfrage_id)
    if organisations_id:
        query = query.where(Suchprofil.organisations_id == organisations_id)
    result = await db.execute(query.offset(skip).limit(limit))
    items = result.scalars().all()
    return SuchprofilListResponse(items=[SuchprofilRead.model_validate(p) for p in items])


@router.get("/{profil_id}", response_model=SuchprofilRead)
async def get_suchprofil(
    profil_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Suchprofil).where(Suchprofil.id == profil_id))
    profil = result.scalar_one_or_none()
    if profil is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suchprofil nicht gefunden")
    return SuchprofilRead.model_validate(profil)


@router.patch("/{profil_id}", response_model=SuchprofilRead)
async def update_suchprofil(
    profil_id: UUID,
    body: SuchprofilUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Suchprofil).where(Suchprofil.id == profil_id))
    profil = result.scalar_one_or_none()
    if profil is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suchprofil nicht gefunden")
    for field, value in body.model_dump(exclude_none=True, exclude={"ki_herkunft"}).items():
        setattr(profil, field, value)
    incoming_herkunft = (
        {k: v.model_dump() for k, v in body.ki_herkunft.items()} if body.ki_herkunft else None
    )
    profil.ki_herkunft = merge_ki_herkunft(profil.ki_herkunft, incoming_herkunft)
    await db.commit()
    await db.refresh(profil)
    return SuchprofilRead.model_validate(profil)


@router.post("", response_model=SuchprofilRead, status_code=status.HTTP_201_CREATED)
async def create_suchprofil(
    body: SuchprofilCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    data = body.model_dump(exclude={"ki_herkunft"})
    data["ki_herkunft"] = (
        {k: v.model_dump() for k, v in body.ki_herkunft.items()} if body.ki_herkunft else None
    )
    profil = Suchprofil(**data)
    db.add(profil)
    await db.commit()
    await db.refresh(profil)
    return SuchprofilRead.model_validate(profil)


@router.delete("/{profil_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_suchprofil(
    profil_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Suchprofil).where(Suchprofil.id == profil_id))
    profil = result.scalar_one_or_none()
    if profil is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suchprofil nicht gefunden")
    await db.delete(profil)
    await db.commit()


def _vorqualifizierte_themenfelder(ki_einschaetzung: dict | None) -> list[str]:
    # B-31: ki_einschaetzung ist ungeprüftes LLM-JSON — nur kanonische Werte weiterreichen.
    roh = (ki_einschaetzung or {}).get("themenfelder")
    if not isinstance(roh, list):
        return []
    return [t for t in roh if isinstance(t, str) and t in THEMENFELDER_SET]


@router.post("/ableiten", response_model=SuchprofilAbleitenResponse)
async def leite_suchprofil_ab(
    body: SuchprofilAbleitenRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Leitet Suchprofil-Felder via KI aus Anfrage + Organisationsprofil ab (US-3.2).

    Gibt einen Entwurf zurück — speichert nichts. Das Frontend zeigt ihn vor,
    die Beraterin kann anpassen und dann manuell POST /suchprofile aufrufen.
    """
    from api.ki_suchprofil import leite_suchprofil_ab as _leite_ab

    anfrage_result = await db.execute(select(Anfrage).where(Anfrage.id == body.anfrage_id))
    anfrage = anfrage_result.scalar_one_or_none()
    if anfrage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anfrage nicht gefunden")

    org: Organisation | None = None
    if anfrage.organisations_id:
        org_result = await db.execute(select(Organisation).where(Organisation.id == anfrage.organisations_id))
        org = org_result.scalar_one_or_none()

    anfrage_dict = {
        "anliegen_freitext": anfrage.anliegen_freitext,
        "projektidee_freitext": anfrage.projektidee_freitext,
        "projektidee": anfrage.projektidee,
        "gewuenschter_betrag": float(anfrage.gewuenschter_betrag) if anfrage.gewuenschter_betrag else None,
        "foerderart_wunsch": list(anfrage.foerderart_wunsch) if anfrage.foerderart_wunsch else [],
        "vorqualifizierung_themenfelder": _vorqualifizierte_themenfelder(anfrage.ki_einschaetzung),
    }
    org_dict: dict | None = None
    if org:
        org_dict = {
            "name": org.name,
            "rechtsform": org.rechtsform,
            "region": org.region,
            "themenfelder": list(org.themenfelder),
            "zielgruppen": list(org.zielgruppen) if org.zielgruppen else [],
            "kurzbeschreibung": org.kurzbeschreibung,
        }

    ergebnis, gesamt_konfidenz, in_tok, out_tok, ki_quelle = await asyncio.to_thread(
        _leite_ab, anfrage_dict, org_dict
    )

    # Vor der Fehlerbehandlung: auch ein Claude-Aufruf ohne verwertbare Antwort hat gekostet
    if in_tok is not None and out_tok is not None:
        kosten = _berechne_kosten(in_tok, out_tok)
        db.add(KiKostenLog(
            aufruf_typ="suchprofil_ableiten",
            modell=_CLAUDE_MODELL,
            input_tokens=in_tok,
            output_tokens=out_tok,
            kosten_usd=kosten,
            anfrage_id=anfrage.id,
        ))
        await db.commit()

    if ergebnis is None:
        _log.warning("Suchprofil-Ableitung komplett fehlgeschlagen für Anfrage %s", body.anfrage_id)
        return SuchprofilAbleitenResponse(
            antragsteller_typ=anfrage.antragsteller_typ,
            themenfelder={"wert": [], "konfidenz": 0.0},
            foerderarten={"wert": [], "konfidenz": 0.0},
            region={"wert": None, "konfidenz": 0.0},
            betrag_min={"wert": None, "konfidenz": 0.0},
            betrag_max={"wert": None, "konfidenz": 0.0},
            projektphase={"wert": None, "konfidenz": 0.0},
            freitext_beschreibung={"wert": None, "konfidenz": 0.0},
            gesamt_konfidenz=0.0,
            fehler="KI-Ableitung fehlgeschlagen. Bitte Felder manuell ausfüllen.",
        )

    return SuchprofilAbleitenResponse(
        **ergebnis,
        antragsteller_typ=anfrage.antragsteller_typ,
        gesamt_konfidenz=gesamt_konfidenz,
        ki_quelle=ki_quelle,
    )