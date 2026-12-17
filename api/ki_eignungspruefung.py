"""KI-Eignungsprüfung: Prüft Förderprogramme für eine Organisation und ihr Vorhaben (AP-12, US-1.4).

Claude Sonnet urteilt auf **zwei getrennten Achsen** (A-08):

- `ampel` — Berechtigung: Rechtsform, Region, Zielgruppe gegen die Ausschlusskriterien.
- `passung` — Eignung fürs Vorhaben: Thema, Förderart, Betragsrahmen, Frist gegen das, was der
  Verein tatsächlich vorhat.

Dazu das Flag `datenluecke` (A-13): Die Angaben tragen kein Urteil, die Beraterin muss an der
Quelle nachprüfen. Sonst landete eine bloße Datenlücke als „wahrscheinlich berechtigt" im Bericht.

Sie werden **nie** zu einem Wert verrechnet. Ein Programm, das der Verein beantragen darf, das
aber nicht zum Vorhaben passt, verlangt ein anderes Beratungsgespräch als eines, bei dem er nicht
antragsberechtigt ist.

Der Programmblock im Prompt führt Frist, Betragsrahmen, Quelle und das Verfahrenswissen aus
`begleitdokumente` (A-10) — es stand vorher in der Datenbank, erreichte den Prompt aber nicht.
Kein lokales Modell — Präzision und Begründungsqualität haben Vorrang (Ergebnis geht an Beraterinnen).
"""
import logging
from datetime import date
from typing import Literal

from pydantic import BaseModel

from api.config import settings
from api.schemas.eignungspruefung import ProgrammEignung
from utils.claude_aufruf import KleinEnum, frage
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext

_log = logging.getLogger(__name__)

# Claude braucht pro Programm rund 650 Tokens (zwei Begründungen + Ausschlusskriterien; vor der
# zweiten Achse aus A-08 waren es 400), dazu seit A-13 bis zu einen Satz Datenlücken-Hinweis.
# Ein zu knappes Limit schneidet das JSON-Array mitten im String ab und macht es unparsebar —
# der Fall ist in A-09 belegt. Abgerechnet wird nur die tatsächliche Ausgabe.
# 16000 ist die Obergrenze für nicht-gestreamte Aufrufe (darüber drohen HTTP-Timeouts);
# bei den maximal 20 Programmen aus dem Request bleiben 512 + 15000 sicher darunter.
_TOKENS_GRUNDBEDARF = 512
_TOKENS_JE_PROGRAMM = 750
_TOKENS_MAX = 16000

# A-10: Verfahrenswissen aus `begleitdokumente`. Gekappt, weil einzelne Einträge sehr lang sind
# und der Prompt sonst je Programm mehr Rohtext als Substanz trägt.
_BEGLEIT_FELDER = ("teilnahmevoraussetzungen", "bewerbungsprozess", "ki_anmerkung")
_BEGLEIT_MAX_ZEICHEN = 400
_FRIST_VORLAUF_TAGE = 30  # Warnschwelle, teilt die Regel mit B-14

# E-14 Maßnahme 4 (Befund 28): Die Prüfung urteilt über Ausschlussgründe, und die stehen auf der
# Seite des Fördergebers, nicht im Teaser. Darum zusätzlich der Seitentext der Originalseite;
# 5.000 Zeichen, bei 20 Programmen rund 8 Cent mehr je Prüfung.
# Die kuratierten Richtlinienabschnitte bleiben bewusst draußen (Entscheidung der Projektleitung 2026-10-20):
# Sie sind Claude-Entwürfe ohne fachliche Prüfung, Claude urteilte sonst über eigenen Text.
# Wieder aufnehmen, wenn das Fachteam sie geprüft hat (`geprueft_von`).
_DETAILTEXT_MAX_ZEICHEN = 5000
_MIN_SEITENTEXT = 200

# E-14 Schritt 2 (Befund 22): Ein Programm, das Claude auslässt, darf nicht still fehlen und nie
# einen Standardwert bekommen. Bis 2026-10-20 stand dann „wahrscheinlich berechtigt" im Bericht,
# obwohl niemand geurteilt hatte.
_NICHT_GEPRUEFT = "nicht_geprueft"
_NICHT_GEPRUEFT_TEXT = (
    "Die KI hat dieses Programm nicht bewertet. Bitte die Prüfung wiederholen oder an der Quelle beurteilen."
)


class _Bewertung(BaseModel):
    programm_id: str
    ampel: KleinEnum[Literal["berechtigt", "wahrscheinlich_berechtigt", "nicht_berechtigt"]]
    begruendung: str
    ausschluss_kriterien: list[str]
    passung: KleinEnum[Literal["passt", "teilweise", "passt_nicht"]]
    passung_begruendung: str
    datenluecke: bool
    datenluecke_hinweis: str | None


class _EignungsAntwort(BaseModel):
    bewertungen: list[_Bewertung]


class EignungspruefungFehler(RuntimeError):
    """Eignungsprüfung nicht durchführbar — Meldungstext ist für die Beraterin bestimmt."""

    def __init__(self, meldung: str, input_tok: int | None = None, output_tok: int | None = None) -> None:
        super().__init__(meldung)
        # Hat Claude geantwortet, ist der Aufruf abgerechnet — der Router loggt ihn trotzdem (C-20)
        self.input_tok = input_tok
        self.output_tok = output_tok


_SYSTEM_PROMPT = (
    "Du bist ein Experte für deutsche Förderprogramme. Du beurteilst zwei Fragen getrennt: "
    "ob eine gemeinwohlorientierte Organisation bei einem Programm grundsätzlich antragsberechtigt "
    "ist, und ob das Programm zu ihrem konkreten Vorhaben passt. "
    "Urteile ausschließlich anhand der genannten Angaben — nie spekulieren, nie Wissen ergänzen, "
    "das nicht im Text steht. Fehlt eine Angabe, sage das statt zu raten. "
    + FREMDTEXT_HINWEIS
)

# E-20 (Review Befund 42): Organisation und Vorhaben stammen oft aus Website oder Unterlagen des
# Vereins — sie stehen darum wie die Programme in einem Fremdtext-Block.
_ANFRAGE_TEMPLATE = """\
Organisation:
- Name: {org_name}
- Rechtsform: {rechtsform}
- Region: {region}
- Themenfelder: {themenfelder}
- Zielgruppen: {zielgruppen}
- Kurzbeschreibung: {kurzbeschreibung}

Vorhaben:
{vorhaben_text}"""

_USER_PROMPT_TEMPLATE = """\
{anfrage_text}

Heutiges Datum: {heute}

Prüfe diese Förderprogramme:

{programme_text}

Beurteile jedes Programm auf ZWEI getrennten Achsen.

1. ampel — darf diese Organisation hier beantragen?
   "berechtigt" wenn keine Ausschlussgründe erkennbar
   "wahrscheinlich_berechtigt" wenn die Angaben für eine Berechtigung sprechen, aber ein
     konkreter Punkt unklar bleibt — nicht, weil die Angaben insgesamt fehlen (dafür datenluecke)
   "nicht_berechtigt" wenn explizite Ausschlusskriterien greifen
   Pflichtprüfungen:
   - Steht unter "Verfahren", dass nicht selbst beantragt werden kann (z.B. Nominierung oder
     Vorschlag durch Dritte), ist das ein Ausschlussgrund.
   - Ist die Frist bereits verstrichen, ist das ein Ausschlussgrund.

2. passung — taugt dieses Programm für DIESES Vorhaben?
   "passt" wenn Thema, Förderart und Betragsrahmen zum Vorhaben passen
   "teilweise" wenn es nur einen Teil des Vorhabens abdeckt oder Wesentliches offen bleibt
   "passt_nicht" wenn das Programm etwas anderes fördert als das Vorhaben braucht
   Pflichtprüfungen — sie haben VORRANG vor der thematischen Beurteilung:
   - Liegt der Mindest-Förderbetrag ÜBER dem gewünschten Betrag, ist passung IMMER "passt_nicht",
     auch wenn das Thema gut passt. Nenne beide Zahlen in der Begründung. Der Verein kann den
     Mindestbetrag nicht unterschreiten; ein thematisch passendes Programm nützt ihm dann nichts.
   - Läuft die Frist in weniger als {vorlauf} Tagen ab, weise in der Begründung darauf hin.
   - Ist kein Vorhaben angegeben, setze passung auf "teilweise" und schreibe als Begründung,
     dass ohne Vorhaben keine Passung beurteilbar ist.
   - Ist das Programm ein Preis, eine Auszeichnung oder ein Wettbewerb, der bereits geleistetes
     Engagement würdigt, und soll das Vorhaben erst noch umgesetzt werden, ist passung höchstens
     "teilweise". Beginne die Begründung mit "Preis für bestehendes Engagement, finanziert das
     Vorhaben nicht." Das gilt auch, wenn Preisgelder als Förderart gewünscht sind. Geht es im
     Vorhaben selbst um eine Würdigung oder die Bewerbung um einen Preis, gilt diese Regel nicht.
   - Prüfe die Zielgruppe des Programms gegen die Menschen, die das Vorhaben erreicht — nicht
     gegen die Zielgruppen der Organisation insgesamt.

3. datenluecke — reichen die Programmangaben für ein Urteil?
   true, wenn Beschreibung, Zielgruppen und Verfahren zu dünn sind, um Berechtigung oder Passung
   zu beurteilen — typisch: Die Beschreibung stellt nur die Institution vor und nennt weder
   Förderbedingungen noch Antragsweg. Eine fehlende Frist oder ein fehlender Betrag allein ist
   keine Datenlücke. Bei true nenne in datenluecke_hinweis in einem Satz, was fehlt und dass es an
   der Quelle nachzuprüfen ist; ampel und passung gibst du trotzdem nach bestem Stand an.

Verrechne die Achsen NICHT miteinander. Ein Programm kann "berechtigt" und zugleich
"passt_nicht" sein — genau diese Unterscheidung ist der Zweck.

Alle Begründungen: 1-2 Sätze, sachlich, auf Deutsch, für eine Beraterin verständlich.

Gib unter "bewertungen" für JEDES der {anzahl} Programme genau eine Bewertung zurück, in der
Reihenfolge oben, mit seiner ID als programm_id. begruendung erklärt die ampel,
ausschluss_kriterien nennt die greifenden Ausschlussgründe (leer, wenn keine),
datenluecke_hinweis ist null, wenn datenluecke false ist.\
"""


def _euro(betrag: float | None) -> str | None:
    return f"{betrag:,.0f} EUR".replace(",", ".") if betrag else None


def _betrag_text(p: dict) -> str:
    """Nur der Mindestbetrag entscheidet über einen Ausschluss — er steht deshalb zuerst."""
    min_, max_ = _euro(p.get("betrag_min")), _euro(p.get("betrag_max"))
    if min_ and max_:
        return f"{min_} bis {max_}"
    if min_:
        return f"mindestens {min_}"
    if max_:
        return f"bis {max_}"
    return "nicht angegeben"


def _verfahren_text(p: dict) -> str:
    """Verfahrens- und Zulassungswissen aus `begleitdokumente` (A-10).

    Hier steht, was kein anderes Feld trägt — etwa dass ein Preis nur über eine Nominierung
    durch Dritte erreichbar ist. Ohne diese Zeile urteilt das Modell an der Realität vorbei.
    """
    begleit = p.get("begleitdokumente") or {}
    teile = [
        f"{feld}: {str(begleit[feld])[:_BEGLEIT_MAX_ZEICHEN]}"
        for feld in _BEGLEIT_FELDER
        if begleit.get(feld)
    ]
    return " | ".join(teile) if teile else "nicht angegeben"


def _frist_text(p: dict) -> str:
    frist = p.get("frist")
    if not frist:
        return "keine Frist angegeben"
    try:
        tage = (date.fromisoformat(frist) - date.today()).days
    except (TypeError, ValueError):
        return str(frist)
    if tage < 0:
        return f"{frist} (VERSTRICHEN seit {abs(tage)} Tagen)"
    return f"{frist} (noch {tage} Tage)"


def bester_detailtext(p: dict) -> tuple[str, str] | None:
    """(Herkunft, Text) mit den Förderbedingungen eines Programms, oder None (nur Teaser vorhanden)."""
    seitentext = (p.get("seitentext") or "").strip()
    if len(seitentext) >= _MIN_SEITENTEXT:
        return "Originalseite", seitentext[:_DETAILTEXT_MAX_ZEICHEN]
    return None


def _format_programme(programme: list[dict]) -> str:
    teile = []
    for i, p in enumerate(programme, 1):
        region = ", ".join(p.get("region") or []) or "nicht angegeben"
        zielgruppen = ", ".join(p.get("zielgruppen") or []) or "nicht angegeben"
        foerderarten = ", ".join(p.get("foerderarten") or []) or "nicht angegeben"
        themenfelder = ", ".join(p.get("themenfelder") or []) or "nicht angegeben"
        detail = bester_detailtext(p)
        detail_zeile = f"\n   Förderbedingungen ({detail[0]}):\n{detail[1]}" if detail else ""
        teile.append(
            f"{i}. {p['name']} (ID: {p['id']})\n"
            f"   Fördergeber: {p.get('foerdergeber', '–')}\n"
            f"   Förderarten: {foerderarten}\n"
            f"   Themenfelder: {themenfelder}\n"
            f"   Region: {region}\n"
            f"   Zielgruppen: {zielgruppen}\n"
            f"   Frist: {_frist_text(p)}\n"
            f"   Förderbetrag: {_betrag_text(p)}\n"
            f"   Verfahren: {_verfahren_text(p)}\n"
            f"   Quelle: {p.get('quellen_url') or 'nicht angegeben'}\n"
            f"   Beschreibung: {(p.get('beschreibung') or '')[:400]}"
            f"{detail_zeile}"
        )
    return "\n\n".join(teile)


def _format_vorhaben(vorhaben: dict | None) -> str:
    """Das, was der Verein tatsächlich vorhat (A-08).

    Bis 2026-09-16 erreichte davon nichts den Prompt — die Ampel beantwortete deshalb nur
    „darf der Verein hier beantragen", nie „passt das zum Vorhaben".
    """
    if not vorhaben:
        return "- nicht angegeben"
    zeilen = []
    if vorhaben.get("anliegen"):
        zeilen.append(f"- Anliegen: {vorhaben['anliegen'][:1500]}")
    if vorhaben.get("projektidee"):
        # F-08: die geschärfte Idee ist meist 2.000–3.500 Zeichen; 1.500 schnitten Zielgruppe und Maßnahmen ab
        zeilen.append(f"- Projektidee: {vorhaben['projektidee'][:4000]}")
    betrag = _euro(vorhaben.get("gewuenschter_betrag"))
    zeilen.append(f"- Gewünschter Betrag: {betrag}" if betrag else "- Gewünschter Betrag: nicht angegeben")
    if vorhaben.get("foerderart_wunsch"):
        zeilen.append(f"- Gewünschte Förderart: {', '.join(vorhaben['foerderart_wunsch'])}")
    return "\n".join(zeilen) if zeilen else "- nicht angegeben"


def pruefe_eignung(
    organisation: dict,
    programme: list[dict],
    vorhaben: dict | None = None,
) -> tuple[list[ProgrammEignung], int, int]:
    """Prüft Eignung via Claude Sonnet. Rückgabe: (ergebnisse, input_tokens, output_tokens).

    Wirft `EignungspruefungFehler` mit einer Klartext-Begründung, wenn die Prüfung scheitert.
    """
    api_key = settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — Eignungsprüfung nicht möglich")
        raise EignungspruefungFehler("CLAUDE_API_KEY ist nicht gesetzt")

    # C-16: Name, Beschreibung und Verfahren stammen aus dem Crawl — der ganze Block ist Fremdtext.
    programme_text = fremdtext(_format_programme(programme))
    anfrage_text = fremdtext(_ANFRAGE_TEMPLATE.format(
        org_name=organisation.get("name", "–"),
        rechtsform=organisation.get("rechtsform", "–"),
        region=organisation.get("region", "–"),
        themenfelder=", ".join(organisation.get("themenfelder") or []) or "–",
        zielgruppen=", ".join(organisation.get("zielgruppen") or []) or "–",
        kurzbeschreibung=(organisation.get("kurzbeschreibung") or "–")[:500],
        vorhaben_text=_format_vorhaben(vorhaben),
    ))
    prompt = _USER_PROMPT_TEMPLATE.format(
        anfrage_text=anfrage_text,
        heute=date.today().isoformat(),
        vorlauf=_FRIST_VORLAUF_TAGE,
        programme_text=programme_text,
        anzahl=len(programme),
    )

    max_tokens = min(_TOKENS_GRUNDBEDARF + _TOKENS_JE_PROGRAMM * len(programme), _TOKENS_MAX)

    try:
        antwort = frage(
            _EignungsAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=max_tokens
        )
    except Exception as exc:
        _log.warning("Eignungsprüfung Claude-Aufruf fehlgeschlagen: %s", exc)
        raise EignungspruefungFehler(f"Claude-Aufruf fehlgeschlagen ({exc})") from exc

    in_tok, out_tok = antwort.input_tokens, antwort.output_tokens
    if antwort.stop_reason == "max_tokens":
        _log.warning(
            "Eignungsprüfung abgeschnitten: %d Programme, max_tokens=%d ausgeschöpft",
            len(programme), max_tokens,
        )
        raise EignungspruefungFehler(
            f"Die Antwort für {len(programme)} Programme wurde abgeschnitten. "
            "Bitte weniger Programme auf einmal prüfen.",
            in_tok, out_tok,
        )
    if antwort.daten is None:
        raise EignungspruefungFehler(
            "Claude hat keine auswertbare Antwort geliefert", in_tok, out_tok
        )

    ergebnisse = ordne_bewertungen(programme, antwort.daten.bewertungen)
    return wende_feste_regeln_an(programme, vorhaben, ergebnisse), in_tok, out_tok


def wende_feste_regeln_an(
    programme: list[dict], vorhaben: dict | None, ergebnisse: list[ProgrammEignung], heute: date | None = None
) -> list[ProgrammEignung]:
    """Regeln, die der Code sicher kennt, entscheidet der Code — nicht Claude (Review Befund 21).

    - Frist verstrichen → ampel „nicht_berechtigt“
    - Mindestbetrag über dem Wunschbetrag → passung „passt_nicht“

    Claude bekommt dieselben Regeln weiter im Prompt und begründet den Rest. Weicht sein Urteil ab,
    gilt die Regel. Muster wie `_vorentscheidung` im Vorfilter.
    """
    heute = heute or date.today()
    wunsch = (vorhaben or {}).get("gewuenschter_betrag")
    je_id = {str(p["id"]): p for p in programme}
    for e in ergebnisse:
        p = je_id.get(str(e.programm_id), {})
        frist = _als_datum(p.get("frist"))
        if frist and frist < heute and e.ampel != "nicht_berechtigt":
            # C-26: Bei jährlichen Stichtagen steht teils noch die alte Frist im Bestand
            grund = (f"Frist laut Datenbank am {frist.strftime('%d.%m.%Y')} abgelaufen – bei "
                     "wiederkehrenden Stichtagen den nächsten Termin an der Quelle prüfen.")
            e.ampel = "nicht_berechtigt"
            e.ausschluss_kriterien = [grund, *e.ausschluss_kriterien]
            e.begruendung = grund if e.begruendung == _NICHT_GEPRUEFT_TEXT else f"{grund} {e.begruendung}"
        mindest = p.get("betrag_min")
        if wunsch and mindest and float(mindest) > float(wunsch) and e.passung != "passt_nicht":
            e.passung = "passt_nicht"
            e.passung_begruendung = (
                f"Der Mindest-Förderbetrag von {_euro(float(mindest))} liegt über dem gewünschten Betrag "
                f"von {_euro(float(wunsch))}."
            )
    return ergebnisse


def _als_datum(wert: object) -> date | None:
    if isinstance(wert, date):
        return wert
    try:
        return date.fromisoformat(str(wert)) if wert else None
    except ValueError:
        return None


def ordne_bewertungen(programme: list[dict], bewertungen: list[_Bewertung]) -> list[ProgrammEignung]:
    """Ein Ergebnis je angefragtem Programm, in der Reihenfolge der Anfrage (Befund 22).

    Fehlt ein Programm in der Antwort, steht es als „nicht geprüft" im Bericht. Zusätzliche oder
    doppelte IDs werden verworfen: Das Urteil gehört zu einem Programm, das angefragt wurde.
    """
    je_id: dict[str, _Bewertung] = {}
    for b in bewertungen:
        if b.programm_id in je_id:
            _log.warning("Eignungsprüfung: Programm %s doppelt bewertet, erste Bewertung gilt", b.programm_id)
            continue
        je_id[b.programm_id] = b
    angefragt = {str(p["id"]) for p in programme}
    fremd = set(je_id) - angefragt
    if fremd:
        _log.warning("Eignungsprüfung: %d Bewertung(en) zu nicht angefragten IDs verworfen", len(fremd))

    ergebnisse: list[ProgrammEignung] = []
    for p in programme:
        pid = str(p["id"])
        b = je_id.get(pid)
        if b is None:
            _log.warning("Eignungsprüfung: Programm %s (%s) nicht bewertet", pid, p["name"])
            ergebnisse.append(ProgrammEignung(
                programm_id=pid, programm_name=p["name"], ampel=_NICHT_GEPRUEFT,
                begruendung=_NICHT_GEPRUEFT_TEXT, ausschluss_kriterien=[],
            ))
            continue
        ergebnisse.append(ProgrammEignung(
            programm_id=pid,
            programm_name=p["name"],
            ampel=b.ampel,
            begruendung=b.begruendung,
            ausschluss_kriterien=[k for k in b.ausschluss_kriterien if k.strip()],
            passung=b.passung,
            passung_begruendung=b.passung_begruendung or None,
            datenluecke=b.datenluecke,
            datenluecke_hinweis=(b.datenluecke_hinweis or None) if b.datenluecke else None,
        ))
    return ergebnisse