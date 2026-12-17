from pydantic import BaseModel, Field


class ProjektideeSchaerfenRequest(BaseModel):
    freitext: str = Field(..., min_length=10, max_length=2000)


class ProjektideeSchaerfenResponse(BaseModel):
    projekttitel: str | None
    kurzbeschreibung: str | None
    zielgruppe: str | None
    massnahmen: list[str]
    wirkung: str | None
    laufzeit_monate: float | None
    budget_schaetzung: float | None
    hinweis_foerderarten: list[str]
    fehler: str | None = None
