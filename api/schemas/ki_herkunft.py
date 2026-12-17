from pydantic import BaseModel

KI_FELDER_ORGANISATION = frozenset({
    "name", "rechtsform", "region", "themenfelder",
    "zielgruppen", "kurzbeschreibung", "website", "gruendungsjahr",
})
KI_FELDER_SUCHPROFIL = frozenset({
    "themenfelder", "foerderarten", "region",
    "betrag_min", "betrag_max", "projektphase", "freitext_beschreibung",
})
# E-03/AP-27: manuell gepflegte Förderprogramme — welche Felder der URL-Autofill befüllt.
KI_FELDER_FOERDERPROGRAMM = frozenset({
    "name", "foerdergeber", "beschreibung", "foerderarten",
    "themenfelder", "zielgruppen", "region", "betrag_max", "frist",
})


class KiHerkunftFeld(BaseModel):
    ki_ursprung: bool
    manuell_bearbeitet: bool
    ki_zeitpunkt: str | None = None
    konfidenz: float | None = None
    ki_quelle: str | None = None


def merge_ki_herkunft(existing: dict | None, incoming: dict | None) -> dict | None:
    """Merged ki_herkunft-Dicts — ki_ursprung=true ist unveränderlich."""
    if not incoming:
        return existing
    merged = dict(existing or {})
    for feld, eintrag in incoming.items():
        if not isinstance(eintrag, dict):
            continue
        if merged.get(feld, {}).get("ki_ursprung"):
            eintrag["ki_ursprung"] = True
        merged[feld] = eintrag
    return merged