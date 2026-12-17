"""Skelett-Dateien für die Kuratierung der SAB-Programme erzeugen (D-21, Schritt 1).

Für jedes aktive Programm der Quelle „Sächsische Aufbaubank" entsteht eine Markdown-Datei nach
`kuratiert/FORMAT.md`, vorbefüllt aus dem Bestand — ohne KI. Die Abschnitte tragen die Texte, die
der SAB-Crawler in `begleitdokumente` abgelegt hat (Zuwendungsempfänger, Voraussetzungen,
Konditionen, Antragstellung, Rechtsgrundlagen), und sind als **ungeprüft** markiert. Kanonische
Quelle ist der erste REVOSax-Link aus den Rechtsgrundlagen, sonst die SAB-Seite.

Die Datei ist danach der Ausgangspunkt für `/kuratieren <datei>` (Abo-Sitzung): Ursprungsquellen
abrufen, Abschnitte belegen, Angebotstext schreiben. Der Fachbereich prüft, `geprueft_von` bleibt
bis dahin `null`.

Was das Skript bewusst NICHT tut: Themenfelder raten, Beträge aus Konditionen lesen (D-20.1 /
Modul-Docstring von crawler/sab.py), Inhalte anderer Quellen übernehmen (Dubletten werden nur
als Kandidaten genannt).

Idempotent: vorhandene Dateien, die die SAB-URL bereits führen (Frontmatter `antragsseite` oder
`dubletten`), werden übersprungen — auch der Ausnahmefall Master + Teile.

    .venv\\Scripts\\python.exe scripts\\kuratiert_skelett_sab.py            # Vorschau
    .venv\\Scripts\\python.exe scripts\\kuratiert_skelett_sab.py --apply    # Dateien schreiben
    .venv\\Scripts\\python.exe scripts\\kuratiert_skelett_sab.py --index    # nur _INDEX.md neu
    .venv\\Scripts\\python.exe scripts\\kuratiert_skelett_sab.py --nur weltoffen --apply
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import textwrap
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import select, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.models import Foerderprogramm, Quelle  # noqa: E402
from db.session import SessionLocal  # noqa: E402
from utils.taxonomie import ANTRAGSBERECHTIGTE_SET, ZIELGRUPPEN_DEMOGRAFIE  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("kuratiert_skelett")

WURZEL = Path(__file__).resolve().parent.parent / "kuratiert"
ZIEL = WURZEL / "sachsen"
INDEX = ZIEL / "_INDEX.md"
QUELLE_MUSTER = "%Aufbaubank%"
BREITE = 100
# Dubletten-Kandidaten: Kosinus-Schwelle, ab der ein Datensatz einer anderen Quelle genannt wird.
# 0.75 stammt aus der Messung vom 2026-09-13 (echte Zwillinge lagen bei 0.79–0.87).
DUBLETTEN_COS = 0.75
DEMOGRAFIE_SET = frozenset(ZIELGRUPPEN_DEMOGRAFIE)
_ROLLING = ("laufend", "jederzeit", "fortlaufend", "kontinuierlich", "ganzjährig", "keine frist")

# Vorläufige Kategorie je SAB-Programm (Entscheidung des Nutzers 2026-09-13: Engagement zuerst
# kuratieren, der Rest später oder anderswo). Abgeleitet aus SAB-Kategorien, Zuwendungsempfängern
# und Themenfeldern des Bestands; Schlüssel = Programmname in der DB. Reihenfolge = Arbeitsreihenfolge.
KATEGORIEN: tuple[str, ...] = (
    "Engagement", "Soziales/Gesundheit", "Kommune/Re-Granting", "Umwelt/Energie",
    "Bildung/Schule", "Arbeitsmarkt/Beruf", "Wissenschaft/Wirtschaft", "Krise", "Sonstiges",
)
_KATEGORIE_JE_PROGRAMM: dict[str, str] = {
    # Engagement: Programme, die Vereine und zivilgesellschaftliche Träger direkt beantragen
    "Ältere Menschen": "Engagement",
    "Bürgerbeteiligung": "Engagement",
    "Demografie": "Engagement",
    "Bundesinvestitionsprogramm „Gemeinsam gegen Gewalt an Frauen“": "Engagement",
    "ESF Plus-Richtlinie des SMS - Etablierung einer Zukunftsplattform für soziale Innovationen": "Engagement",
    "ESF Plus-Richtlinie des SMS - Förderung von Modellvorhaben für soziale Innovationen": "Engagement",
    "Förderrichtlinie LIfD - Förderung von Lokalen Innovationsräumen für Digitalisierung im Freistaat Sachsen": "Engagement",
    "Förderung sächsischer Tafeln": "Engagement",
    "Integration von Zugewanderten": "Engagement",
    "Integrative Maßnahmen": "Engagement",
    "Integrative Maßnahmen - Teil 1 - Maßnahmen in den Bereichen Integration, Partizipation und gesellschaftlicher Zusammenhalt": "Engagement",
    "Interreg Sachsen - Tschechien 2021-2027": "Engagement",
    "Ort des Gemeinwesens (FRL Orte) - Förderung von Sozialen Orten": "Engagement",
    "Orte der Demokratie als Orte des Gemeinwesens": "Engagement",
    "Sportstättenförderung": "Engagement",
    "Weltoffenes Sachsen für Demokratie und Toleranz (WOS)": "Engagement",
    # Soziales/Gesundheit: Träger der Sozial- und Gesundheitswirtschaft
    "Förderung inklusiver Maßnahmen (RL Inklusion)": "Soziales/Gesundheit",
    "Förderung von neuen Kurzzeitpflegeplätzen im Freistaat Sachsen": "Soziales/Gesundheit",
    "Förderrichtlinie SMS - FiAG EFRE 2021 bis 2027": "Soziales/Gesundheit",
    "Heilberufe – Fachärztliche Weiterbildung sowie Verbünde zur Koordinierung der fachärztlichen Weiterbildung (Teile A und B der RL Heilberufe)": "Soziales/Gesundheit",
    "Heilberufe – Modellvorhaben (Teil E der Richtlinie Heilberufe)": "Soziales/Gesundheit",
    "Investitionen Teilhabe": "Soziales/Gesundheit",
    "Psychiatrie und Suchthilfe": "Soziales/Gesundheit",
    # Kommune/Re-Granting: die Kommune beantragt, der Verein ist Nutznießer (Entscheidung Fachbereich 2026-08-28)
    "Investitionspakt Soziale Integration im Quartier (IVP-IQ)": "Kommune/Re-Granting",
    "Investitionspakt Sportstätten (IVP-Sport)": "Kommune/Re-Granting",
    "Investitionsprogramm barrierefreies Bauen „Lieblingsplätze für alle\"": "Kommune/Re-Granting",
    "Sächsische Kommunalpauschalenverordnung": "Kommune/Re-Granting",
    # Umwelt/Energie
    "Förderrichtlinie Kreislaufwirtschaft und Ressourceneffizienz – FRL KrW/2026": "Umwelt/Energie",
    "Förderung innovativer Vorhaben zur Schaffung eines klimaneutralen Wohngebäudebestands - FRL KliWob": "Umwelt/Energie",
    "SAB Sachsenkredit \"Energie und Speicher\"": "Umwelt/Energie",
    "Stadtgrün, Lärm, Radon/2023 EFRE-Förderung": "Umwelt/Energie",
    "Stadtgrün, Lärm, Radon/2023 Teil B Landesmittelförderung": "Umwelt/Energie",
    # Bildung/Schule: Schulen und Schulträger
    "Initiative Digitale Schule Sachsen (IDS)": "Bildung/Schule",
    "Inklusionsassistentinnen und -assistenten (Richtlinie \"Individuelle Förderung\")": "Bildung/Schule",
    "Lehrkräfte-Endgeräte-Ergänzungs-Förderverordnung (LehrkräfteEndErgänzFöVO)": "Bildung/Schule",
    "Potenzialanalyse und Werkstatttage (Richtlinie \"Individuelle Förderung\")": "Bildung/Schule",
    "Praxisberater und Praxisberaterinnen (Richtlinie \"Individuelle Förderung\")": "Bildung/Schule",
    "Richtlinie Stärkung berufsbildender Schulen SMK-JTF 2021 – 2027": "Bildung/Schule",
    "Richtlinie Stärkung berufsbildender Schulen SMK-JTF 2021 – 2027 - Investitionen": "Bildung/Schule",
    "Richtlinie Startchancen-Investitionen – RL StartInvest": "Bildung/Schule",
    "Sächsische Ganztagsangebotsverordnung": "Bildung/Schule",
    "Schulinfrastrukturverordnung": "Bildung/Schule",
    "Schulische Infrastruktur (FöriSIF)": "Bildung/Schule",
    "SMK-ESF-Plus-Richtlinie - Alternative Lernangebote für Schülerinnen und Schüler mit besonderen Bedarfslagen": "Bildung/Schule",
    "SMK-ESF-Plus-Richtlinie - Schülercamps": "Bildung/Schule",
    "SMK-ESF-Plus-Richtlinie - Vorhaben für Kinder mit besonderen Lern- und Lebenserschwernissen": "Bildung/Schule",
    "SMK-ESF-Plus-Richtlinie - Vorhaben zur Alphabetisierung und Grundbildung gering literalisierter Erwachsener": "Bildung/Schule",
    "VwV Invest Schule": "Bildung/Schule",
    "ESF Plus-Richtlinie Zukunft Berufliche Bildung - Zusatzqualifikation": "Bildung/Schule",
    # Arbeitsmarkt/Beruf: ESF-Beschäftigung, Weiterbildung, Fachkräfte
    "Arbeitsmarktmentoren Sachsen": "Arbeitsmarkt/Beruf",
    "Berufliche Weiterbildung - betriebliche Weiterbildung": "Arbeitsmarkt/Beruf",
    "ESF Plus Gleichstellung - Teil A: Förderung der Selbständigkeit von Frauen": "Arbeitsmarkt/Beruf",
    "ESF Plus Gleichstellung - Teil B: Gründerinnenprämie": "Arbeitsmarkt/Beruf",
    "ESF Plus Gleichstellung - Teil C: Vorhaben zur Förderung der Beteiligung von Frauen am Arbeitsmarkt": "Arbeitsmarkt/Beruf",
    "ESF Plus Gleichstellung - Teil D: Vorhaben zur Förderung des Zugangs von Frauen zum beruflichen Aufstieg": "Arbeitsmarkt/Beruf",
    "ESF Plus Gleichstellung - Teil E: Geschlechterstereotypen bei der Berufs- und Studienwahl entgegenwirken": "Arbeitsmarkt/Beruf",
    "ESF Plus-Richtlinie des SMS - Förderung von Beschäftigungschancen, Beschäftigung und sozialer Integration - Produktionsschulen": "Arbeitsmarkt/Beruf",
    "ESF Plus-Richtlinie des SMS - Förderung von Beschäftigungschancen, Beschäftigung und sozialer Integration - Schritt für Schritt": "Arbeitsmarkt/Beruf",
    "ESF Plus-Richtlinie des SMS - Qualifizierungs- und Beschäftigungsvorhaben für benachteiligte junge Menschen - Jugendberufshilfe": "Arbeitsmarkt/Beruf",
    "ESF Plus-Richtlinie Fachkräftesicherungslotse": "Arbeitsmarkt/Beruf",
    "ESF Plus Richtlinie TANDEM Sachsen": "Arbeitsmarkt/Beruf",
    "Fachkräfterichtlinie Teil B Ziffer II Projektaufruf Unterstützung in Sachsen tätiger ausländischer Unionsbürger bei arbeits- und sozialrechtlichen Fragen und Problemen": "Arbeitsmarkt/Beruf",
    "Fachkräfterichtlinie Teil B Ziffer II Projektaufruf zur Vermittlung sozialer Kompetenzen in der beruflichen Ausbildung und Ausbildungsvorbereitung": "Arbeitsmarkt/Beruf",
    "Fachkräfterichtlinie Teil B Ziffer II Sachsenweite Projekte Bekanntmachung über das Förderprogramm „Jugendberufsagentur Sachsen (JubaS)“": "Arbeitsmarkt/Beruf",
    "Fachkräfterichtlinie zur Fachkräftesicherung im Freistaat Sachsen": "Arbeitsmarkt/Beruf",
    "Produktionsschulorientierte Qualifizierungs- und Beschäftigungsvorhaben für benachteiligte junge Menschen": "Arbeitsmarkt/Beruf",
    "Richtlinie Berufliche Bildung - Überbetriebliche Lehrunterweisung im Handwerk (ÜLU)": "Arbeitsmarkt/Beruf",
    "Überbetriebliche Berufsbildungsstätten (ÜBS)": "Arbeitsmarkt/Beruf",
    # Wissenschaft/Wirtschaft: Hochschulen, Forschung, Unternehmen, Tourismus
    "EFRE/JTF - Forschung InfraProNet 2021-2027": "Wissenschaft/Wirtschaft",
    "EFRE - Validierungsförderung 2021-2027": "Wissenschaft/Wirtschaft",
    "ESF Plus - MINT-Fachkräfteprogramm im Freistaat Sachsen (InnoTeam)": "Wissenschaft/Wirtschaft",
    "ESF Plus - MINT-Fachkräfteprogramm im Freistaat Sachsen (Innovationsassistent:in, InnoManager:in und Transferassistent:in)": "Wissenschaft/Wirtschaft",
    "EU-Projekt- und Netzwerkförderung": "Wissenschaft/Wirtschaft",
    "Förderrichtlinie Ganzjahrestourismus": "Wissenschaft/Wirtschaft",
    "Forschungsprojektförderung TG70": "Wissenschaft/Wirtschaft",
    "Innovationsunterstützende Maßnahmen": "Wissenschaft/Wirtschaft",
    "Investitionen gemeinnütziger externer Industrieforschungseinrichtungen (RL Landes-Technologieförderung)": "Wissenschaft/Wirtschaft",
    "Kultur- und Kreativwirtschaft": "Wissenschaft/Wirtschaft",
    "Programm zur Förderung von Clustern und Netzwerken der Wirtschaft im Freistaat Sachsen (RL Clusterförderung)": "Wissenschaft/Wirtschaft",
    "Tourismusmarketing und Destinationsentwicklung": "Wissenschaft/Wirtschaft",
    "Validierungsförderung": "Wissenschaft/Wirtschaft",
    # Krise: befristete Hilfen
    "Billigkeitsleistungen zur Beseitigung der Starkregen- und Hochwasserschäden 2021": "Krise",
    "Soforthilfe-Zuschuss „Härtefälle Kultur“": "Krise",
    # Sonstiges
    "SAB Vorfinanzierungsdarlehen von beihilfefreien ELER-Zuschüssen": "Sonstiges",
}


@dataclass
class Dublette:
    name: str
    quelle: str
    url: str
    cos: float


def _slug(name: str) -> str:
    s = name.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("é", "e"), ("–", "-"), ("„", ""), ("“", "")):
        s = s.replace(a, b)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    return s[:70].rstrip("-")


def _y(wert: object) -> str:
    """YAML-Skalar/-Liste sicher schreiben (JSON ist gültiges YAML-Flow-Format)."""
    if wert is None:
        return "null"
    if isinstance(wert, bool):
        return "true" if wert else "false"
    if isinstance(wert, (int, float)):
        return str(wert)
    return json.dumps(wert, ensure_ascii=False)


def _absatz(t: str | None, kuerzel: str) -> str:
    if not t or not t.strip():
        return f"*Im SAB-Crawler-Datensatz nicht vorhanden.* [{kuerzel}]\n"
    return textwrap.fill(t.strip(), width=BREITE) + f" [{kuerzel}, ungeprüft]\n"


def _antragsmodus(frist_text: str | None, antragsstatus: str) -> str | None:
    t = (frist_text or "").lower()
    if any(k in t for k in _ROLLING):
        return "laufend"
    if frist_text:
        return "stichtag"
    return None


def _vorhandene_sab_urls() -> set[str]:
    """SAB-URLs, die schon in einer kuratierten Datei stehen (antragsseite, dubletten, belege)."""
    urls: set[str] = set()
    for md in WURZEL.rglob("*.md"):
        if md.name in ("FORMAT.md", "_INDEX.md"):
            continue
        for zeile in md.read_text(encoding="utf-8").splitlines():
            m = re.search(r"(https?://www\.sab\.sachsen\.de/\S+)", zeile)
            if m:
                urls.add(m.group(1).rstrip('"'))
    return urls


def _dubletten(db, prog: Foerderprogramm) -> list[Dublette]:
    if prog.beschreibung_embedding is None:
        return []
    zeilen = db.execute(text("""
        SELECT o.name, q.name AS quelle, o.quellen_url,
               1 - (o.beschreibung_embedding <=> s.beschreibung_embedding) AS cos
        FROM foerderprogramme s
        JOIN foerderprogramme o ON o.quellen_id <> s.quellen_id
        JOIN quellen q ON q.id = o.quellen_id
        WHERE s.id = :id AND o.url_aktiv AND o.beschreibung_embedding IS NOT NULL
        ORDER BY o.beschreibung_embedding <=> s.beschreibung_embedding
        LIMIT 3
    """), {"id": str(prog.id)}).all()
    return [Dublette(z.name, z.quelle, z.quellen_url or "", float(z.cos)) for z in zeilen if z.cos >= DUBLETTEN_COS]


def _frontmatter(prog: Foerderprogramm, extra: dict, dubletten: list[Dublette], heute: str) -> str:
    links: list[str] = extra.get("richtlinien_links") or []
    kanonisch = links[0] if links else prog.quellen_url
    berechtigte = [z for z in (prog.zielgruppen or []) if z in ANTRAGSBERECHTIGTE_SET]
    demografie = [z for z in (prog.zielgruppen or []) if z in DEMOGRAFIE_SET]
    if extra.get("antragsweg") == "ueber_kommune" and "Kommunen" not in berechtigte:
        berechtigte.append("Kommunen")
    zeilen = [
        "---",
        "schema: kuratiert/v1",
        f"titel: {_y(prog.name)}",
        f"foerdergeber: {_y(prog.foerdergeber)}",
        "bewilligungsstelle: Sächsische Aufbaubank – Förderbank (SAB)",
        "ebene: land",
        f"kategorie: {_y(_KATEGORIE_JE_PROGRAMM.get(prog.name, 'Sonstiges'))}   # vorläufig, automatisch {heute}",
        f"quellen_url: {_y(kanonisch)}" + ("" if links else "   # kein REVOSax-Link im Bestand → SAB-Seite kanonisch"),
        f"antragsseite: {_y(prog.quellen_url)}",
        "region: [\"Sachsen\"]",
        "themenfelder: []   # TODO aus Ursprungsquelle, nur THEMENFELDER-Werte (utils/taxonomie.py)",
        f"foerderarten: {_y(prog.foerderarten or [])}   # TODO prüfen",
        "zielgruppen:",
        f"  antragsberechtigte: {_y(berechtigte)}   # aus SAB-Zuwendungsempfänger, prüfen",
        f"  demografie: {_y(demografie)}",
        "betrag_min: null",
        "betrag_max: null   # TODO nur, wenn die Richtlinie einen Höchstbetrag nennt",
        f"antragsmodus: {_y(_antragsmodus(extra.get('bewerbungsfrist_text'), prog.antragsstatus))}   # TODO prüfen",
        f"frist: {_y(prog.frist.isoformat() if prog.frist else None)}",
        f"antragsstatus: {_y(prog.antragsstatus)}",
        f"eigenanteil_erforderlich: {_y(prog.eigenanteil_erforderlich)}",
        f"eigenanteil_quote_prozent: {_y(float(prog.eigenanteil_quote_prozent) if prog.eigenanteil_quote_prozent is not None else None)}",
        "rechtsgrundlage: null   # TODO Kurztitel + Datum der Richtlinie",
        "sensor:",
        "  quelle: Sächsische Aufbaubank – Förderprogramme (Crawler)",
        f"  url: {_y(prog.quellen_url)}",
        f"  inhalts_hash: {_y(prog.inhalts_hash)}",
        f"  letzter_crawl: {_y(prog.letzter_crawl.date().isoformat() if prog.letzter_crawl else None)}",
    ]
    zeilen.append("dubletten:" + ("" if dubletten else " []   # keine Kandidaten ≥ 0.75 Kosinus"))
    for d in dubletten:
        zeilen += [f"  - quelle: {_y(d.quelle)}", f"    url: {_y(d.url)}", f"    kandidat: {d.cos:.2f}   # automatisch, prüfen: {_y(d.name)}"]
    zeilen.append("belege:")
    for i, link in enumerate(links):
        zeilen += [f"  - kuerzel: {'R' if i == 0 else f'R{i + 1}'}", "    quelle: REVOSax, Richtlinientext", f"    url: {_y(link)}", "    abgerufen: null   # TODO beim Kuratieren"]
    zeilen += ["  - kuerzel: S", "    quelle: SAB-Programmseite", f"    url: {_y(prog.quellen_url)}", f"    abgerufen: {_y(prog.letzter_crawl.date().isoformat() if prog.letzter_crawl else None)}   # Stand des Crawls, beim Kuratieren neu"]
    zeilen += [
        "nicht_gelesen:",
        "  - PDFs der SAB-Seite (Bekanntmachungen, Bewertungskriterien, Eingruppierungsmatrix, FAQ, Leitfäden) — beim Kuratieren laden",
        f"kuratiert_von: {_y(f'Skelett-Skript {heute}, ungeprüft, Texte aus SAB-Crawler')}",
        "geprueft_von: null",
        "geprueft_am: null",
        "version: 0",
        "---",
    ]
    return "\n".join(zeilen) + "\n"


def _koerper(prog: Foerderprogramm, extra: dict, dubletten: list[Dublette]) -> str:
    t: list[str] = []
    t.append("\n## Angebotstext\n\n<!-- TODO (/kuratieren): ≤ 120 Wörter, Vereinsperspektive, nur aus Ursprungsquelle. Geht ins Embedding. -->\n")
    if extra.get("untertitel"):
        t.append(f"\n## Was wird gefördert\n\n**{extra['untertitel']}** [S, ungeprüft]\n\n" + _absatz(prog.beschreibung, "S"))
    else:
        t.append("\n## Was wird gefördert\n\n" + _absatz(prog.beschreibung, "S"))
    t.append("\n## Antragsberechtigte\n\n" + _absatz(extra.get("zuwendungsempfaenger"), "S"))
    if extra.get("antragsweg") == "ueber_kommune":
        t.append("\n" + textwrap.fill(extra.get("antragsweg_hinweis", ""), width=BREITE) + " [S, Entscheidung Fachbereich 2026-08-28]\n")
    t.append("\n## Voraussetzungen\n\n" + _absatz(extra.get("voraussetzungen"), "S"))
    t.append("\n## Ausschlüsse\n\n<!-- TODO aus Richtlinie (Teil „nicht zuwendungsfähig“) und Bekanntmachungen. -->\n")
    t.append("\n## Konditionen\n\n" + _absatz(extra.get("konditionen"), "S"))
    t.append("\n## Bewertungskriterien\n\n<!-- TODO: Bewertungsmatrix oder Bekanntmachung; sonst „keine veröffentlicht“. -->\n")
    frist = extra.get("bewerbungsfrist_text")
    fristzeile = f"Fristangabe der SAB-Seite: „{frist}“ [S, ungeprüft]\n\n" if frist else ""
    t.append("\n## Fristen und Antragsweg\n\n" + fristzeile + _absatz(extra.get("antragstellung"), "S"))
    t.append("\n## Aktualität\n\n" + _absatz(extra.get("rechtsgrundlagen"), "S")
             + (f"\nKI-Anmerkung der Extraktion: {extra['ki_anmerkung']} [Pipeline]\n" if extra.get("ki_anmerkung") else ""))
    t.append("\n## Dubletten (nur Nennung)\n\n")
    if dubletten:
        t.append("Automatisch ermittelte Kandidaten (Kosinus ≥ 0,75), Inhalt nicht verwendet, Zuordnung prüfen:\n\n")
        for d in dubletten:
            t.append(f"- {d.quelle}: {d.name} ({d.cos:.2f})\n")
    else:
        t.append("Keine Kandidaten ≥ 0,75 Kosinus in anderen Quellen.\n")
    t.append("\n## Belege\n\nSiehe Frontmatter; `abgerufen` beim Kuratieren setzen.\n")
    t.append(
        "\n## Prüfprotokoll\n\n"
        "| Nr. | Frage                                                   | Befund | Prüfer | Datum |\n"
        "|-----|---------------------------------------------------------|--------|--------|-------|\n"
        "| P1  | Zahlen wörtlich wie Ursprungsquelle?                    |        |        |       |\n"
        "| P2  | Antragsberechtigung vollständig, nicht erweitert?       |        |        |       |\n"
        "| P3  | Fehlender Ausschluss?                                   |        |        |       |\n"
        "| P4  | Neuere Bekanntmachung oder Änderung?                    |        |        |       |\n"
        "| P5  | Aussage im Angebotstext ohne Quelle?                    |        |        |       |\n"
        "| P6  | Themenfelder/Zielgruppen nur Taxonomiewerte und belegt? |        |        |       |\n"
    )
    return "".join(t)


def _frontmatter_feld(md: Path, feld: str, tiefe: int = 100) -> str | None:
    for zeile in md.read_text(encoding="utf-8").splitlines()[:tiefe]:
        if zeile.startswith(feld + ":"):
            roh = zeile.split(":", 1)[1].strip()
            # Quoted zuerst: ein „#“ im Wert (URL-Anker) ist kein Kommentar, \" kein Stringende
            quoted = re.match(r'"((?:[^"\\]|\\.)*)"', roh)
            if quoted:
                return quoted.group(1).replace('\\"', '"') or None
            wert = roh.split("#", 1)[0].strip()
            return wert if wert not in ("", "null") else None
    return None


def _sensor_url(md: Path) -> str | None:
    """Liest `sensor.url` (SAB-Adresse) aus dem Frontmatter — stabiler Schlüssel je Programm."""
    im_sensor = False
    for zeile in md.read_text(encoding="utf-8").splitlines()[:120]:
        if zeile.startswith("sensor:"):
            im_sensor = True
            continue
        if im_sensor and zeile.startswith("  url:"):
            return zeile.split(":", 1)[1].split("#", 1)[0].strip().strip('"')
        if im_sensor and not zeile.startswith("  "):
            im_sensor = False
    return None


def _setze_kategorie(md: Path, kategorie: str, heute: str) -> bool:
    """Schreibt `kategorie:` hinter `ebene:` ins Frontmatter, falls noch nicht vorhanden."""
    text = md.read_text(encoding="utf-8")
    if re.search(r"^kategorie:", text, re.M):
        return False
    neu, n = re.subn(r"^(ebene:.*)$", rf"\1\nkategorie: {_y(kategorie)}   # vorläufig, automatisch {heute}", text, count=1, flags=re.M)
    if n == 0:
        log.warning("kein `ebene:` in %s — Kategorie nicht gesetzt", md.name)
        return False
    md.write_text(neu, encoding="utf-8")
    return True


def schreibe_kategorien() -> None:
    """Ordnet jeder Datei (bzw. jedem Master) über die SAB-URL die vorläufige Kategorie zu."""
    heute = date.today().isoformat()
    with SessionLocal() as db:
        quelle = db.execute(select(Quelle).where(Quelle.name.ilike(QUELLE_MUSTER))).scalar_one()
        url_zu_name = {
            p.quellen_url: p.name
            for p in db.execute(select(Foerderprogramm).where(Foerderprogramm.quellen_id == quelle.id)).scalars()
        }
    fehlend = set(_KATEGORIE_JE_PROGRAMM) - set(url_zu_name.values())
    if fehlend:
        log.warning("Kategorie-Schlüssel ohne DB-Treffer: %s", sorted(fehlend))
    gesetzt, ohne = 0, []
    for md in sorted(ZIEL.rglob("*.md")):
        if md.name == "_INDEX.md" or (md.parent != ZIEL and not md.name.startswith("_master")):
            continue
        name = url_zu_name.get(_sensor_url(md) or "")
        kategorie = _KATEGORIE_JE_PROGRAMM.get(name or "")
        if kategorie is None:
            ohne.append(md.name if md.parent == ZIEL else md.parent.name)
            continue
        if _setze_kategorie(md, kategorie, heute):
            gesetzt += 1
    log.info("Kategorie gesetzt: %d Dateien; ohne Zuordnung: %s", gesetzt, ohne or "keine")


def schreibe_index() -> None:
    zeilen = [
        "# Kuratierte Programme Sachsen — Übersicht\n",
        f"*Erzeugt von `scripts/kuratiert_skelett_sab.py --index` am {date.today().isoformat()}. Status: "
        "Skelett = nur Crawler-Texte · Entwurf = kuratiert, ungeprüft · geprüft = `geprueft_von` gesetzt. "
        "Kategorie = Einordnung aus Frontmatter `kategorie` (Skelett vorläufig, beim Kuratieren bestätigt), Reihenfolge: "
        + " → ".join(KATEGORIEN) + ".*\n",
        "| Kategorie | Datei | Programm | kanonische Quelle | Status |",
        "|-----------|-------|----------|-------------------|--------|",
    ]
    eintraege: list[tuple[str, str, str, str, str]] = []
    for md in sorted(ZIEL.rglob("*.md")):
        if md.name == "_INDEX.md":
            continue
        if md.name.startswith("_master"):
            titel = _frontmatter_feld(md, "titel") or md.parent.name
            eintraege.append((_frontmatter_feld(md, "kategorie") or "—", f"`{md.parent.name}/` (Master + {len(list(md.parent.glob('[a-z]*.md')))} Teile)", titel, _frontmatter_feld(md, "quellen_url") or "", _status(md)))
            continue
        if md.parent != ZIEL:
            continue  # Teil-Dateien laufen über den Master
        eintraege.append((_frontmatter_feld(md, "kategorie") or "—", f"`{md.name}`", _frontmatter_feld(md, "titel") or md.stem, _frontmatter_feld(md, "quellen_url") or "", _status(md)))
    rang = {k: i for i, k in enumerate(KATEGORIEN)}
    eintraege.sort(key=lambda e: (rang.get(e[0], len(KATEGORIEN)), e[1].lower()))
    for kategorie, datei, titel, url, status in eintraege:
        zeilen.append(f"| {kategorie} | {datei} | {titel} | {url} | {status} |")
    zaehler = {s: sum(1 for e in eintraege if e[4] == s) for s in ("Skelett", "Entwurf", "geprüft")}
    zeilen.append(f"\n**{len(eintraege)} Einträge** — Skelett {zaehler['Skelett']} · Entwurf {zaehler['Entwurf']} · geprüft {zaehler['geprüft']}\n")
    zeilen.append("| Kategorie | Einträge | Skelett | Entwurf | geprüft |")
    zeilen.append("|-----------|---------:|--------:|--------:|--------:|")
    for k in list(KATEGORIEN) + ["—"]:
        je = [e for e in eintraege if e[0] == k]
        if je:
            zeilen.append(f"| {k} | {len(je)} | {sum(1 for e in je if e[4] == 'Skelett')} | {sum(1 for e in je if e[4] == 'Entwurf')} | {sum(1 for e in je if e[4] == 'geprüft')} |")
    INDEX.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    log.info("Index geschrieben: %s (%d Einträge)", INDEX, len(eintraege))


def _status(md: Path) -> str:
    if _frontmatter_feld(md, "geprueft_von"):
        return "geprüft"
    kuratiert = _frontmatter_feld(md, "kuratiert_von") or ""
    return "Skelett" if kuratiert.startswith("Skelett-Skript") else "Entwurf"


def main() -> None:
    ap = argparse.ArgumentParser(description="Skelett-Dateien für die SAB-Kuratierung (D-21)")
    ap.add_argument("--apply", action="store_true", help="Dateien schreiben (Standard: Vorschau)")
    ap.add_argument("--index", action="store_true", help="nur _INDEX.md neu erzeugen")
    ap.add_argument("--kategorien", action="store_true",
                    help="vorläufige Kategorie ins Frontmatter aller Dateien schreiben (fehlende), dann Index")
    ap.add_argument("--nur", help="nur Programme, deren Name diesen Text enthält (case-insensitive)")
    args = ap.parse_args()

    if args.kategorien:
        schreibe_kategorien()
        schreibe_index()
        return
    if args.index:
        schreibe_index()
        return

    ZIEL.mkdir(parents=True, exist_ok=True)
    vorhanden = _vorhandene_sab_urls()
    heute = date.today().isoformat()
    neu, uebersprungen = 0, 0

    with SessionLocal() as db:
        quelle = db.execute(select(Quelle).where(Quelle.name.ilike(QUELLE_MUSTER))).scalar_one()
        programme = db.execute(
            select(Foerderprogramm)
            .where(Foerderprogramm.quellen_id == quelle.id, Foerderprogramm.url_aktiv.is_(True))
            .order_by(Foerderprogramm.name)
        ).scalars().all()
        log.info("SAB-Programme aktiv: %d", len(programme))

        for prog in programme:
            if args.nur and args.nur.lower() not in prog.name.lower():
                continue
            if prog.quellen_url in vorhanden:
                log.info("übersprungen (schon kuratiert): %s", prog.name[:70])
                uebersprungen += 1
                continue
            extra = dict(prog.begleitdokumente or {})
            dubletten = _dubletten(db, prog)
            # Namenskollision (zwei Programme, gleicher gekürzter Slug): Suffix statt Überspringen.
            # Gleiche URL ist oben schon über `vorhanden` abgefangen.
            slug = _slug(prog.name)
            pfad = ZIEL / f"{slug}.md"
            n = 1
            while pfad.exists():
                n += 1
                pfad = ZIEL / f"{slug}-{n}.md"
            inhalt = _frontmatter(prog, extra, dubletten, heute) + _koerper(prog, extra, dubletten)
            if args.apply:
                pfad.write_text(inhalt, encoding="utf-8")
            log.info("%s %s  (Dubletten-Kandidaten: %d, REVOSax: %s)",
                     "geschrieben" if args.apply else "würde schreiben", pfad.name, len(dubletten),
                     "ja" if extra.get("richtlinien_links") else "nein")
            neu += 1

    log.info("Ergebnis: %d %s, %d übersprungen%s", neu, "geschrieben" if args.apply else "in Vorschau",
             uebersprungen, "" if args.apply else "  (--apply zum Schreiben)")
    if args.apply:
        schreibe_index()


if __name__ == "__main__":
    main()
