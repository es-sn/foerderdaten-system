"""Gemeinsame Konstanten und Hilfsfunktion für Claude-API-Kosten-Logging.

Alle Stellen die KiKostenLog schreiben importieren von hier —
Preis- oder Modell-Änderungen müssen nur an einem Ort gepflegt werden.

aufruf_typ-Werte und FK-Zuordnung:
  'fallback_extraktion'    → foerderprogramm_id
  'reranking'              → suchprofil_id
  'vorqualifizierung'      → anfrage_id
  'eignungspruefung'       → anfrage_id
  'orga_autofill'          → organisations_id (null bei Neu-Anlage)
  'suchprofil_ableiten'    → anfrage_id (AP-14)
  'projektidee_schaerfen'  → kein FK (AP-14)
  'projektidee_strategie'  → kein FK (AP-14; seit 2026-11-18 ausgebaut, nur noch Altzeilen)
  'antrag_autofill'        → nur noch historisch; Antragsentwurf zurückgebaut (E-13)
"""
import logging
import uuid
from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict

# E-14 Schritt 2.4: Modell über `.env` umschaltbar (CLAUDE_MODELL). Der Rückweg ist eine Zeile.
# Sonnet 4.6 wird nicht vor dem 17.02.2027 abgeschaltet; danach fallen alle Claude-Aufrufe aus.
MODELL_SONNET_46 = "claude-sonnet-4-6"
MODELL_SONNET_55 = "claude-sonnet-5-5"

# Preise in $ je Token (Input, Output). Sonnet 5.5 zählt denselben Text in rund 30 % mehr Tokens.
_PREISE: dict[str, tuple[Decimal, Decimal]] = {
    MODELL_SONNET_46: (Decimal("0.000003"), Decimal("0.000015")),  # $3 / $15 je 1M Tokens
    MODELL_SONNET_55: (Decimal("0.000002"), Decimal("0.000010")),  # $2 / $10 je 1M Tokens
}


class _ClaudeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    claude_modell: str = MODELL_SONNET_46


CLAUDE_MODELL = _ClaudeSettings().claude_modell
if CLAUDE_MODELL not in _PREISE:
    raise ValueError(f"CLAUDE_MODELL={CLAUDE_MODELL!r} unbekannt; erlaubt: {', '.join(_PREISE)}")
PREIS_INPUT, PREIS_OUTPUT = _PREISE[CLAUDE_MODELL]

_log = logging.getLogger(__name__)


def berechne_kosten(input_tokens: int, output_tokens: int) -> float:
    return float(Decimal(input_tokens) * PREIS_INPUT + Decimal(output_tokens) * PREIS_OUTPUT)


def speichere_kosten_sync(
    aufruf_typ: str,
    input_tokens: int,
    output_tokens: int,
    foerderprogramm_id: uuid.UUID | None = None,
    suchprofil_id: uuid.UUID | None = None,
    anfrage_id: uuid.UUID | None = None,
    organisations_id: uuid.UUID | None = None,
) -> None:
    """Sync-Variante für ki_pipeline (verwendet SessionLocal)."""
    from db.models import KiKostenLog
    from db.session import SessionLocal

    kosten = berechne_kosten(input_tokens, output_tokens)
    with SessionLocal() as db:
        db.add(KiKostenLog(
            aufruf_typ=aufruf_typ,
            modell=CLAUDE_MODELL,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            kosten_usd=kosten,
            foerderprogramm_id=foerderprogramm_id,
            suchprofil_id=suchprofil_id,
            anfrage_id=anfrage_id,
            organisations_id=organisations_id,
        ))
        db.commit()
    _log.info(
        "Claude-Kosten [%s]: %d+%d Tokens | $%.4f",
        aufruf_typ, input_tokens, output_tokens, kosten,
    )