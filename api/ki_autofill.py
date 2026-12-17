"""KI Auto-Fill für Organisationsprofil (AP-13, US-2.2).

Crawlt eine Website mit httpx + BeautifulSoup4, extrahiert mit Claude Sonnet die Profil-Felder.
Halluzinations-Schutz: fehlende Felder bleiben null — niemals raten.

Keine Konfidenz je Feld (A-16): Die Zahl war eine Selbsteinschätzung des Modells, nicht kalibriert,
und widersprach der Projektregel „keine KI-Selbstbewertung“ (Review Befund 24). Die Antwort trägt
`konfidenz: None`, das Frontend zeigt „KI-Vorschlag“ — wie bei der Suchprofil-Ableitung seit B-28.
"""
import logging
import re

import httpx
from pydantic import BaseModel

from api.config import settings
from utils.claude_aufruf import frage
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext, injection_verdacht
from utils.seitentext import sichtbare_suppe
from utils.taxonomie import REGIONEN_PROMPT, REGIONEN_SET, THEMENFELDER_PROMPT, THEMENFELDER_SET

_log = logging.getLogger(__name__)

_VALIDE_RECHTSFORMEN = {"e_v", "ggmbh", "gug", "stiftung", "informell", "sonstige"}
_VALIDE_BUNDESLAENDER = REGIONEN_SET  # geteilte Taxonomie statt lokaler Duplikate (inkl. "bundesweit")
_VALIDE_THEMENFELDER = THEMENFELDER_SET  # geteilte Taxonomie statt lokaler Duplikate (Fix B)
_VALIDE_ZIELGRUPPEN = {
    "Kinder", "Jugendliche", "Junge Erwachsene", "Erwachsene", "Senioren",
    "Familien", "Menschen mit Behinderung", "Geflüchtete", "Benachteiligte", "Alle Altersgruppen",
}

_SYSTEM_PROMPT = (
    "Du bist ein Assistent der Organisationsdaten aus Webseiten-Inhalten extrahiert. "
    "Extrahiere NUR Informationen, die explizit im Text stehen. "
    "Fehlende oder unsichere Informationen: null bzw. leere Liste — niemals raten oder halluzinieren. "
    + FREMDTEXT_HINWEIS
)


class _ProfilAntwort(BaseModel):
    name: str | None
    rechtsform: str | None
    region: str | None
    themenfelder: list[str]
    zielgruppen: list[str]
    kurzbeschreibung: str | None
    website: str | None
    gruendungsjahr: int | None

_USER_PROMPT_TEMPLATE = """\
Extrahiere aus dem folgenden Webseiten-Inhalt die Profildaten einer Organisation.

URL: {url}
Inhalt:
{text}

Extrahiere diese Felder:
- name: Offizieller Name der Organisation (string oder null)
- rechtsform: Genau eines von: e_v, ggmbh, gug, stiftung, informell, sonstige (oder null)
  Mapping: "e.V." oder "eingetragener Verein" → "e_v", "gGmbH" → "ggmbh", "gUG" → "gug",
           "Stiftung" → "stiftung", informelle Gruppe → "informell", sonst → "sonstige"
- region: Genau eines von: {regionen_liste} (oder null)
- themenfelder: Liste ausschließlich aus: {themenfelder_liste} (oder leere Liste)
- zielgruppen: Liste ausschließlich aus: Kinder, Jugendliche, Junge Erwachsene, Erwachsene, Senioren,
  Familien, Menschen mit Behinderung, Geflüchtete, Benachteiligte, Alle Altersgruppen (oder leere Liste)
- kurzbeschreibung: Kurze Beschreibung der Organisation, max. 500 Zeichen (string oder null)
- website: URL der Organisation (string oder null)
- gruendungsjahr: Gründungsjahr als Ganzzahl zwischen 1800 und 2025 (integer oder null)

Antworte mit diesem JSON-Objekt:
{{
  "name": null,
  "rechtsform": null,
  "region": null,
  "themenfelder": [],
  "zielgruppen": [],
  "kurzbeschreibung": null,
  "website": null,
  "gruendungsjahr": null
}}\
"""


def crawle_url(url: str) -> str | None:
    """Crawlt URL und gibt bereinigten Text zurück (max 8.000 Zeichen)."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; FoerderBot/1.0; +https://github.com/es-sn/foerderdaten-system)"}
    try:
        with httpx.Client(timeout=15.0, follow_redirects=True, headers=headers) as client:
            response = client.get(url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        _log.warning("Autofill Crawl-Fehler [%s]: %s", url, exc)
        return None

    soup = sichtbare_suppe(response.text)

    title = soup.title.get_text(strip=True) if soup.title else ""

    meta_desc = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        meta_desc = str(meta["content"])

    body_text = soup.get_text(separator=" ", strip=True)
    body_text = re.sub(r"\s+", " ", body_text).strip()

    teile = []
    if title:
        teile.append(f"Titel: {title}")
    if meta_desc:
        teile.append(f"Beschreibung: {meta_desc}")
    teile.append(body_text)

    volltext = "\n".join(teile)[:8000]
    fund = injection_verdacht(volltext)
    if fund:
        _log.warning("Verdacht auf Prompt Injection auf %s: „%s\"", url, fund)
    return volltext


def extrahiere_profil(text: str, url: str) -> tuple[dict | None, int | None, int | None]:
    """Ruft Claude Sonnet auf und extrahiert die Profil-Felder.

    Rückgabe: (ergebnis_dict, input_tokens, output_tokens)
    """
    api_key = settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — Autofill nicht möglich")
        return None, None, None

    prompt = _USER_PROMPT_TEMPLATE.format(
        url=url, text=fremdtext(text), themenfelder_liste=THEMENFELDER_PROMPT, regionen_liste=REGIONEN_PROMPT
    )
    try:
        antwort = frage(_ProfilAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=1024)
    except Exception as exc:
        _log.warning("Autofill Claude-Fehler: %s", exc)
        return None, None, None

    # Token auch bei unbrauchbarer Antwort zurückgeben: der Aufruf hat gekostet (C-20)
    if antwort.daten is None:
        return None, antwort.input_tokens, antwort.output_tokens
    return _normalisiere(antwort.daten.model_dump(), url), antwort.input_tokens, antwort.output_tokens


def _normalisiere(parsed: dict, url: str) -> dict:
    """Validiert Claude-Output — ungültige Werte werden auf null/leer gesetzt.

    Rückgabe je Feld `{"wert", "konfidenz": None}` — die Form erwartet das Frontend.
    """

    def feld(wert: object) -> dict:
        return {"wert": wert, "konfidenz": None}

    def sicher_str(key: str, valide: set | None = None) -> str | None:
        wert = parsed.get(key)
        if not isinstance(wert, str) or not wert.strip():
            return None
        if valide and wert not in valide:
            return None
        return wert.strip()

    def sicher_liste(key: str, valide: set) -> list[str]:
        return [x for x in (parsed.get(key) or []) if isinstance(x, str) and x in valide]

    try:
        gj_int = int(parsed["gruendungsjahr"]) if parsed.get("gruendungsjahr") is not None else None
        if gj_int is not None and not (1800 <= gj_int <= 2025):
            gj_int = None
    except (ValueError, TypeError):
        gj_int = None

    kurzbeschr = sicher_str("kurzbeschreibung")
    if kurzbeschr and len(kurzbeschr) > 1000:
        kurzbeschr = kurzbeschr[:1000]

    return {
        "name": feld(sicher_str("name")),
        "rechtsform": feld(sicher_str("rechtsform", _VALIDE_RECHTSFORMEN)),
        "region": feld(sicher_str("region", _VALIDE_BUNDESLAENDER)),
        "themenfelder": feld(sicher_liste("themenfelder", _VALIDE_THEMENFELDER)),
        "zielgruppen": feld(sicher_liste("zielgruppen", _VALIDE_ZIELGRUPPEN)),
        "kurzbeschreibung": feld(kurzbeschr),
        # Fallback auf die gecrawlte URL — sie ist nachweislich erreichbar
        "website": feld(sicher_str("website") or url),
        "gruendungsjahr": feld(gj_int),
    }