"""4-stufiges Matching-System (AP-06).

Ablauf:
  Stufe 1 — Harter SQL-Filter (Region, Zielgruppe, Status, Frist, Betrag)
  Stufe 2 — Tag-Matching via Themenfeld-Deckung (nur Scoring, kein Ausschluss)
  Stufe 3 — Vektorsuche via Cosine-Similarity, Top-50 Kandidaten (Schwellwert 0.50)
  Stufe 4 — KI-Reranking mit Claude Sonnet, Top-20 → Ausgabe auf 20 begrenzt

Endgröße: 20 Treffer wenn KI aktiv, bis zu 50 wenn kein API-Key / KI-Fehler.
"""
import asyncio
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import httpx
import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import and_, any_, func, literal, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.config import settings
from api.matching import fortschritt
from db.models import Anfrage, Foerderprogramm, KiKostenLog, Organisation, Suchprofil
from utils.claude_aufruf import ClaudeAntwort, frage_async
from utils.claude_json import repariere_anfuehrungszeichen
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext
from utils.taxonomie import (
    ANTRAGSBERECHTIGTE,
    ANTRAGSTELLER_TYP_ZU_ANTRAGSBERECHTIGTE,
    RECHTSFORM_ZU_ANTRAGSBERECHTIGTE,
)

log = logging.getLogger(__name__)

# Welche `antragsstatus`-Werte Stufe 1 passieren dürfen (D-07/B-20).
# `unbekannt` heißt nicht „geschlossen", sondern „die Quelle nennt keine Frist" — bei
# 1.355 von 2.183 Programmen (62 %) der Normalfall. Sie auszuschließen macht Programme
# unerreichbar, die inhaltlich passen. `geschlossen` bleibt draußen: dort ist die Frist
# nachweislich abgelaufen.
_STATUS_IM_MATCHING: tuple[str, ...] = ("offen", "unbekannt")

# Abschlag auf den Stufe-3-Score für Programme ohne belastbare Statusangabe. 1.0 = kein
# Abschlag. Sinn: `unbekannt` verdreifacht das Kandidatenfeld — ein Programm ohne
# Statusangabe soll einen sicher offenen Treffer nur verdrängen, wenn es inhaltlich
# deutlich besser passt.
_MALUS_STATUS_UNBEKANNT = 1.0

# Abschlag für Programme, die der Vorfilter (llama3.2:3b) verworfen hat (B-22). Früher schloss
# Stufe 1 sie aus — damit war das Urteil eines 3-B-Modells über einen kurzen Teaser endgültig,
# belegte Falschnegative (B-10) blieben unauffindbar.
# Der Abschlag wirkt NUR im Endranking ohne Claude-Urteil, NICHT beim Einlass ins Claude-Fenster
# (Stufe 3). Gemessen 2026-09-21 am Gold-Set: Der Soll-Treffer eines Referenzfalls steht
# ohne Abschlag auf Rang 44, schon mit 0.9 außerhalb der Top 50 — jeder Abschlag in Stufe 3 nimmt
# B-22 die Wirkung. Im Schnell-Modus dagegen verdrängten verworfene Ortspreise (Tag-Score 1.0)
# ohne Abschlag vier Soll-Treffer aus den Top 20; mit 0.5 keinen.
_MALUS_VORFILTER_VERWORFEN = 0.5

# Cosine-Similarity-Schwelle für Stufe 3. Auf bge-m3 kalibriert (2026-06-07):
# bge-m3 liefert absolut niedrigere Cosine-Werte als nomic-embed-text — Median
# unverwandter Programme ≈ 0.49, klar relevante Treffer ≈ 0.55–0.63. 0.50 liegt
# knapp über dem Rauschen. Nach Pilot mit mehr Suchprofilen nachjustieren.
_VEKTOR_SCHWELLWERT = 0.50
_TOP_N_STUFE3 = 50
_TOP_N_STUFE4 = 20      # Ausgabegroesse: so viele Treffer bekommt die Beraterin

# Wie viele Kandidaten Claude in Stufe 4 zur Bewertung sieht (B-21). Früher identisch mit
# _TOP_N_STUFE4 — dadurch entschied die Ausgabegröße mit darüber, was überhaupt geprüft wurde.
# Am Gold-Set gemessen (A-07, 18 Fälle, mit echtem Reranking):
#   Fenster 20 → Recall@20 = 41,2 %   (Schnell-Modus-Vergleichswert)
#   Fenster 30 → 44,1 %   ·   Fenster 50 → 52,9 %, Recall@5 47,1 %
# Der Sprung auf 50 holt drei Programme, die der Fachbereich in seinen Briefings namentlich
# empfiehlt, ohne einen einzigen Treffer zu verlieren. Preis: Median-Laufzeit 57 s → 89 s
# (+56 %, gleicher Fall gemessen) und ~0,12 statt ~0,07 USD je Lauf.
# Umkehrbar über diese eine Konstante; die Ausgabegröße bleibt in jedem Fall _TOP_N_STUFE4.
_CLAUDE_FENSTER = 50
# Hybrid-Modus: so viele rein lexikalische Sparse-Recalls werden ZUSÄTZLICH an die
# geschützte dense-Top-_CLAUDE_FENSTER angehängt (Claude-Fenster wächst auf bis zu
# _CLAUDE_FENSTER + _HYBRID_AUGMENT_SLOTS). Augmentieren statt ersetzen — ein starker
# dense-Treffer ohne lexikalischen Überlapp kann so nicht verdrängt werden.
_HYBRID_AUGMENT_SLOTS = 4

# D-09: Ab dieser Cosine-Ähnlichkeit zweier Programmbeschreibungen aus VERSCHIEDENEN Quellen gilt
# der schwächere Treffer als Dublette und wird unter dem stärkeren als „auch gelistet bei"
# geführt. Gemessen 2026-09-21: alle 27 Paare ≥ 0.85 waren bei Sichtung dasselbe Angebot;
# zwischen 0.80 und 0.85 liegen schon verschiedene Programme (Gen Ost JugendFonds ≠ Mikrofonds,
# 0.809). Innerhalb einer Quelle wird nicht zusammengelegt — dort sind ähnliche Texte
# desselben Gebers meist echte Einzelprogramme (Aktion Mensch).
_DUBLETTEN_SCHWELLE = 0.85

# B-25: `max_tokens` muss mit dem Fenster mitwachsen. Als Konstante 4096 stand es auf ein
# Fenster von 20 ausgelegt da; nach der Vergrößerung auf 50 (B-21) brachen 28 % der Läufe
# am Limit ab — die unbewerteten Programme rutschten still auf den Fallback-Pfad und
# konkurrierten in derselben Liste auf einer anderen Skala. Gemessen über 291 Läufe kostet eine
# Bewertung im Schnitt rund 76 Output-Tokens — der Spitzenwert lag aber bei 141 (Fenster 20,
# 2.822 Tokens). Maßgeblich ist der Spitzenwert, nicht der Schnitt: Ein zu knappes Limit kostet
# Bewertungen, ein zu großzügiges kostet nichts, weil nur die tatsächliche Ausgabe abgerechnet
# wird. Darum 160 mit Reserve.
# 16000 ist die Obergrenze für nicht-gestreamte Aufrufe (gleiche Schranke wie in
# `ki_eignungspruefung`, darüber drohen HTTP-Timeouts).
_TOKENS_JE_BEWERTUNG = 160
_TOKENS_RERANK_GRUNDBEDARF = 512
_TOKENS_RERANK_MAX = 16000

# B-24: Ab diesem Rating verlangt der Prompt eine Begründung. Darunter ist das Programm für die
# Beratung erledigt, und der Satz wäre Ausgabe ohne Nutzen — Ausgabe ist die teure und die
# laufzeitbestimmende Größe (B-11). ⚠️ Fällt ein Fall komplett durch (B-01: ein Referenzfall, Spitzenwert
# 0,65, siebzehn von zwanzig unter 0,30), bleiben die Begründungen weitgehend leer. Das ist
# gewollt und zugleich das Signal, das B-01 auswerten will: Hier passt nichts.
_BEGRUENDUNG_AB_RATING = 40

# B-24: Der Reranking-Text ist bei kuratierten Datensätzen der Angebotstext, also genau die
# Vereinsperspektive, die auch ins Embedding geht. 500 Zeichen schnitten ihn mitten im Satz ab
# und nahmen langen, guten Texten den Vorteil, den sie in Stufe 3 erarbeitet hatten.
# 800 statt der zuerst gesetzten 1.200 (Entscheidung des Nutzers 2026-09-16): Der Median der
# Beschreibungen im Fenster liegt bei 867 Zeichen, 800 fängt also den Großteil der Texte ganz —
# 1.200 hatte den Input je Matching um 88 % und die Kosten um 25 % gehoben, gemessen an 25 Läufen.
_BESCHREIBUNG_MAX_ZEICHEN = 800

# F-08: Die geschärfte Projektidee (Titel, Kurzbeschreibung, Zielgruppe, Maßnahmen, Wirkung) ist
# meist 2.000–3.500 Zeichen lang; 1.500 schnitten Zielgruppe und Maßnahmen ab. Sie steht einmal im
# Kopf jedes Pakets — bei 5 Paketen kosten 2.500 Zeichen mehr rund 0,01 $ je Matching.
_PROJEKTIDEE_MAX_ZEICHEN = 4000

# B-24: Der Systemprompt bestand aus drei Sätzen, von denen zwei Formatvorschriften waren — bei
# 80 % Gewicht im Endranking (`_GEWICHT_KI_KI`). Jetzt: feste Prüfreihenfolge und eine Rubrik,
# damit „70" in zwei Läufen dasselbe bedeutet. Als Modulkonstante, weil er je Lauf identisch ist.
_RERANK_SYSTEM_PROMPT = f"""\
Du bewertest, wie gut Förderprogramme zu einer konkreten Beratungsanfrage passen. Die Anfrage
besteht aus der Organisation (wer fragt), dem Vorhaben (was sie tun will) und dem Suchprofil
(wonach gefiltert wurde). Maßgeblich ist das Vorhaben.

Prüfe in dieser Reihenfolge. Sobald ein Kriterium klar verletzt ist, steht die Bewertung fest —
spätere Kriterien können sie nicht mehr heben:

1. Berechtigung — darf diese Organisation dort beantragen (Rechtsform, Antragsberechtigte)?
   Achte darauf, WER den Antrag stellt: Richtet sich ein Programm an junge Menschen oder
   Jugendgruppen, die ihre Idee selbst beantragen, fördert es keine Organisation, die etwas FÜR
   Kinder und Jugendliche anbietet. Dann höchstens 39 — außer das Vorhaben sieht ausdrücklich vor,
   dass die eigenen Jugendlichen selbst beantragen.
2. Region und Ebene — deckt das Programm den Ort des Vorhabens ab?
3. Vorhaben — fördert das Programm das, was die Organisation konkret tun will?
4. Frist und Betrag — ist die Frist noch offen, passt der Betragsrahmen zum Bedarf? Liegt der
   Mindestbetrag des Programms (betrag_min) über dem, was das Vorhaben braucht, passt es nicht.

Rubrik. Wähle zuerst die Stufe, dann einen Wert darin:

90-100  Trifft das Vorhaben unmittelbar; Berechtigung, Region, Frist und Betrag passen.
70-89   Passt gut; höchstens ein Nebenpunkt ist offen oder unklar.
40-69   Passt teilweise; das Vorhaben müsste zugeschnitten werden oder ein wesentlicher
        Punkt bleibt unklar.
10-39   Passt kaum; Thema oder Förderart liegen daneben, ein Restbezug besteht.
0-9     Passt nicht, oder die Organisation ist dort nicht antragsberechtigt.

Bewerte absolut gegen diese Rubrik, nicht relativ zu den anderen Programmen der Liste. Wenn
nichts passt, vergib durchweg niedrige Werte — eine künstlich gespreizte Rangfolge ist
schädlicher als ein ehrliches „hier ist nichts dabei".

Vollständigkeit: Jedes Programm der Liste bekommt genau eine Bewertung — auch die unpassenden,
dann eben mit niedrigem rating. Kein Programm auslassen, keines doppelt bewerten. Die id
übernimmst du wörtlich aus der Liste, nie aus dem Gedächtnis.

Begründung: **nur für Programme mit rating >= {_BEGRUENDUNG_AB_RATING}**, ein Satz, höchstens
120 Zeichen, nenne den ausschlaggebenden Punkt. Bei niedrigerem Rating lässt du das Feld weg —
außer der Antrag muss durch junge Menschen selbst gestellt werden (Kriterium 1): dann immer
begründen, z. B. „Antrag nur durch die Jugendlichen selbst“.
Nie spekulieren: Was nicht in den Angaben steht, ist unbekannt und nicht „nicht vorhanden".

{FREMDTEXT_HINWEIS}"""

# B-24 / E-14 Schritt 2: Die Antwortform erzwingt das Schema (Structured Outputs). Bis 2026-10-20
# lief das über ein erzwungenes Tool (`tool_choice`), das neuere Modelle ablehnen; dort kam
# `bewertungen` gelegentlich als Zeichenkette statt als Array zurück.
class _RerankBewertung(BaseModel):
    id: str = Field(description="die uuid des Programms")
    rating: int = Field(description="0 bis 100 nach der Rubrik")
    # Optional statt Pflicht-null: Ausgabe-Token bestimmen Kosten und Laufzeit (B-11)
    begruendung: str | None = Field(
        default=None, description=f"nur ab rating {_BEGRUENDUNG_AB_RATING}, max. 120 Zeichen"
    )


class _RerankAntwort(BaseModel):
    bewertungen: list[_RerankBewertung]

# ── Endranking-Gewichte (Stufe 4) ────────────────────────────────────────
# Grundgedanke: Die KI-Reranking-Stufe ist die Autorität — Claude sieht in Stufe 4
# bereits themenfelder/region/betrag/freitext und urteilt holistisch. Tag- und
# Vektor-Score sind damit Eingaben, die das LLM schon verarbeitet hat; sie nochmal
# voll dazuzugewichten zählt dasselbe Signal doppelt (Befund B-07). Daher:
#   - KI-Pfad: KI dominiert, Vektor nur als leichter Stabilisator gegen vereinzeltes
#     LLM-Rauschen über den 20er-Batch; tag_score fällt raus (verrauscht + LLM-Eingabe).
#   - Fallback-Pfad (kein API-Key): Vektor führt klar (M1: Tag-Overlap ist brüchig).
# Nach dem Pilot nachjustierbar; Option B (Min-Max-Normalisierung pro Lauf) siehe B-07.
_GEWICHT_KI_KI = 0.8
_GEWICHT_KI_VEKTOR = 0.2
_GEWICHT_FALLBACK_TAG = 0.25
_GEWICHT_FALLBACK_VEKTOR = 0.75

# rechtsform → kompatible Antragsberechtigten-Typen liegt jetzt zentral in
# utils/taxonomie.py (RECHTSFORM_ZU_ANTRAGSBERECHTIGTE) — geteilt mit der Normierung.


def _antragsberechtigte_labels(
    antragsteller_typ: str, org: "Organisation | None"
) -> list[str] | None:
    """Wählt das Antragsberechtigten-Set für den Hartfilter (B-09/AP-24).

    Primär über die fachliche Achse `antragsteller_typ` des Suchprofils, damit auch
    ohne verknüpfte Organisation korrekt gefiltert werden kann. Rückgabe `None` =
    kein Antragsberechtigten-Filter (Status quo: Org-Typ 'organisation' ohne bekannte
    Rechtsform lässt sich nicht verfeinern).
    """
    if antragsteller_typ == "organisation":
        if org and org.rechtsform:
            return RECHTSFORM_ZU_ANTRAGSBERECHTIGTE.get(org.rechtsform, list(ANTRAGSBERECHTIGTE))
        return None
    return ANTRAGSTELLER_TYP_ZU_ANTRAGSBERECHTIGTE.get(antragsteller_typ)


# Kanonische "bundesweit"-Varianten wie sie in der DB vorkommen können.
# DSEE speichert "Bundesweit" (Großbuchstabe) — Suchprofile übergeben häufig "bundesweit" (klein).
_BUNDESWEIT_VARIANTEN: list[str] = ["bundesweit", "Bundesweit", "Deutschland", "Germany"]
# Überregionale Programme stehen einem Verein in jedem Bundesland offen und passieren den
# Regionsfilter wie bundesweite (D-11 Zweig 2, Entscheidung 2026-11-17).
_UEBERREGIONAL: list[str] = [*_BUNDESWEIT_VARIANTEN, "europaweit", "Europaweit", "Europa", "weltweit", "Weltweit"]


@dataclass
class Treffer:
    programm: Foerderprogramm
    tag_score: float = 0.0
    vektor_score: float = 0.0   # geschwellt: unter _VEKTOR_SCHWELLWERT auf 0 gekappt
    cosinus: float = 0.0        # Rohwert ohne Kappung (B-16)
    ki_score: float | None = None
    begruendung: str | None = None
    auch_gelistet: list[Foerderprogramm] = field(default_factory=list)  # D-09
    # E-14 Maßnahme 8: nur bei einer anderen Variante als „gewichtet" gesetzt — dann sortiert auch
    # das Endranking ohne Claude nach diesem Score statt nach 0.25·tag + 0.75·vektor.
    stufe3_score: float | None = None

    @property
    def gesamt_score(self) -> float:
        if self.ki_score is not None:
            # B-16 Variante 2: Im Endranking zaehlt der UNGEKAPPTE Kosinus. Der 0.2-Term soll
            # Gleichstaende zwischen Claude-Urteilen aufloesen - ein auf 0 gekappter Wert loest
            # nichts auf, er verzerrt. Die Kappung bleibt in Stufe 3, wo sie als Rauschfilter
            # nachweislich wirkt (ungekappt dort: Recall@20 41,2 % -> 35,3 %).
            return _GEWICHT_KI_KI * self.ki_score + _GEWICHT_KI_VEKTOR * self.cosinus
        # Ohne Claude-Urteil gilt der Vorfilter-Malus auch im Endranking (B-22) — sonst
        # rutscht ein verworfenes Programm, das Stufe 3 knapp passiert hat, in der
        # Ausgabe wieder nach vorn.
        if self.stufe3_score is not None:
            return _vorfilter_faktor(self.programm) * self.stufe3_score
        return _vorfilter_faktor(self.programm) * (
            _GEWICHT_FALLBACK_TAG * self.tag_score + _GEWICHT_FALLBACK_VEKTOR * self.vektor_score
        )


def _vorfilter_faktor(programm: Foerderprogramm) -> float:
    return _MALUS_VORFILTER_VERWORFEN if programm.vorfilter_relevant is False else 1.0


def _fasse_dubletten_zusammen(sortiert: list[Treffer]) -> list[Treffer]:
    """Hängt quellenübergreifende Dubletten an den besser gereihten Treffer (D-09).

    Erwartet eine absteigend sortierte Liste — der erste Vertreter eines Paars bleibt stehen.
    Reine Anzeigeentscheidung, am Bestand ändert sich nichts.
    """
    behalten: list[Treffer] = []
    for t in sortiert:
        emb = t.programm.beschreibung_embedding
        vertreter = None
        if emb is not None:
            vertreter = next(
                (k for k in behalten
                 if k.programm.quellen_id != t.programm.quellen_id
                 and k.programm.beschreibung_embedding is not None
                 and _cosine(list(emb), list(k.programm.beschreibung_embedding)) >= _DUBLETTEN_SCHWELLE),
                None,
            )
        if vertreter is None:
            behalten.append(t)
        else:
            vertreter.auch_gelistet.append(t.programm)
            log.info("Dublette zusammengefasst: '%s' unter '%s'", t.programm.name, vertreter.programm.name)
    return behalten


@dataclass
class MatchingErgebnis:
    suchprofil_id: UUID
    treffer: list[Treffer]
    stufe1_count: int = 0
    stufe2_count: int = 0
    stufe3_count: int = 0
    laufzeit_ms: int = 0
    # C-15: Ob Stufe 4 wirklich gelaufen ist - nicht, ob sie angefordert war. Faellt Claude
    # aus, liefert das Matching weiter Ergebnisse (bewusst), nur eben schlechter sortiert und
    # ohne Begruendungen. Ohne dieses Feld ist der Unterschied fuer die Beraterin unsichtbar.
    ki_reranking_gelaufen: bool = False
    ki_fehler: str | None = None


def _stufe3_schluessel(t: "Treffer", tag_ersatz: float = 0.0) -> float:
    """Sortierschlüssel für Stufe 3.

    Normalfall `0.4·tag + 0.6·vektor`. Führt ein Programm **keine** Themenfelder, ist
    `tag_score = 0` keine Aussage über die Passung, sondern über fehlende Daten (C-14).
    `tag_ersatz` tritt dann an die Stelle des fehlenden Signals — sinnvoll ist der
    Durchschnitt des Feldes: das Programm wird für die Lücke weder bestraft noch belohnt.
    """
    tag = t.tag_score
    if not t.programm.themenfelder:
        tag = tag_ersatz
    basis = 0.4 * tag + 0.6 * t.vektor_score
    if t.programm.antragsstatus == "unbekannt":
        return basis * _MALUS_STATUS_UNBEKANNT
    return basis


STUFE3_MODI = ("gewichtet", "vektor", "rrf", "normiert")


def _durchschnittsraenge(werte: list[float]) -> list[float]:
    """Rang je Wert (1 = höchster), Gleichstände bekommen den Durchschnittsrang.

    Viele Programme teilen sich denselben Tag-Score. Ohne Durchschnittsrang entschiede bei der
    Rangfusion die zufällige Listenreihenfolge, wer von ihnen vorn landet.
    """
    reihenfolge = sorted(range(len(werte)), key=lambda i: werte[i], reverse=True)
    raenge = [0.0] * len(werte)
    i = 0
    while i < len(reihenfolge):
        j = i
        while j + 1 < len(reihenfolge) and werte[reihenfolge[j + 1]] == werte[reihenfolge[i]]:
            j += 1
        mittel = (i + j) / 2 + 1
        for k in range(i, j + 1):
            raenge[reihenfolge[k]] = mittel
        i = j + 1
    return raenge


def stufe3_scores(treffer: list["Treffer"], modus: str, tag_ersatz: float, rrf_k: int) -> list[float]:
    """Score je Kandidat für die Auswahl des Claude-Fensters (E-14 Maßnahme 8, Review Befund 16).

    - gewichtet: 0.4·tag + 0.6·vektor (Cosine ab 0.50) — der Stand vor dem Review.
    - vektor:    nur der ungekappte Cosine; das Themenfeld zählt in Stufe 3 nicht.
    - rrf:       Rangfusion 1/(k+Rang) aus Tag- und Cosine-Rang; nur die Plätze zählen, die
                 unvergleichbaren Skalen (Tag 0–1, Cosine 0,49–0,65) nicht mehr.
    - normiert:  Cosine im Kandidatenfeld auf 0–1 gestreckt, dann 0.4·tag + 0.6·cosine.

    Programme ohne Themenfelder bekommen in allen Varianten `tag_ersatz` (C-14), und der Malus für
    unbekannten Antragsstatus gilt überall gleich — die Varianten unterscheiden sich nur in der
    Verschmelzung von Tag und Vektor.
    """
    if modus not in STUFE3_MODI:
        raise ValueError(f"Unbekannter Stufe-3-Modus: {modus}")
    if modus == "gewichtet":
        return [_stufe3_schluessel(t, tag_ersatz) for t in treffer]
    tags = [t.tag_score if t.programm.themenfelder else tag_ersatz for t in treffer]
    cosinus = [t.cosinus for t in treffer]
    if modus == "vektor":
        roh = cosinus
    elif modus == "rrf":
        rang_tag, rang_cos = _durchschnittsraenge(tags), _durchschnittsraenge(cosinus)
        roh = [1 / (rrf_k + rt) + 1 / (rrf_k + rc) for rt, rc in zip(rang_tag, rang_cos)]
    else:
        unten, oben = (min(cosinus), max(cosinus)) if cosinus else (0.0, 0.0)
        spanne = (oben - unten) or 1.0
        roh = [0.4 * tag + 0.6 * (c - unten) / spanne for tag, c in zip(tags, cosinus)]
    return [
        wert * _MALUS_STATUS_UNBEKANNT if t.programm.antragsstatus == "unbekannt" else wert
        for t, wert in zip(treffer, roh)
    ]


def _tag_deckung(programm_tags: list[str], profil_tags: list[str]) -> float:
    """Tag-Score: Jaccard-Ähnlichkeit von Programm- und Suchprofil-Themenfeldern.

    ⚠️ **Nicht ändern ohne Messung — die naheliegende Alternative ist dreimal geprüft und
    dreimal nicht übernommen worden** (B-17). Sie lautet Deckungsgrad, also
    `|Schnitt| / |Suchprofil-Tags|` statt durch die Vereinigungsmenge. Ihr Argument ist gut:
    Jaccard bestraft einen breit aufgestellten Förderer für seine Breite — ein Programm mit
    acht Themenfeldern, das beide gesuchten trifft, kommt auf 2/8 = 0,25, ein enges Programm
    mit denselben zwei auf 2/2 = 1,00, obwohl beide gleich gut passen.

    **Warum sie trotzdem draußen bleibt (Stand 2026-09-11):**

    | Pfad | Befund |
    |------|--------|
    | Produktivpfad mit Claude | **unentschieden**, zweimal gemessen (2026-09-09 und -11) |
    | Schnell-Modus, MRR / Recall@5 | Deckungsgrad besser (0,514 / 35,3 % gegen 0,452 / 32,4 %) |
    | Schnell-Modus, **Recall@20** | **Jaccard besser** (52,9 % gegen 47,1 %) |

    Entscheidend war der letzte Punkt zusammen mit einem Einzelfall: Das
    DSEE-Mikroförderprogramm — das meistgesuchte Programm des Gold-Sets — trägt **ein**
    Themenfeld. Der Deckungsgrad hebt breite Förderer und drückt es damit in vier Fällen nach
    hinten (Ränge 5→14, 13→47, 14→21, 12→24); unter Jaccard steht es in drei von vier Fällen
    in den Top 20, unter dem Deckungsgrad in einem.

    Im KI-Pfad geht `tag_score` ohnehin nicht ins Endranking ein — er entscheidet allein, welche
    50 Kandidaten Claude sieht, und Claude gleicht die unterschiedliche Vorsortierung aus. Es
    gibt damit keinen Beleg, dass der Tausch dort hilft, wo es zählt, aber einen belegten
    Nachteil bei der Frage, ob ein Programm überhaupt in der Ausgabeliste erscheint.

    Die Verzerrung selbst bleibt ungelöst — ein besserer Ansatz müsste die Breite behandeln,
    ohne schmale, präzise Programme zu verdrängen. Messweg: Issue B-17 (nicht veröffentlicht).
    """
    if not programm_tags or not profil_tags:
        return 0.0
    set_a = {s.lower() for s in programm_tags}
    set_b = {s.lower() for s in profil_tags}
    return len(set_a & set_b) / len(set_a | set_b)


def _cosine(a: list[float], b: list[float]) -> float:
    va = np.array(a, dtype=float)
    vb = np.array(b, dtype=float)
    norm = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(np.dot(va, vb) / norm) if norm > 0 else 0.0


def _sparse_dot(a: dict[str, float], b: dict[str, float]) -> float:
    """Lexikalischer Überlapp-Score: Summe der Produkte gemeinsamer Term-Gewichte.

    BGE-M3-Sparse-Score = Skalarprodukt der lexical_weights. Über das kleinere
    Dict iterieren spart Arbeit (die Schnittmenge ist identisch).
    """
    if not a or not b:
        return 0.0
    klein, gross = (a, b) if len(a) <= len(b) else (b, a)
    return sum(gewicht * gross[token] for token, gewicht in klein.items() if token in gross)


def _rrf_fusion(
    scores_a: dict[int, float], scores_b: dict[int, float], k: int
) -> dict[int, float]:
    """Reciprocal Rank Fusion zweier Ranglisten → fusionierter Score je Kandidat.

    Jede Liste trägt 1/(k+rang) bei. Robust gegen unterschiedliche Werteskalen
    (dense Cosine ~0.5 vs. sparse Skalarprodukt), weil nur der RANG zählt, nicht
    der Absolutwert. Kleines k betont die Spitzenränge stärker.
    """
    rrf: dict[int, float] = {}
    for scores in (scores_a, scores_b):
        rangliste = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        for rang, (key, _) in enumerate(rangliste, start=1):
            rrf[key] = rrf.get(key, 0.0) + 1.0 / (k + rang)
    return rrf


def _parse_bewertungen(raw: str) -> list[dict]:
    """Tolerantes Parsen der Claude-Reranking-Antwort.

    Claude liefert gelegentlich Prosa vor/nach dem JSON oder ein unescaptes
    Anführungszeichen in einer Begründung — ein striktes json.loads über das ganze
    Array bricht dann komplett (alle Bewertungen verloren → Fallback). Daher gestuft:
    erst Array-Substring + strenges Parsen, bei Fehlschlag objektweise (ein kaputter
    Eintrag verliert nicht die ganze Liste). id + rating sind das, was zählt.
    """
    raw = raw.strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
    # Array-Grenzen ausschneiden → entfernt Prosa davor/danach ("Extra data"-Klasse)
    start, end = raw.find("["), raw.rfind("]")
    if start != -1 and end > start:
        raw = raw[start:end + 1]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    raw = repariere_anfuehrungszeichen(raw)  # C-20: „Zitat" mit geradem Schlusszeichen
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Rettung: jeden {...}-Block einzeln parsen, kaputte überspringen/teilretten
    out: list[dict] = []
    for block in re.findall(r"\{[^{}]*\}", raw):
        try:
            out.append(json.loads(block))
            continue
        except json.JSONDecodeError:
            pass
        m_id = re.search(r'"id"\s*:\s*"([^"]+)"', block)
        m_rating = re.search(r'"rating"\s*:\s*(\d+(?:\.\d+)?)', block)
        if m_id and m_rating:
            m_beg = re.search(r'"begr[uü]?endung"\s*:\s*"(.*?)"\s*[},]', block, re.DOTALL)
            out.append({
                "id": m_id.group(1),
                "rating": float(m_rating.group(1)),
                "begruendung": m_beg.group(1) if m_beg else None,
            })
    if out:
        log.warning("KI-Reranking: JSON tolerant geparst, %d Einträge gerettet", len(out))
    return out


async def _erzeuge_embedding(text: str, bge_service_url: str) -> tuple[list[float] | None, dict | None]:
    """Ruft den bge-service auf und gibt (dense, sparse) zurück."""
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{bge_service_url}/embed",
                json={"text": text},
            )
            resp.raise_for_status()
        data = resp.json()
        dense: list[float] = data["dense"]
        sparse: dict[str, float] = data["sparse"]
        if len(dense) != settings.embedding_dim:
            log.warning(
                "Unerwartete Embedding-Dimension: %d (erwartet %d)",
                len(dense), settings.embedding_dim,
            )
            return None, None
        return dense, sparse
    except Exception as exc:
        log.warning("Embedding-Fehler: %s", exc)
        return None, None


async def run_matching(
    suchprofil_id: UUID,
    db: AsyncSession,
    claude_api_key: str,
    bge_service_url: str,
    seit: datetime | None = None,
    ki_reranking: bool = True,
    stufe3_modus: str | None = None,
    programm_embeddings: dict[UUID, list[float]] | None = None,
    freitext_embedding_ersatz: list[float] | None = None,
    rerank_pakete: int | None = None,
) -> MatchingErgebnis:
    """
    seit: Wenn gesetzt, werden in Stufe 1 nur Programme berücksichtigt,
    die seit diesem Zeitpunkt neu angelegt oder geändert wurden (für Alert-Engine).

    ki_reranking: False überspringt Stufe 4 (F-05 Teil b, „Schnell-Modus"). Das Ergebnis
    kommt dann in < 100 ms und ohne Claude-Kosten, ist aber ein anderes: bis zu 50 Treffer
    statt 20, sortiert allein nach Tag-Overlap und Vektorähnlichkeit, alle ohne `ki_score`.

    stufe3_modus: Sortiervariante für Stufe 3 (E-14 Maßnahme 8); None = Einstellung
    `matching_stufe3_modus` (Standard „gewichtet"). Das Eval übergibt sie je Lauf.

    programm_embeddings / freitext_embedding_ersatz: nur für das Eval (E-14 Maßnahme 8) — ersetzen
    in Stufe 3 die gespeicherten Embeddings, ohne sie anzufassen. Ein Programm, das im Ersatz
    fehlt, bekommt keinen Cosine (statt still den gespeicherten Wert zu mischen).

    rerank_pakete: Claude-Fenster auf so viele parallele Aufrufe verteilen (E-14 Maßnahme 9);
    None = Einstellung `matching_rerank_pakete` (Standard 5 seit 2026-10-21).
    """
    t_start = time.monotonic()

    # Suchprofil + Organisation laden
    sp_result = await db.execute(select(Suchprofil).where(Suchprofil.id == suchprofil_id))
    suchprofil = sp_result.scalar_one_or_none()
    if suchprofil is None:
        raise ValueError(f"Suchprofil {suchprofil_id} nicht gefunden")

    org: Organisation | None = None
    if suchprofil.organisations_id:
        org_result = await db.execute(
            select(Organisation).where(Organisation.id == suchprofil.organisations_id)
        )
        org = org_result.scalar_one_or_none()

    # B-24: Das Reranking fragte bisher nach der Passung zum *Organisationsprofil* — das
    # Vorhaben steckte nur implizit im Freitext. Derselbe Bruch wie in A-08, nur eine Stufe
    # früher. Fehlt die Anfrage (Suchprofil ohne Fall), bleibt der Block leer.
    anfrage: Anfrage | None = None
    if suchprofil.anfrage_id:
        anfrage_result = await db.execute(
            select(Anfrage).where(Anfrage.id == suchprofil.anfrage_id)
        )
        anfrage = anfrage_result.scalar_one_or_none()

    # Freitext-Embedding bei Bedarf on-the-fly erzeugen und speichern.
    # Sparse wird nur geladen/erzeugt, wenn Hybrid aktiv ist (sonst unnötig).
    raw_fe = suchprofil.freitext_embedding
    freitext_embedding: list[float] | None = list(raw_fe) if raw_fe is not None else None
    raw_fs = suchprofil.freitext_sparse
    freitext_sparse: dict[str, float] | None = dict(raw_fs) if raw_fs else None

    dense_fehlt = freitext_embedding is None
    sparse_fehlt = settings.hybrid_aktiv and freitext_sparse is None
    if (dense_fehlt or sparse_fehlt) and suchprofil.freitext_beschreibung:
        dense, sparse = await _erzeuge_embedding(suchprofil.freitext_beschreibung, bge_service_url)
        if dense is not None:
            freitext_embedding = dense
            freitext_sparse = sparse
            suchprofil.freitext_embedding = dense
            suchprofil.freitext_sparse = sparse
            await db.commit()
            log.info("Freitext-Embedding (dense+sparse) für Suchprofil %s gespeichert", suchprofil_id)
    if freitext_embedding_ersatz is not None:
        freitext_embedding = freitext_embedding_ersatz

    # ── Stufe 1: Harter Filter ────────────────────────────────────────
    conditions = [
        Foerderprogramm.url_aktiv.is_(True),
        Foerderprogramm.antragsstatus.in_(_STATUS_IM_MATCHING),
        or_(Foerderprogramm.frist.is_(None), Foerderprogramm.frist >= date.today()),
        # Kein Vorfilter-Ausschluss mehr (B-22, löst B-18 ab): Verworfene Programme haben
        # inzwischen ein Embedding und laufen mit Malus in Stufe 3 (_MALUS_VORFILTER_VERWORFEN).
        # D-21: Sensoren und bestätigte Dubletten vertritt der kuratierte Datensatz — sie
        # würden sonst als zweite Fassung desselben Programms mitkonkurrieren.
        Foerderprogramm.ersetzt_durch.is_(None),
    ]

    if suchprofil.region and suchprofil.region.lower() != "bundesweit":
        # '= ANY(region)' prüft ob der Skalarwert im Array-Feld vorkommt.
        # Bundesweite (alle Schreibweisen), europa- und weltweite Programme gelten überall.
        bw_bedingungen = [literal(v) == any_(Foerderprogramm.region) for v in _UEBERREGIONAL]
        conditions.append(
            or_(
                literal(suchprofil.region) == any_(Foerderprogramm.region),
                *bw_bedingungen,
                # C-27: Ohne Region ist sie unbekannt, nicht „anderes Land“ — seit die Belegprüfung
                # unbelegte KI-Regionen verwirft, betrifft das auch echte bundesweite Programme.
                # Im Zweifel durchlassen, Claude urteilt (Review Frage 9, Entscheidung 2026-10-21).
                Foerderprogramm.region.is_(None),
                func.cardinality(Foerderprogramm.region) == 0,
            )
        )

    zg_labels = _antragsberechtigte_labels(suchprofil.antragsteller_typ, org)
    if zg_labels is not None:
        # Achsenbewusster Berechtigungsfilter (Fix C + B-09): zielgruppen mischt Org-Typ
        # (wer darf beantragen) und Demografie (wem nützt es). NUR der Org-Typ darf
        # ausschließen. Das erlaubte Set kommt aus der Antragsteller-Achse des Suchprofils
        # (bei 'organisation' verfeinert über die Rechtsform der Org). Ein Programm passt, wenn:
        #   - zielgruppen leer/NULL, ODER
        #   - es KEINEN Antragsberechtigten-Typ nennt (nur Demografie → kein Constraint), ODER
        #   - einer der genannten Org-Typen zum Antragsteller-Set passt.
        nennt_org_typ = or_(*[literal(t) == any_(Foerderprogramm.zielgruppen) for t in ANTRAGSBERECHTIGTE])
        passt_zum_typ = or_(*[literal(zg) == any_(Foerderprogramm.zielgruppen) for zg in zg_labels])
        conditions.append(
            or_(
                func.array_length(Foerderprogramm.zielgruppen, 1).is_(None),
                not_(nennt_org_typ),
                passt_zum_typ,
            )
        )

    if suchprofil.betrag_min is not None:
        conditions.append(
            or_(
                Foerderprogramm.betrag_max.is_(None),
                Foerderprogramm.betrag_max >= suchprofil.betrag_min,
            )
        )

    if seit is not None:
        # Alert-Modus: nur Programme prüfen, die seit dem Datum neu angelegt oder geändert wurden
        conditions.append(Foerderprogramm.updated_at >= seit)

    q_result = await db.execute(select(Foerderprogramm).where(and_(*conditions)))
    kandidaten = list(q_result.scalars().all())
    stufe1_count = len(kandidaten)
    log.info("Stufe 1 (Harter Filter): %d Treffer", stufe1_count)

    if not kandidaten:
        return MatchingErgebnis(
            suchprofil_id=suchprofil_id,
            treffer=[],
            stufe1_count=0,
            laufzeit_ms=int((time.monotonic() - t_start) * 1000),
        )

    # ── Stufe 2: Tag-Matching (Themenfeld-Deckung) — nur Scoring, KEIN Ausschluss ──
    # Früher hartes Tor (score >= 0.1), das ~51 % der Kandidaten verwarf, BEVOR die
    # semantische Vektorsuche sie bewerten konnte (Befund M1). Ursache: Programm-Tags
    # (Crawler-Freitext, ungeprüft) und Suchprofil-Tags (kontrolliertes Enum) teilen
    # kein gemeinsames Vokabular — exakte Übereinstimmung scheitert systematisch.
    # Jetzt fließen ALLE Stufe-1-Kandidaten weiter; der Tag-Wert ist nur noch ein
    # Score-Beitrag, die Vektorsuche (Stufe 3) fängt die Tag-Fehlschläge ab.
    treffer_list: list[Treffer] = [
        Treffer(programm=prog, tag_score=_tag_deckung(prog.themenfelder, suchprofil.themenfelder))
        for prog in kandidaten
    ]
    stufe2_count = len(treffer_list)
    log.info("Stufe 2 (Tag-Scoring, kein Ausschluss): %d Treffer", stufe2_count)

    # ── Stufe 3: Vektorsuche (+ optional Sparse-Hybrid) ───────────────
    # dense_sims: rohe Cosine je Kandidat (für die Hybrid-Rangliste); vektor_score
    # ist die geschwellte Variante und bleibt das Endranking-Signal (dense-only).
    dense_sims: dict[int, float] = {}
    if freitext_embedding is not None:
        ohne_ersatz = 0
        for t in treffer_list:
            if programm_embeddings is not None:
                emb = programm_embeddings.get(t.programm.id)
                # Nur echte Cache-Lücken zählen: Programme ohne gespeichertes Embedding haben auch
                # im Normalbetrieb keinen Cosine
                ohne_ersatz += emb is None and t.programm.beschreibung_embedding is not None
            else:
                emb = t.programm.beschreibung_embedding
            if emb is not None:
                sim = _cosine(freitext_embedding, list(emb))
                dense_sims[id(t)] = sim
                t.cosinus = sim
                t.vektor_score = sim if sim >= _VEKTOR_SCHWELLWERT else 0.0
        if ohne_ersatz:
            log.warning("Stufe 3: %d Kandidaten ohne Ersatz-Embedding, ohne Cosine gewertet", ohne_ersatz)

    # Ersatzwert fuer Programme ohne Themenfelder (C-14): der Durchschnitt des Feldes.
    # Nur ueber Programme MIT Themenfeldern gemittelt - sonst zoege der Ersatzwert sich selbst nach unten.
    mit_tags = [t.tag_score for t in treffer_list if t.programm.themenfelder]
    tag_ersatz = (sum(mit_tags) / len(mit_tags)) if mit_tags else 0.0
    modus = stufe3_modus or settings.matching_stufe3_modus
    scores = {id(t): sc for t, sc in zip(treffer_list, stufe3_scores(treffer_list, modus, tag_ersatz, settings.rrf_k))}
    if modus != "gewichtet":
        for t in treffer_list:
            t.stufe3_score = scores[id(t)]
        log.info("Stufe 3 sortiert nach Variante „%s\"", modus)

    def schluessel(t: Treffer) -> float:
        return scores[id(t)]

    n_claude_fenster = _CLAUDE_FENSTER
    hybrid = bool(settings.hybrid_aktiv and freitext_sparse and freitext_embedding is not None)
    if hybrid:
        # Augmentieren statt ersetzen (A/B-Befund 2026-06-21): reines RRF-Ranking konnte
        # starke dense-Treffer OHNE lexikalischen Überlapp aus dem Claude-Fenster drängen
        # (z.B. ein cos-mittlerer, aber sehr relevanter Treffer). Stattdessen: die VOLLE
        # dense-Top-20 bleibt geschützt, und bis zu _HYBRID_AUGMENT_SLOTS rein lexikalische
        # Recalls werden ANGEHÄNGT → Claude-Fenster wächst auf bis zu 24. Claude bewertet
        # alle, zurück kommen die besten _TOP_N_STUFE4 (Ausgabe). So verdrängt Sparse keinen dense-
        # Treffer, hebt aber dense-unsichtbare, lexikalisch passende Programme zusätzlich.
        sparse_scores: dict[int, float] = {}
        for t in treffer_list:
            if t.programm.beschreibung_sparse:
                s = _sparse_dot(freitext_sparse, t.programm.beschreibung_sparse)
                if s > 0:
                    sparse_scores[id(t)] = s
        rrf = _rrf_fusion(dense_sims, sparse_scores, settings.rrf_k)

        # Schutz-Set EXAKT wie der dense-only-Pfad reihen (0.4·tag + 0.6·vektor), sonst
        # würde ein Treffer mit hohem tag-, aber mittlerem Cosine-Score zwar im dense-only-
        # Fenster liegen, hier aber nicht geschützt sein → genau die Profil-3-Regression.
        dense_sortiert = sorted(
            treffer_list, key=schluessel, reverse=True
        )
        geschuetzt = dense_sortiert[:_CLAUDE_FENSTER]
        geschuetzt_ids = {id(t) for t in geschuetzt}
        # Augment-Kandidaten: nur echte lexikalische Recalls (haben sparse-Überlapp) außerhalb
        # der dense-Top-20, nach RRF gereiht.
        augment = [
            t for t in sorted(treffer_list, key=lambda t: rrf.get(id(t), 0.0), reverse=True)
            if id(t) not in geschuetzt_ids and id(t) in sparse_scores
        ][:_HYBRID_AUGMENT_SLOTS]
        fenster_ids = geschuetzt_ids | {id(t) for t in augment}
        rest = [t for t in dense_sortiert if id(t) not in fenster_ids]
        treffer_list = geschuetzt + augment + rest
        n_claude_fenster = len(geschuetzt) + len(augment)
        log.info(
            "Stufe 3 Hybrid (augment, RRF k=%d): dense-Top-%d geschützt + %d Sparse-Recalls → Fenster %d",
            settings.rrf_k, len(geschuetzt), len(augment), n_claude_fenster,
        )
    else:
        # Standardpfad (dense-only): Top-50 nach 0.4·tag + 0.6·vektor
        treffer_list.sort(key=schluessel, reverse=True)
    treffer_list = treffer_list[:_TOP_N_STUFE3]
    stufe3_count = len(treffer_list)
    log.info("Stufe 3 (Top-%d nach kombiniertem Score): %d Treffer", _TOP_N_STUFE3, stufe3_count)

    # ── Stufe 4: KI-Reranking (Claude Sonnet) ────────────────────────
    ki_lief = False
    ki_fehler: str | None = None
    if not ki_reranking:
        # Schnell-Modus (F-05 Teil b): Stufe 4 bewusst übersprungen. Sortierung wie im
        # Fallback ohne API-Key — alle Stufe-3-Treffer nach tag+vektor.
        log.info("Stufe 4 übersprungen (Schnell-Modus): %d Treffer ohne KI-Reranking",
                 len(treffer_list))
        treffer_list.sort(key=lambda t: t.gesamt_score, reverse=True)
        treffer_list = _fasse_dubletten_zusammen(treffer_list)
    elif claude_api_key and treffer_list:
        # Im Hybrid-Modus wächst das Fenster auf _CLAUDE_FENSTER + _HYBRID_AUGMENT_SLOTS;
        # dense-only bleibt es bei _CLAUDE_FENSTER. `max_tokens` richtet sich danach (B-25).
        fenster = treffer_list[:n_claude_fenster]
        ki_fehler = await _ki_reranking(
            fenster, suchprofil, org, anfrage, claude_api_key, db,
            rerank_pakete or settings.matching_rerank_pakete,
        )
        ki_lief = any(t.ki_score is not None for t in fenster)
        if ki_lief:
            # Nur die KI-bewerteten Kandidaten sortieren und auf _TOP_N_STUFE4 kürzen
            # (Ausgabe-Kontrakt: genau 20). Kandidaten dahinter werden NICHT eingemischt —
            # sonst könnten Nicht-KI-Treffer durch hohe Vektor-Scores hochrutschen.
            # B-32: Unbewertete zuerst nach hinten — ihr Fallback-Score liegt auf einer anderen
            # Skala und hob Programme, die Claude ausgelassen hatte, vor bewertete.
            fenster.sort(key=lambda t: (t.ki_score is not None, t.gesamt_score), reverse=True)
            # Erst zusammenfassen, dann kürzen — sonst kostet jede Dublette einen der 20 Plätze.
            treffer_list = _fasse_dubletten_zusammen(fenster)[:_TOP_N_STUFE4]
        else:
            # KI fehlgeschlagen (z.B. Exception) → Fallback: alle 50 nach tag+vektor
            treffer_list.sort(key=lambda t: t.gesamt_score, reverse=True)
            treffer_list = _fasse_dubletten_zusammen(treffer_list)
    else:
        # Kein API-Key → alle 50 Stufe-3-Treffer nach tag+vektor sortieren
        ki_fehler = "Kein CLAUDE_API_KEY konfiguriert" if ki_reranking else None
        treffer_list.sort(key=lambda t: t.gesamt_score, reverse=True)
        treffer_list = _fasse_dubletten_zusammen(treffer_list)

    laufzeit_ms = int((time.monotonic() - t_start) * 1000)
    log.info("Matching abgeschlossen: %d Treffer in %d ms", len(treffer_list), laufzeit_ms)

    return MatchingErgebnis(
        suchprofil_id=suchprofil_id,
        treffer=treffer_list,
        ki_reranking_gelaufen=ki_lief,
        ki_fehler=ki_fehler,
        stufe1_count=stufe1_count,
        stufe2_count=stufe2_count,
        stufe3_count=stufe3_count,
        laufzeit_ms=laufzeit_ms,
    )


def _bewertungen_aus_antwort(antwort: ClaudeAntwort) -> list[dict]:
    """Bewertungen aus der Antwort ziehen — erst das Schema, dann die Textrettung (B-24, B-25).

    Die Textrettung bleibt bewusst: Bricht die Antwort an `max_tokens` ab, ist sie kein gültiges
    JSON, und der Lauf verlöre **alle** Bewertungen statt nur der letzten. Vor B-25 traf das
    28 % der Läufe. `_parse_bewertungen` holt die vollständigen Einträge aus dem Rohtext.
    """
    if antwort.daten is not None:
        return [b.model_dump() for b in antwort.daten.bewertungen]
    if antwort.text.strip():
        log.warning("KI-Reranking: Antwort nicht schemagerecht (stop_reason=%s), versuche Textrettung",
                    antwort.stop_reason)
        return _parse_bewertungen(antwort.text.strip())
    log.warning("KI-Reranking: Antwort ohne Text")
    return []


def _teile_fenster(fenster: list[Treffer], anzahl: int, seed: str) -> list[list[Treffer]]:
    """Fenster zufällig auf `anzahl` Pakete verteilen (E-14 Maßnahme 9).

    Zufällig statt nach Rang: Claude bewertet innerhalb eines Pakets vergleichend. Bekäme Paket 1
    die Top 10 und Paket 5 die schwächsten, lägen die Punkte der Pakete auf verschiedenen Skalen.
    Der Seed (Suchprofil-ID) macht die Aufteilung je Fall wiederholbar — sonst streute jede
    Gold-Set-Messung zusätzlich mit der Verteilung. Bei einem Paket bleibt die Reihenfolge wie bisher.
    """
    if anzahl <= 1 or len(fenster) <= 1:
        return [fenster]
    gemischt = list(fenster)
    random.Random(seed).shuffle(gemischt)
    return [paket for i in range(anzahl) if (paket := gemischt[i::anzahl])]


def _rerank_kopf(suchprofil: Suchprofil, org: Organisation | None, anfrage: Anfrage | None) -> str:
    """Der Teil des Prompts, der für alle Pakete gleich ist."""
    org_profil = {
        "name": org.name if org else "unbekannt",
        "rechtsform": org.rechtsform if org else None,
        "region": org.region if org else None,
        "themenfelder": org.themenfelder if org else [],
        "kurzbeschreibung": org.kurzbeschreibung if org else None,
    }

    # B-24: Das Vorhaben als eigener Block — vorher steckte es nur im `freitext` des Suchprofils
    # und konkurrierte dort mit den Filterangaben um Aufmerksamkeit.
    vorhaben = {
        "anliegen": (anfrage.anliegen_freitext or "")[:1500] if anfrage else None,
        "projektidee": (anfrage.projektidee_freitext or "")[:_PROJEKTIDEE_MAX_ZEICHEN] if anfrage else None,
        "gewuenschter_betrag": str(anfrage.gewuenschter_betrag)
        if anfrage and anfrage.gewuenschter_betrag else None,
        "foerderart_wunsch": (anfrage.foerderart_wunsch or []) if anfrage else [],
    }

    # E-20 (Review Befund 42): Kurzbeschreibung, Anliegen, Projektidee und Suchprofil-Freitext
    # stammen oft aus Website oder Unterlagen des Vereins — darum ebenfalls Fremdtext.
    daten = (
        f"Organisation: {json.dumps(org_profil, ensure_ascii=False)}\n"
        f"Vorhaben: {json.dumps(vorhaben, ensure_ascii=False)}\n"
        f"Suchprofil: {json.dumps({
            'themenfelder': suchprofil.themenfelder,
            'foerderarten': suchprofil.foerderarten,
            'region': suchprofil.region,
            'betrag_min': str(suchprofil.betrag_min) if suchprofil.betrag_min else None,
            'betrag_max': str(suchprofil.betrag_max) if suchprofil.betrag_max else None,
            'projektphase': suchprofil.projektphase,
            'freitext': suchprofil.freitext_beschreibung,
        }, ensure_ascii=False)}"
    )
    return f"{fremdtext(daten)}\nHeutiges Datum: {date.today().isoformat()}\n\n"


async def _bewerte_paket(paket: list[Treffer], kopf: str, claude_api_key: str) -> ClaudeAntwort:
    programme_json = [
        {
            "id": str(t.programm.id),
            "name": t.programm.name,
            "foerdergeber": t.programm.foerdergeber,
            "beschreibung": (t.programm.beschreibung or "")[:_BESCHREIBUNG_MAX_ZEICHEN],
            "foerderarten": t.programm.foerderarten,
            "themenfelder": t.programm.themenfelder,
            "zielgruppen": t.programm.zielgruppen,
            "region": t.programm.region,
            # B-30: ohne Untergrenze sah Claude nicht, dass ein Programm erst ab 20.000 € fördert
            "betrag_min": str(t.programm.betrag_min) if t.programm.betrag_min else None,
            "betrag_max": str(t.programm.betrag_max) if t.programm.betrag_max else None,
            "frist": t.programm.frist.isoformat() if t.programm.frist else None,
        }
        for t in paket
    ]

    prompt = (
        kopf
        # B-26: die Zahl ausdrücklich nennen — bei langen Listen ließ das Modell sonst
        # regelmäßig einzelne Programme aus, ohne dass die Antwort abgeschnitten war.
        + f"Bewerte alle {len(programme_json)} Förderprogramme — deine Antwort enthält genau "
        f"{len(programme_json)} Bewertungen:\n"
        # C-16: Name, Fördergeber und Beschreibung stammen aus dem Crawl, deshalb die ganze Liste
        # als Fremdtext; die ids darin bleiben lesbar und werden wörtlich übernommen.
        f"{fremdtext(json.dumps(programme_json, ensure_ascii=False))}"
    )
    # B-25: mit dem Paket skaliert, nicht fest.
    max_tokens = min(_TOKENS_RERANK_GRUNDBEDARF + _TOKENS_JE_BEWERTUNG * len(paket), _TOKENS_RERANK_MAX)
    return await frage_async(
        _RerankAntwort, api_key=claude_api_key, system=_RERANK_SYSTEM_PROMPT,
        prompt=prompt, max_tokens=max_tokens,
    )


def _uebernehme_bewertungen(paket: list[Treffer], antwort: ClaudeAntwort) -> None:
    """Setzt ki_score + begruendung der Programme im Paket in-place."""
    bewertungen: list[dict] = _bewertungen_aus_antwort(antwort)
    # Hier laufen Schema-Ergebnis und Textrettung zusammen — der eine Ort, an dem die Form
    # einmal geprüft gehört. Ein einzelner missgestalteter Eintrag darf den Lauf nicht
    # kosten (Befund aus dem Gold-Set-Lauf 2026-09-16).
    bewertung_map = {
        str(b["id"]): b
        for b in bewertungen
        if isinstance(b, dict) and b.get("id") is not None and b.get("rating") is not None
    }
    if len(bewertung_map) < len(bewertungen):
        log.warning(
            "KI-Reranking: %d Bewertungen ohne id oder rating verworfen",
            len(bewertungen) - len(bewertung_map),
        )
    log.info("KI-Reranking: %d Programme gesendet, %d Bewertungen empfangen", len(paket), len(bewertungen))

    matched = 0
    for t in paket:
        bid = str(t.programm.id)
        if bid in bewertung_map:
            # Das API-Schema kennt keine Wertgrenzen — Ausreißer hier klemmen
            t.ki_score = min(max(float(bewertung_map[bid]["rating"]), 0.0), 100.0) / 100.0
            t.begruendung = bewertung_map[bid].get("begruendung")
            matched += 1
    if matched < len(bewertung_map):
        log.warning(
            "KI-Reranking: %d Bewertungen konnten keinem Programm zugeordnet werden",
            len(bewertung_map) - matched,
        )


async def _ki_reranking(
    fenster: list[Treffer],
    suchprofil: Suchprofil,
    org: Organisation | None,
    anfrage: Anfrage | None,
    claude_api_key: str,
    db: AsyncSession,
    pakete: int = 1,
) -> str | None:
    """Bewertet das Fenster mit Claude Sonnet, setzt ki_score + begruendung in-place.

    Rueckgabe: None bei Erfolg, sonst die Fehlermeldung (C-15 - der Aufrufer muss den
    Ausfall weiterreichen koennen, statt ihn nur zu loggen). Eine abgeschnittene Antwort
    (B-25) oder ein ausgefallenes Paket zaehlt als Teilausfall: Die vorhandenen Bewertungen
    bleiben gueltig, der Aufrufer bekommt aber eine Meldung, weil der Rest des Fensters auf
    einer anderen Skala landet.

    pakete > 1 (E-14 Maßnahme 9): Das Fenster geht auf so viele gleichzeitige Aufrufe. Die
    Laufzeit hängt an der Ausgabelänge (B-11); fünf Pakete schreiben je ein Fünftel.
    """
    kopf = _rerank_kopf(suchprofil, org, anfrage)
    aufteilung = _teile_fenster(fenster, pakete, str(suchprofil.id))
    fortschritt.starte_bewertung(suchprofil.id, len(fenster))

    async def bewerte_und_melde(paket: list[Treffer]) -> ClaudeAntwort:
        try:
            return await _bewerte_paket(paket, kopf, claude_api_key)
        finally:
            fortschritt.melde_bewertet(suchprofil.id, len(paket))

    # return_exceptions: Ein ausgefallenes Paket kostet nur seine eigenen Bewertungen
    ergebnisse = await asyncio.gather(
        *(bewerte_und_melde(paket) for paket in aufteilung),
        return_exceptions=True,
    )

    fehler: list[str] = []
    abgeschnitten = False
    for paket, ergebnis in zip(aufteilung, ergebnisse):
        if isinstance(ergebnis, BaseException):
            log.warning("KI-Reranking fehlgeschlagen (Paket mit %d Programmen): %s", len(paket), ergebnis)
            fehler.append(str(ergebnis))
            continue
        try:
            _uebernehme_bewertungen(paket, ergebnis)
        except (TypeError, ValueError) as exc:
            # z. B. ein nicht-numerisches Rating aus der Textrettung; abgerechnet ist der Aufruf trotzdem
            log.warning("KI-Reranking: Antwort eines Pakets nicht auswertbar: %s", exc)
            fehler.append(str(exc))
        abgeschnitten =abgeschnitten or ergebnis.stop_reason == "max_tokens"
        # Jeder Claude-Aufruf ein Eintrag — bei fünf Paketen also fünf
        kosten = _berechne_kosten(ergebnis.input_tokens, ergebnis.output_tokens)
        db.add(KiKostenLog(
            aufruf_typ="reranking",
            modell=_CLAUDE_MODELL,
            input_tokens=ergebnis.input_tokens,
            output_tokens=ergebnis.output_tokens,
            kosten_usd=kosten,
            suchprofil_id=suchprofil.id,
        ))
        log.info(
            "Claude-Kosten [reranking]: %d+%d Tokens | $%.4f",
            ergebnis.input_tokens, ergebnis.output_tokens, kosten,
        )
    try:
        await db.commit()
    except Exception as exc:
        log.warning("KI-Reranking: Kostenlog nicht gespeichert: %s", exc)

    bewertet = sum(t.ki_score is not None for t in fenster)
    if bewertet == 0 and fehler:
        return fehler[0]
    # B-25: Ein unvollständig bewertetes Fenster ist ein Teilausfall, kein Erfolg. Die
    # unbewerteten Programme behalten ki_score=None und werden vom Aufrufer über die
    # Fallback-Formel gewichtet — sie stehen damit in derselben Liste auf einer anderen
    # Skala. Die Prüfung hängt bewusst am Ergebnis und nicht nur an `stop_reason`.
    if bewertet < len(fenster):
        verloren = len(fenster) - bewertet
        log.warning(
            "KI-Reranking unvollständig: %d von %d Programmen ohne KI-Bewertung "
            "(%d von %d Paketen ausgefallen, abgeschnitten: %s)",
            verloren, len(fenster), len(fehler), len(aufteilung), abgeschnitten,
        )
        return (
            f"Das KI-Reranking hat {verloren} von {len(fenster)} Programmen nicht bewertet"
            + (" (Antwort abgeschnitten)" if abgeschnitten else "")
            + (f" ({len(fehler)} von {len(aufteilung)} Teilaufrufen ausgefallen)" if fehler else "")
            + " — diese sind nur nach Stichwort- und Vektorähnlichkeit sortiert."
        )
    return None
