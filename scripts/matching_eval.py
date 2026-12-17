"""Matching-Evaluation gegen das Gold-Set (A-07).

Misst je Testfall aus `matching_goldset.json`, ob die vom Fachbereich erwarteten Programme im
Matching-Ergebnis auftauchen und auf welchem Rang. Kennzahlen: **Recall@5** und **Recall@20**.

Der eigentliche Zweck ist die Trennung zweier Fehlerarten, die man sonst nicht auseinanderhalten
kann (A-07): Ein erwartetes Programm kann fehlen, weil es **nicht im Bestand** ist
(Abdeckungsproblem) oder weil es **im Bestand liegt und nicht gefunden wird** (Rankingproblem).
Nur das zweite lässt sich am Matching reparieren.

Aufruf:
    .venv\\Scripts\\python.exe scripts\\matching_eval.py                 # messen + Delta zur Baseline
    .venv\\Scripts\\python.exe scripts\\matching_eval.py --speichern     # als neue Baseline ablegen
    .venv\\Scripts\\python.exe scripts\\matching_eval.py --fall <id>     # nur einen Fall, mit Details
    .venv\\Scripts\\python.exe scripts\\matching_eval.py --mit-ki        # mit Claude-Reranking (KOSTET)
    .venv\\Scripts\\python.exe scripts\\matching_eval.py --status alle   # auch beobachtete + konstruierte

Standard ist der Schnell-Modus ohne Stufe 4 (F-05): kostenlos, deterministisch, ~3 s je Fall.
`--mit-ki` schaltet das Claude-Reranking zu und schreibt echte Kosten in `ki_kosten_log` — nur
benutzen, wenn der Beitrag von Stufe 4 gemessen werden soll.

Fallmenge (A-11): Jeder Fall trägt einen `status` — `belegt` (vom Fachbereich benannt), `beobachtet`
(aus Merkliste/Feedback der Pilotnutzung, vom Fachbereich noch nicht bestätigt) oder `konstruiert`
(für eine Einzelmessung zugeschnitten, z. B. D-19). Gemessen werden standardmäßig nur die belegten
Fälle; `--status beobachtet,konstruiert` oder `--status alle` erweitert. Die Baseline merkt sich ihre
Fallmenge und warnt, wenn ein späterer Lauf über eine andere Menge misst — sonst liest man eine
Verschiebung der Fälle als Wirkung einer Codeänderung.

Negativliste: `nicht_soll` je Fall sind Programme, die eine Beraterin ausdrücklich als unpassend
bewertet hat. Kennzahl `fehltreffer20` zählt, wie viele davon trotzdem in den Top-20 stehen — der
erste Präzisionswert des Systems (A-04).

Die Suchprofile werden einmalig angelegt und am Titelpräfix `GOLD:` wiedererkannt; ihr
Freitext-Embedding bleibt damit über Läufe hinweg erhalten (schnell und reproduzierbar).

Erweiterungen für den Pilot (E-14, Schritt 1a):
    --goldset <pfad>       anderes Gold-Set, z. B. den Export aus den Bewertungen des Fachteams
    --wiederholungen N     jede Messung N-mal; Mittelwert, Min und Max je Kennzahl und Fälle, die
                           zwischen den Läufen kippen. Claude antwortet nie ganz gleich, darum
                           zählt ein Unterschied erst, wenn er in allen Läufen gleich ausfällt.
    --suchprofil-ki        Suchprofil aus dem Anfragetext des Falls ableiten (wie im Frontend)
                           statt das gepflegte zu nehmen; misst die Ableitung mit
    --ja                   Kostenrückfrage bei --mit-ki überspringen

Recall@50 zählt Soll-Programme im Claude-Fenster (die 50 Kandidaten nach Stufe 3). Der Wert
hängt nicht von Claude ab und wird nur im Schnell-Modus ausgewiesen; mit `--mit-ki` liefert die
Engine nur die 20 Ausgabetreffer zurück.

Soll-Einträge können ein Programm per `foerderprogramm_id` (exakt, vom Export) oder wie bisher
per `muster` (Teilstring in Name oder Fördergeber) benennen.

Die Baseline speichert zusätzlich die Werte je Fall. Der Vergleich zeigt dann, welche Fälle
gewinnen und welche verlieren: „+2 Treffer“ aus drei Gewinnen und einem Verlust ist etwas anderes
als aus zwei Gewinnen.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.config import settings  # noqa: E402
from api.matching.engine import STUFE3_MODI, _erzeuge_embedding, run_matching  # noqa: E402
from db.models import Foerderprogramm, Organisation, Suchprofil  # noqa: E402

log = logging.getLogger("matching_eval")

GOLDSET_PFAD = Path(__file__).with_name("matching_goldset.json")
BASELINE_SCHNELL = Path(__file__).with_name("matching_eval_baseline.json")
# Der KI-Arm ist eine andere Messung (Stufe 4 aktiv) und braucht eine eigene Baseline —
# sonst vergleicht man Schnell-Modus gegen Claude-Reranking und liest Unsinn.
BASELINE_KI = Path(__file__).with_name("matching_eval_baseline_ki.json")

EMBEDDING_CACHE_STANDARD = Path(__file__).resolve().parent.parent / "output" / "eval" / "embeddings_ohne_labels.npz"

TITEL_PREFIX = "GOLD: "
# Abgeleitete Profile getrennt halten, sonst überschreibt ein KI-Lauf das gepflegte Profil
TITEL_PREFIX_KI = "GOLD-KI: "

# Grobe Kosten je Fall mit Claude-Reranking (Fenster 50, Sonnet 4.6, gemessen B-21)
KOSTEN_JE_FALL_USD = 0.12

STATUS_WERTE: tuple[str, ...] = ("belegt", "beobachtet", "konstruiert")
STATUS_STANDARD = "belegt"

# Für `antragsteller_typ = "organisation"` liefert `_antragsberechtigte_labels` ohne verknüpfte
# Organisation `None` — der Berechtigungsfilter entfiele dann ganz und der Lauf wäre großzügiger
# als die Produktion. Deshalb hängt an jedem Organisations-Fall dieselbe Dummy-Organisation mit
# Rechtsform `e_v` (der Regelfall der Beratung).
DUMMY_ORG_NAME = "GOLD: Testorganisation (e.V.)"


@dataclass
class SollTreffer:
    muster: str
    feld: str
    rang_soll: int
    erwartet_fehlend: bool
    notiz: str | None
    programm_id: UUID | None = None  # exakter Verweis (Gold-Set-Export); sonst greift `muster`
    im_bestand: int = 0          # Anzahl passender Datensätze in foerderprogramme
    rang_ist: int | None = None  # Position im Matching-Ergebnis (1-basiert)


@dataclass
class FallErgebnis:
    fall_id: str
    anlass: str
    stufe1: int
    treffer_gesamt: int
    laufzeit_ms: int = 0
    # Mit Claude liefert die Engine nur 20 Treffer; Recall@50 ist dann nicht messbar
    mit_ki: bool = False
    # Kontrollfrage zu B-16: Steht der von Claude bestbewertete Treffer auch auf Platz 1?
    # None = ohne KI gemessen, die Frage stellt sich dann nicht.
    ki_max_auf_platz1: bool | None = None
    # C-15: Stufe 4 angefordert, aber nicht gelaufen (API-Limit, Netz, Parse-Fehler). Ein solcher
    # Fall ist ein Schnell-Modus-Ergebnis und darf nie in eine KI-Baseline einfliessen.
    ki_ausgefallen: bool = False
    ki_fehler: str | None = None
    soll: list[SollTreffer] = field(default_factory=list)
    # Negativliste: von der Beraterin als unpassend bewertete Programme (matching_feedback).
    nicht_soll: list[SollTreffer] = field(default_factory=list)

    @property
    def fehltreffer(self) -> list[SollTreffer]:
        """Negativ bewertete Programme, die trotzdem in den Top-20 stehen."""
        return [s for s in self.nicht_soll if s.rang_ist is not None and s.rang_ist <= 20]

    @property
    def wertbar(self) -> list[SollTreffer]:
        """Soll-Programme, die im Bestand liegen — nur die kann das Matching finden."""
        return [s for s in self.soll if s.im_bestand > 0]

    def recall(self, k: int) -> tuple[int, int]:
        w = self.wertbar
        gefunden = sum(1 for s in w if s.rang_ist is not None and s.rang_ist <= k)
        return gefunden, len(w)

    @property
    def reziproker_rang(self) -> float:
        """1 / Rang des ERSTEN gefundenen Soll-Programms; 0.0 wenn keines im Ergebnis steht.

        Recall@k beantwortet nur „steht es drin?". Der reziproke Rang beantwortet
        „wie weit oben?" — und genau das entscheidet, ob die Beraterin es liest.
        Ein Treffer auf Platz 1 zählt 1.0, auf Platz 5 noch 0.2, auf Platz 20 nur 0.05.
        """
        raenge = [s.rang_ist for s in self.wertbar if s.rang_ist is not None]
        return 1.0 / min(raenge) if raenge else 0.0

    @property
    def raenge_gefunden(self) -> list[int]:
        return [s.rang_ist for s in self.wertbar if s.rang_ist is not None]

    def kennzahlen(self) -> dict[str, float | int]:
        """Werte dieses Falls für die Baseline und den Vergleich Fall für Fall."""
        g5, n = self.recall(5)
        g20, _ = self.recall(20)
        werte: dict[str, float | int] = {
            "wertbar": n, "r5": g5, "r20": g20, "rr": round(self.reziproker_rang, 3),
            "fehl20": len(self.fehltreffer),
        }
        if not self.mit_ki:
            werte["r50"] = self.recall(50)[0]
        return werte


async def _dummy_org(db: AsyncSession) -> Organisation:
    vorhanden = (
        await db.execute(select(Organisation).where(Organisation.name == DUMMY_ORG_NAME))
    ).scalar_one_or_none()
    if vorhanden:
        return vorhanden
    org = Organisation(
        name=DUMMY_ORG_NAME,
        rechtsform="e_v",
        region="Sachsen",
        themenfelder=[],
        kurzbeschreibung="Platzhalter für die Matching-Evaluation (A-07). Kein realer Fall.",
    )
    db.add(org)
    await db.commit()
    await db.refresh(org)
    log.info("Dummy-Organisation angelegt: %s", org.id)
    return org


def _leite_profil_ab(fall: dict) -> dict:
    """Suchprofil aus dem Anfragetext ableiten, wie es das Frontend tut (`--suchprofil-ki`).

    Läuft über qwen; liegt dessen Konfidenz unter der Schwelle, springt Claude ein (Kosten,
    nicht im Kostenlog, weil der Fall keine echte Anfrage ist).
    """
    from api.ki_suchprofil import leite_suchprofil_ab

    anfrage = fall["anfrage"]
    ergebnis, _score, _in, _out, quelle = leite_suchprofil_ab(anfrage, fall.get("organisation"))
    if ergebnis is None or not ergebnis["freitext_beschreibung"]["wert"]:
        raise RuntimeError("Suchprofil-Ableitung lieferte keinen Freitext")
    log.info("Suchprofil für %s abgeleitet via %s", fall["id"], quelle)
    return {
        "freitext": ergebnis["freitext_beschreibung"]["wert"],
        "themenfelder": ergebnis["themenfelder"]["wert"] or [],
        "region": ergebnis["region"]["wert"],
        "betrag_max": ergebnis["betrag_max"]["wert"],
        "antragsteller_typ": anfrage.get("antragsteller_typ", "organisation"),
    }


async def _hole_oder_lege_an(
    db: AsyncSession, fall: dict, org: Organisation, profil: dict | None = None
) -> Suchprofil:
    titel = (TITEL_PREFIX_KI if profil else TITEL_PREFIX) + fall["id"]
    sp = (
        await db.execute(select(Suchprofil).where(Suchprofil.titel == titel))
    ).scalar_one_or_none()

    p = profil or fall["suchprofil"]
    braucht_org = p.get("antragsteller_typ", "organisation") == "organisation"
    org_id = org.id if braucht_org else None

    if sp is None:
        sp = Suchprofil(
            titel=titel,
            organisations_id=org_id,
            themenfelder=p["themenfelder"],
            foerderarten=[],
            region=p.get("region"),
            betrag_min=None,
            betrag_max=p.get("betrag_max"),
            freitext_beschreibung=p["freitext"],
            antragsteller_typ=p.get("antragsteller_typ", "organisation"),
            alert_aktiv=False,
        )
        db.add(sp)
        await db.commit()
        await db.refresh(sp)
        log.info("Suchprofil angelegt: %s", titel)
        return sp

    # Vorhandenes Profil an das Gold-Set angleichen. Ändert sich der Freitext, muss das
    # Embedding neu erzeugt werden — run_matching tut das, wenn das Feld leer ist.
    if sp.freitext_beschreibung != p["freitext"]:
        sp.freitext_beschreibung = p["freitext"]
        sp.freitext_embedding = None
        sp.freitext_sparse = None
        log.info("Freitext geändert, Embedding wird neu erzeugt: %s", titel)
    sp.themenfelder = p["themenfelder"]
    sp.region = p.get("region")
    sp.betrag_max = p.get("betrag_max")
    sp.antragsteller_typ = p.get("antragsteller_typ", "organisation")
    sp.organisations_id = org_id
    await db.commit()
    return sp


async def _zaehle_im_bestand(db: AsyncSession, soll: SollTreffer) -> int:
    if soll.programm_id is not None:
        ergebnis = await db.execute(select(Foerderprogramm.id).where(Foerderprogramm.id == soll.programm_id))
        return len(ergebnis.all())
    spalte = Foerderprogramm.foerdergeber if soll.feld == "foerdergeber" else Foerderprogramm.name
    ergebnis = await db.execute(select(Foerderprogramm.id).where(spalte.ilike(f"%{soll.muster}%")))
    return len(ergebnis.all())


def _passt(programm: Foerderprogramm, soll: SollTreffer) -> bool:
    if soll.programm_id is not None:
        return programm.id == soll.programm_id
    wert = programm.foerdergeber if soll.feld == "foerdergeber" else programm.name
    return soll.muster.lower() in (wert or "").lower()


async def _werte_fall_aus(
    db: AsyncSession, fall: dict, org: Organisation, mit_ki: bool, profil: dict | None = None,
    variante: str | None = None,
    programm_embeddings: dict[UUID, list[float]] | None = None,
    suchtext_embedding: list[float] | None = None,
    rerank_pakete: int | None = None,
) -> FallErgebnis:
    sp = await _hole_oder_lege_an(db, fall, org, profil)
    erg = await run_matching(
        sp.id,
        db,
        claude_api_key=settings.claude_api_key if mit_ki else "",
        bge_service_url=settings.bge_service_url,
        ki_reranking=mit_ki,
        stufe3_modus=variante,
        programm_embeddings=programm_embeddings,
        freitext_embedding_ersatz=suchtext_embedding,
        rerank_pakete=rerank_pakete,
    )

    fe = FallErgebnis(
        fall_id=fall["id"],
        anlass=fall["anlass"],
        stufe1=erg.stufe1_count,
        treffer_gesamt=len(erg.treffer),
        laufzeit_ms=erg.laufzeit_ms,
        mit_ki=mit_ki,
        ki_ausgefallen=mit_ki and not erg.ki_reranking_gelaufen,
        ki_fehler=erg.ki_fehler,
    )
    if fe.ki_ausgefallen:
        log.warning("Stufe 4 ausgefallen bei %s: %s", fall["id"], erg.ki_fehler)

    # B-16: Wenn Claude geurteilt hat, sollte der bestbewertete Treffer auch vorn stehen.
    # Weicht das ab, hat die Endranking-Formel das KI-Urteil überstimmt.
    bewertet = [t for t in erg.treffer if t.ki_score is not None]
    if bewertet:
        bester = max(bewertet, key=lambda t: t.ki_score)
        fe.ki_max_auf_platz1 = erg.treffer[0] is bester

    async def _aufloesen(eintrag: dict) -> SollTreffer:
        pid = eintrag.get("foerderprogramm_id")
        s = SollTreffer(
            muster=eintrag.get("muster") or eintrag.get("name") or str(pid),
            feld=eintrag.get("feld", "name"),
            rang_soll=eintrag.get("rang", 0),
            erwartet_fehlend=eintrag.get("erwartet_fehlend", False),
            notiz=eintrag.get("notiz"),
            programm_id=UUID(pid) if pid else None,
        )
        s.im_bestand = await _zaehle_im_bestand(db, s)
        for i, t in enumerate(erg.treffer, 1):
            # D-09: eine zusammengefasste Dublette steht sichtbar unter ihrem Vertreter
            if _passt(t.programm, s) or any(_passt(p, s) for p in t.auch_gelistet):
                s.rang_ist = i
                break
        return s

    for eintrag in fall["soll"]:
        fe.soll.append(await _aufloesen(eintrag))
    for eintrag in fall.get("nicht_soll", []):
        fe.nicht_soll.append(await _aufloesen(eintrag))

    return fe


def _zeige_fall(fe: FallErgebnis, ausfuehrlich: bool) -> None:
    g5, n5 = fe.recall(5)
    g20, n20 = fe.recall(20)
    kopf = f"{fe.fall_id:32} Stufe1={fe.stufe1:>4}  R@5={g5}/{n5}  R@20={g20}/{n20}"
    if not fe.mit_ki:
        kopf += f"  R@50={fe.recall(50)[0]}/{n20}"
    if fe.nicht_soll:
        kopf += f"  Fehl@20={len(fe.fehltreffer)}/{len(fe.nicht_soll)}"
    if fe.ki_ausgefallen:
        kopf += "  << OHNE STUFE 4"
    print(kopf)
    if not ausfuehrlich:
        return
    print(f"    {fe.anlass}")
    for s in fe.soll:
        if s.im_bestand == 0:
            lage = "NICHT IM BESTAND" + ("  (erwartet)" if s.erwartet_fehlend else "  << Luecke")
        elif s.rang_ist is None:
            lage = f"im Bestand ({s.im_bestand}x), NICHT GEFUNDEN"
        else:
            lage = f"Rang {s.rang_ist}"
        print(f"    [{s.rang_soll}] {s.muster:42} {lage}")
        if s.notiz:
            print(f"        {s.notiz}")
    for s in fe.nicht_soll:
        lage = f"Rang {s.rang_ist}  << FEHLTREFFER" if s.rang_ist is not None and s.rang_ist <= 20 \
            else ("nicht in Top-20" if s.im_bestand else "nicht im Bestand")
        print(f"    [-] {s.muster:42} {lage}")


def _gesamt(ergebnisse: list[FallErgebnis]) -> dict[str, float | int]:
    g5 = sum(fe.recall(5)[0] for fe in ergebnisse)
    n5 = sum(fe.recall(5)[1] for fe in ergebnisse)
    g20 = sum(fe.recall(20)[0] for fe in ergebnisse)
    n20 = sum(fe.recall(20)[1] for fe in ergebnisse)
    fehlend = sum(1 for fe in ergebnisse for s in fe.soll if s.im_bestand == 0)
    soll_gesamt = sum(len(fe.soll) for fe in ergebnisse)
    zeiten = sorted(fe.laufzeit_ms for fe in ergebnisse)
    median_ms = zeiten[len(zeiten) // 2] if zeiten else 0

    # MRR über alle Fälle, die überhaupt ein findbares Soll-Programm haben.
    mit_wertbaren = [fe for fe in ergebnisse if fe.wertbar]
    mrr = (sum(fe.reziproker_rang for fe in mit_wertbaren) / len(mit_wertbaren)
           if mit_wertbaren else 0.0)

    # Mittlerer Rang der tatsächlich gefundenen Soll-Programme (nur die gefundenen).
    alle_raenge = [r for fe in ergebnisse for r in fe.raenge_gefunden]
    mittlerer_rang = round(sum(alle_raenge) / len(alle_raenge), 1) if alle_raenge else 0.0

    geprueft = [fe for fe in ergebnisse if fe.ki_max_auf_platz1 is not None]
    ki_treu = sum(1 for fe in geprueft if fe.ki_max_auf_platz1)

    nicht_soll_gesamt = sum(len(fe.nicht_soll) for fe in ergebnisse)
    fehltreffer = sum(len(fe.fehltreffer) for fe in ergebnisse)

    fenster: dict[str, float | int] = {}
    if ergebnisse and not ergebnisse[0].mit_ki:
        g50 = sum(fe.recall(50)[0] for fe in ergebnisse)
        fenster = {"recall50_gefunden": g50, "recall50_prozent": round(100 * g50 / n20, 1) if n20 else 0.0}

    return {
        "faelle": len(ergebnisse),
        "laufzeit_median_ms": median_ms,
        "mrr": round(mrr, 3),
        "mittlerer_rang_gefunden": mittlerer_rang,
        "ki_max_auf_platz1": ki_treu,
        "ki_faelle_geprueft": len(geprueft),
        "soll_gesamt": soll_gesamt,
        "soll_nicht_im_bestand": fehlend,
        "soll_wertbar": n20,
        "recall5_gefunden": g5,
        "recall5_prozent": round(100 * g5 / n5, 1) if n5 else 0.0,
        "recall20_gefunden": g20,
        "recall20_prozent": round(100 * g20 / n20, 1) if n20 else 0.0,
        **fenster,
        "nicht_soll_gesamt": nicht_soll_gesamt,
        "fehltreffer20": fehltreffer,
        "ki_ausfaelle": sum(1 for fe in ergebnisse if fe.ki_ausgefallen),
    }


def _mittel(laeufe: list[dict]) -> dict[str, float | int]:
    """Mittelwert je Kennzahl über die Wiederholungen; bei einem Lauf dessen Werte."""
    if len(laeufe) == 1:
        return laeufe[0]
    return {k: round(statistics.fmean(l[k] for l in laeufe), 3) for k in laeufe[0]}


def _streuung(laeufe: list[dict]) -> dict[str, tuple[float, float]]:
    return {k: (min(l[k] for l in laeufe), max(l[k] for l in laeufe)) for k in laeufe[0]}


def _faelle_mittel(laeufe: list[list[FallErgebnis]]) -> dict[str, dict[str, float | int]]:
    werte_je_fall: dict[str, list[dict]] = {}
    for lauf in laeufe:
        for fe in lauf:
            werte_je_fall.setdefault(fe.fall_id, []).append(fe.kennzahlen())
    return {fid: _mittel(w) for fid, w in werte_je_fall.items()}


def _kippende_faelle(laeufe: list[list[FallErgebnis]]) -> dict[str, list[int]]:
    """Fälle, deren Recall@20 zwischen den Wiederholungen schwankt — dort entscheidet der Zufall."""
    r20: dict[str, list[int]] = {}
    for lauf in laeufe:
        for fe in lauf:
            r20.setdefault(fe.fall_id, []).append(fe.recall(20)[0])
    return {fid: w for fid, w in r20.items() if len(set(w)) > 1}


def _vergleiche_faelle(jetzt: dict[str, dict], vorher: dict[str, dict] | None) -> None:
    """Gewinne und Verluste je Fall gegen die Baseline (Recall@20, dann reziproker Rang)."""
    if not vorher:
        print("\nVergleich Fall für Fall: Baseline hat keine Werte je Fall (vor E-14) - nach --speichern verfügbar.")
        return
    gewinne, verluste = [], []
    for fid, w in sorted(jetzt.items()):
        alt = vorher.get(fid)
        if alt is None:
            continue
        d20, drr = w["r20"] - alt["r20"], w["rr"] - alt["rr"]
        zeile = f"  {fid:32} R@20 {alt['r20']:g} -> {w['r20']:g}   RR {alt['rr']:.3f} -> {w['rr']:.3f}"
        if d20 > 0 or (d20 == 0 and drr > 0.0005):
            gewinne.append(zeile)
        elif d20 < 0 or (d20 == 0 and drr < -0.0005):
            verluste.append(zeile)
    print(f"\nVergleich Fall für Fall: {len(gewinne)} Gewinn(e), {len(verluste)} Verlust(e)")
    for zeile in gewinne:
        print("+" + zeile)
    for zeile in verluste:
        print("-" + zeile)


def _zeige_gesamt(
    jetzt: dict, vorher: dict | None, stand: str,
    streuung: dict[str, tuple[float, float]] | None = None,
) -> None:
    print("\n" + "=" * 72)
    print("GESAMT" + (f"   (Baseline: {stand})" if vorher else "   (keine Baseline)"))
    if streuung:
        print("        Mittelwert über die Wiederholungen, dahinter [min-max]")
    print("=" * 72)
    for name, wert in jetzt.items():
        spanne = ""
        if streuung and streuung[name][0] != streuung[name][1]:
            spanne = f"  [{streuung[name][0]:g}-{streuung[name][1]:g}]"
        if vorher and name in vorher:
            alt = vorher[name]
            # MRR liegt zwischen 0 und 1 — auf eine Stelle gerundet verschwände jede Änderung
            d = round(wert - alt, 3 if name == "mrr" else 1)
            print(f"{name:26} {alt:>8} {wert:>8} {d:>+8}{spanne}")
        else:
            print(f"{name:26} {'-':>8} {wert:>8}{spanne}")
    print("\nLesart: 'soll_nicht_im_bestand' ist ein Abdeckungsproblem (C-09/C-12/E-04),")
    print("        alles andere ein Rankingproblem (B-*). Recall zaehlt nur wertbare Soll-Eintraege.")
    print("        mrr = mittlerer reziproker Rang des ersten Treffers (1.0 = immer Platz 1,")
    print("        0.2 = im Schnitt Platz 5). Misst die Sortierung, die Recall@k nicht sieht.")
    print("        ki_max_auf_platz1 = in wie vielen Faellen der von Claude bestbewertete")
    print("        Treffer auch ausgeliefert vorn steht (B-16).")
    print("        fehltreffer20 = negativ bewertete Programme (nicht_soll), die trotzdem in den")
    print("        Top-20 stehen - Praezision, nicht Recall (A-04).")
    print("        recall50 = Soll-Programme im Claude-Fenster (50 Kandidaten nach Stufe 3). Was hier")
    print("        fehlt, kann auch Claude nicht mehr finden. Nur im Schnell-Modus ausgewiesen.")


def _status_filter(arg: str) -> set[str]:
    """`--status` auswerten: 'alle' oder eine Kommaliste aus STATUS_WERTE."""
    if arg == "alle":
        return set(STATUS_WERTE)
    gewaehlt = {s.strip() for s in arg.split(",") if s.strip()}
    unbekannt = gewaehlt - set(STATUS_WERTE)
    if unbekannt:
        raise SystemExit(f"Unbekannter Status {sorted(unbekannt)} - erlaubt: {STATUS_WERTE} oder 'alle'")
    return gewaehlt


def _pruefe_fallmenge(baseline: dict, faelle: list[dict]) -> None:
    """Warnt, wenn die Baseline über eine andere Fallmenge gemessen wurde (A-11)."""
    fallmenge = baseline.get("fallmenge")
    if not fallmenge:
        print("\nWARNUNG: Baseline ohne Fallmengen-Vermerk (vor A-11) - Vergleich nur mit Vorsicht lesen.")
        return
    jetzt_ids = {f["id"] for f in faelle}
    alt_ids = set(fallmenge.get("ids", []))
    if jetzt_ids != alt_ids:
        neu, weg = sorted(jetzt_ids - alt_ids), sorted(alt_ids - jetzt_ids)
        print("\nWARNUNG: Fallmenge weicht von der Baseline ab - die Deltas sind NICHT als Wirkung")
        print("         einer Codeaenderung lesbar. Nach bewusster Erweiterung: --speichern.")
        if neu:
            print(f"         neu:  {', '.join(neu)}")
        if weg:
            print(f"         fehlt: {', '.join(weg)}")


def _lade_embedding_cache(pfad: Path) -> dict[UUID, list[float]]:
    import numpy as np

    if not pfad.exists():
        raise SystemExit(f"{pfad} fehlt — erst `python scripts/embedding_variante.py` laufen lassen")
    daten = np.load(pfad)
    return {UUID(i): v.tolist() for i, v in zip(daten["ids"], daten["vektoren"])}


async def _suchtext_mit_labels(fall: dict, profil: dict | None) -> list[float]:
    """Suchtext in der Form des Programmtexts: Labelzeile, dann Freitext (E-14 Maßnahme 8)."""
    p = profil or fall["suchprofil"]
    labels = list(p["themenfelder"]) + list(p.get("region") or [])
    text = "\n".join(([", ".join(labels)] if labels else []) + [p["freitext"]])
    dense, _ = await _erzeuge_embedding(text, settings.bge_service_url)
    if dense is None:
        raise RuntimeError(f"Kein Suchtext-Embedding für {fall['id']}")
    return dense


def _baseline_pfad(gold_pfad: Path, mit_ki: bool) -> Path:
    """Jedes Gold-Set hat eigene Baselines — sonst überschriebe der Pilot-Export die alte."""
    if gold_pfad.resolve() == GOLDSET_PFAD.resolve():
        return BASELINE_KI if mit_ki else BASELINE_SCHNELL
    return gold_pfad.with_name(f"{gold_pfad.stem}_baseline{'_ki' if mit_ki else ''}.json")


def _kosten_bestaetigen(anzahl_laeufe: int, ja: bool) -> None:
    kosten = anzahl_laeufe * KOSTEN_JE_FALL_USD
    print(f"--mit-ki: {anzahl_laeufe} Matching-Läufe mit Claude, geschätzt {kosten:.2f} USD.")
    if ja:
        return
    if input("Fortfahren? [j/N] ").strip().lower() not in ("j", "ja"):
        raise SystemExit("Abgebrochen.")


async def main_async(args: argparse.Namespace) -> None:
    gold_pfad = Path(args.goldset) if args.goldset else GOLDSET_PFAD
    # utf-8-sig: unter Windows bearbeitete oder exportierte Dateien tragen oft ein BOM
    gold = json.loads(gold_pfad.read_text(encoding="utf-8-sig"))
    status_gewaehlt = _status_filter(args.status)
    faelle = [f for f in gold["faelle"] if f.get("status", STATUS_STANDARD) in status_gewaehlt]
    if args.fall:
        faelle = [f for f in gold["faelle"] if f["id"] == args.fall]
        if not faelle:
            raise SystemExit(f"Kein Fall mit id={args.fall}")
    if args.suchprofil_ki:
        ohne_anfrage = [f["id"] for f in faelle if not f.get("anfrage")]
        if ohne_anfrage:
            print(f"--suchprofil-ki: {len(ohne_anfrage)} Fall/Fälle ohne Anfragetext übersprungen: "
                  f"{', '.join(ohne_anfrage)}")
        faelle = [f for f in faelle if f.get("anfrage")]
    if not faelle:
        raise SystemExit(f"Kein auswertbarer Fall mit Status {sorted(status_gewaehlt)} im Gold-Set")

    if args.mit_ki and not settings.claude_api_key:
        raise SystemExit("--mit-ki verlangt CLAUDE_API_KEY in der .env")
    wiederholungen = args.wiederholungen or (3 if args.mit_ki else 1)
    if wiederholungen > 1 and not args.mit_ki:
        print("Hinweis: Der Schnell-Modus ist deterministisch - Wiederholungen ändern nichts.\n")
    if args.mit_ki:
        _kosten_bestaetigen(len(faelle) * wiederholungen, args.ja)

    engine = create_async_engine(
        settings.postgres_url.replace("postgresql://", "postgresql+asyncpg://")
    )
    Session = async_sessionmaker(engine, expire_on_commit=False)

    modus = "mit Claude-Reranking (Stufe 4)" if args.mit_ki else "Schnell-Modus (ohne Stufe 4)"
    if args.suchprofil_ki:
        modus += ", Suchprofil KI-abgeleitet"
    if args.variante:
        modus += f", Stufe-3-Variante „{args.variante}\""
    programm_embeddings = None
    if args.embedding_cache is not None:
        cache_pfad = Path(args.embedding_cache) if args.embedding_cache else EMBEDDING_CACHE_STANDARD
        programm_embeddings = _lade_embedding_cache(cache_pfad)
        modus += f", Programm-Embeddings aus {cache_pfad.name} ({len(programm_embeddings)})"
    if args.suchtext_mit_labels:
        modus += ", Suchtext mit Labels"
    if args.rerank_pakete:
        modus += f", Reranking in {args.rerank_pakete} Paketen"
    status_text = "alle Status" if status_gewaehlt == set(STATUS_WERTE) else ", ".join(sorted(status_gewaehlt))
    print(f"Gold-Set v{gold['version']} ({gold_pfad.name}) - {len(faelle)} Fall/Faelle ({status_text})"
          f" - {modus}" + (f" - {wiederholungen} Läufe" if wiederholungen > 1 else "") + "\n")

    laeufe: list[list[FallErgebnis]] = []
    async with Session() as db:
        org = await _dummy_org(db)
        # Ableiten nur einmal je Fall: sonst misst jede Wiederholung zusätzlich die Streuung von qwen
        profile = {f["id"]: _leite_profil_ab(f) for f in faelle} if args.suchprofil_ki else {}
        suchtexte = (
            {f["id"]: await _suchtext_mit_labels(f, profile.get(f["id"])) for f in faelle}
            if args.suchtext_mit_labels else {}
        )
        for nr in range(1, wiederholungen + 1):
            if wiederholungen > 1:
                print(f"--- Lauf {nr}/{wiederholungen}")
            lauf: list[FallErgebnis] = []
            for fall in faelle:
                fe = await _werte_fall_aus(
                    db, fall, org, args.mit_ki, profile.get(fall["id"]), args.variante,
                    programm_embeddings, suchtexte.get(fall["id"]), args.rerank_pakete,
                )
                lauf.append(fe)
                _zeige_fall(fe, ausfuehrlich=(args.ausfuehrlich or bool(args.fall)) and nr == wiederholungen)
            laeufe.append(lauf)

    await engine.dispose()

    gesamt_je_lauf = [_gesamt(lauf) for lauf in laeufe]
    jetzt = _mittel(gesamt_je_lauf)
    faelle_jetzt = _faelle_mittel(laeufe)
    vorher, stand = None, ""
    baseline_pfad = _baseline_pfad(gold_pfad, args.mit_ki)
    daten: dict | None = None
    # Ein KI-abgeleitetes Suchprofil ist eine andere Messung; gegen die Baseline mit gepflegten
    # Profilen verglichen, läse man die Qualität der Ableitung als Wirkung einer Codeänderung.
    if baseline_pfad.exists() and not args.fall and not args.suchprofil_ki:
        daten = json.loads(baseline_pfad.read_text(encoding="utf-8"))
        vorher, stand = daten["werte"], daten.get("gemessen_am", "unbekannt")
    _zeige_gesamt(jetzt, vorher, stand, _streuung(gesamt_je_lauf) if wiederholungen > 1 else None)
    if daten is not None:
        _pruefe_fallmenge(daten, faelle)
        _vergleiche_faelle(faelle_jetzt, daten.get("faelle"))

    kippend = _kippende_faelle(laeufe)
    if kippend:
        print(f"\nInstabil: {len(kippend)} Fall/Fälle wechseln ihren Recall@20 zwischen den Läufen:")
        for fid, werte in sorted(kippend.items()):
            print(f"  {fid:32} R@20 je Lauf: {werte}")

    ausfaelle = [fe for lauf in laeufe for fe in lauf if fe.ki_ausgefallen]
    if ausfaelle:
        print(f"\nWARNUNG: Stufe 4 ist bei {len(ausfaelle)} von {sum(len(l) for l in laeufe)} Fall-Läufen"
              f" NICHT gelaufen - diese sind Schnell-Modus-Ergebnisse (C-15).")
        print(f"         Erster Fehler: {ausfaelle[0].ki_fehler}")

    if args.speichern:
        if args.fall:
            raise SystemExit("--speichern nur fuer den vollstaendigen Lauf, nicht mit --fall")
        if args.suchprofil_ki:
            raise SystemExit("--speichern nicht mit --suchprofil-ki: die Baseline misst gepflegte Suchprofile")
        if args.embedding_cache is not None or args.suchtext_mit_labels:
            raise SystemExit("--speichern nicht mit Embedding-Varianten: die Baseline misst die gespeicherten Embeddings")
        if args.rerank_pakete and args.rerank_pakete != settings.matching_rerank_pakete:
            raise SystemExit("--speichern nicht mit --rerank-pakete: die Baseline misst die eingestellte Paketzahl")
        if args.variante and args.variante != settings.matching_stufe3_modus:
            # Die Baseline misst die eingestellte Sortierung; eine Variante wird gegen sie verglichen.
            raise SystemExit("--speichern nicht mit --variante: die Baseline misst die eingestellte Stufe-3-Sortierung")
        if ausfaelle:
            raise SystemExit("--speichern verweigert: eine KI-Baseline mit Stufe-4-Ausfaellen waere eine "
                             "Mischmessung. Erst die Ursache beheben, dann erneut messen.")
        baseline_pfad.write_text(
            json.dumps(
                {
                    "gemessen_am": date.today().isoformat(),
                    "modus": modus,
                    "goldset": gold_pfad.name,
                    "wiederholungen": wiederholungen,
                    "fallmenge": {
                        "status": sorted(status_gewaehlt),
                        "anzahl": len(faelle),
                        "ids": [f["id"] for f in faelle],
                    },
                    "werte": jetzt,
                    "faelle": faelle_jetzt,
                },
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nNeue Baseline gespeichert: {baseline_pfad.name}")


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="Matching-Evaluation gegen das Gold-Set (A-07)")
    ap.add_argument("--fall", help="nur diesen Fall auswerten (id aus dem Gold-Set)")
    ap.add_argument("--ausfuehrlich", action="store_true", help="je Fall alle Soll-Programme zeigen")
    ap.add_argument("--mit-ki", action="store_true",
                    help="Stufe 4 (Claude-Reranking) zuschalten - verursacht echte Kosten")
    ap.add_argument("--speichern", action="store_true", help="Ergebnis als neue Baseline ablegen")
    ap.add_argument("--status", default=STATUS_STANDARD,
                    help=f"Fallmenge: Kommaliste aus {STATUS_WERTE} oder 'alle' (Standard: {STATUS_STANDARD})")
    ap.add_argument("--goldset", help=f"Pfad zum Gold-Set (Standard: {GOLDSET_PFAD.name})")
    ap.add_argument("--wiederholungen", type=int, default=0,
                    help="Läufe je Messung (Standard: 3 mit --mit-ki, sonst 1)")
    ap.add_argument("--suchprofil-ki", action="store_true",
                    help="Suchprofil aus dem Anfragetext ableiten (qwen, ggf. Claude-Fallback)")
    ap.add_argument("--ja", action="store_true", help="Kostenrückfrage bei --mit-ki überspringen")
    ap.add_argument("--variante", choices=STUFE3_MODI,
                    help="Stufe-3-Sortierung für diese Messung (E-14 Maßnahme 8); Vergleich gegen die Baseline")
    ap.add_argument("--embedding-cache", nargs="?", const="", default=None,
                    help=f"Programm-Embeddings aus Datei statt aus der DB (Standard: {EMBEDDING_CACHE_STANDARD.name},"
                         " erzeugt von embedding_variante.py)")
    ap.add_argument("--rerank-pakete", type=int,
                    help="Claude-Fenster auf N parallele Aufrufe verteilen (E-14 Maßnahme 9); nur mit --mit-ki")
    ap.add_argument("--suchtext-mit-labels", action="store_true",
                    help="Suchtext-Embedding mit Labelzeile (Themenfelder, Region) wie der Programmtext")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
