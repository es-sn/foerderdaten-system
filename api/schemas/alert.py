"""Pydantic-Schemas für die Alert-Engine (AP-08)."""
from uuid import UUID

from pydantic import BaseModel


class AlertLaufResponse(BaseModel):
    suchprofile_gesamt: int
    suchprofile_mit_treffern: int
    beraterinnen_benachrichtigt: int
    mails_gesendet: int
    fehler: list[str]