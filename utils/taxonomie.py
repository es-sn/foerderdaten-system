"""Kontrollierte Taxonomie der Themenfelder — eine Quelle der Wahrheit.

Hintergrund (Fix B): Die Förderprogramm-Tags entstanden früher per qwen-Freitext
(ungeprüft) → 142 verschiedene Werte in der DB, die mit den Suchprofil-Tags nicht
zusammenpassten. Da beide Seiten in Matching-Stufe 2 per Jaccard verglichen werden,
scheiterte die exakte Übereinstimmung systematisch (Wurzelursache von Befund M1).

Dieses Modul definiert das kanonische Set EINMAL und stellt eine deterministische
Normierung bereit (Synonym-Mapping, kein LLM), die sowohl beim Crawler-Mapping der
DSEE-Engagementbereiche als auch bei der einmaligen Re-Normierung des Bestands
(Suchprofile, Organisationen) genutzt wird.

Granularität — von der Quelle beantwortet: Das Set sind die 14 DSEE-Engagementbereiche
verbatim (siehe THEMENFELDER), die DSEE bereits strukturiert je Programm liefert. Das
löst das frühere hand-gepflegte Set (vormals 11 Werte) ab und macht die Granularität
zur Quell-Entscheidung statt zur offenen Pilot-Frage.

Zwei DSEE-Bereiche tragen ein Komma im NAMEN ("Kultur, Medien und Musik" sowie
"Umwelt-/Naturschutz, Klimaschutz und Tierschutz") und bleiben EIN Wert. Sie waren früher
fälschlich in vier Einzelwerte gespalten — ein Artefakt des Komma-CSV-Splits im DSEE-Crawler.
Der Split bleibt, aber _SYNONYME falten beide Fragmente verlustfrei auf den Kombiwert zurück
(normalisiere_themenfelder dedupliziert). Korrektur am 2026-06-15 (16 → 14).
"""
from collections.abc import Iterable

# Kanonisches Themenfeld-Vokabular = DSEE-Engagementbereiche (verbatim, Stand 2026-06-15).
# Quelle ist die Wahrheit: DSEE liefert diese 14 Kategorien strukturiert je Programm.
# "Sonstiges" (DSEE-Sammelbucket) wird bewusst verworfen. Gesundheit/Senioren/Integration
# existieren bei DSEE NICHT als eigene Bereiche — daher hier nicht enthalten (vorher qwen-Freitext).
# Zwei Bereiche tragen ein Komma im Namen und bleiben EIN Wert (siehe Modul-Docstring).
THEMENFELDER: tuple[str, ...] = (
    "Kinder und Jugendliche",
    "Soziales",
    "Bildung",
    "Sport und Bewegung",
    "Kultur, Medien und Musik",
    "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "Wissenschaft und Forschung",
    "Entwicklungszusammenarbeit",
    "Bildung für nachhaltige Entwicklung",
    "Bauten und Denkmalschutz",
    "Migration",
    "Bevölkerungs- und Katastrophenschutz",
    "Digitalisierung",
)
THEMENFELDER_SET: frozenset[str] = frozenset(THEMENFELDER)

# Für Prompt-Injektion ("Liste aus genau diesen Werten: ...") — nie hardcoden.
# Separator " | " (nicht Komma!), weil zwei Werte selbst ein Komma enthalten — sonst
# läse das LLM die Kombibereiche als getrennte Optionen.
THEMENFELDER_PROMPT: str = " | ".join(THEMENFELDER)

# {kanonisch.lower(): kanonisch} für case-insensitiven Exakt-Treffer.
_KANONISCH_LOWER: dict[str, str] = {t.lower(): t for t in THEMENFELDER}

# Synonym-Mapping {freitext.lower(): kanonisch}. Die DSEE-Engagementbereiche werden bereits
# per Exakt-Treffer erkannt; dieses Mapping deckt v. a. die ALTEN 11er-Namen, Kurzformen und
# englische Begriffe ab (Suchprofil-Ableitung, Org-Autofill, künftige Roh-Quellen).
# "Gesundheit"/"Senioren" werden bewusst NICHT gemappt → verworfen (DSEE kennt sie nicht).
# Unzuordenbare Werte fallen weg — Fix A (Stufe 2 ohne Tor) fängt sie semantisch.
_SYNONYME: dict[str, str] = {
    # → Kinder und Jugendliche
    "jugend": "Kinder und Jugendliche", "kinder": "Kinder und Jugendliche",
    "jugendliche": "Kinder und Jugendliche", "kinder und jugend": "Kinder und Jugendliche",
    "jugendhilfe": "Kinder und Jugendliche", "jugendarbeit": "Kinder und Jugendliche",
    "kinder- und jugendhilfe": "Kinder und Jugendliche",
    "kinder- und jugendarbeit": "Kinder und Jugendliche",
    "jugendförderung": "Kinder und Jugendliche", "kinderrechte": "Kinder und Jugendliche",
    # → Sport und Bewegung
    "sport": "Sport und Bewegung", "jugendsport": "Sport und Bewegung",
    "bewegung": "Sport und Bewegung",
    # → Umwelt-/Naturschutz, Klimaschutz und Tierschutz (DSEE-Kombibereich; die zwei
    #   CSV-Split-Fragmente falten verlustfrei auf den Kombiwert zurück)
    "umwelt-/naturschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "klimaschutz und tierschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "umwelt": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "naturschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "umweltschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "ökologie": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "natur": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "biodiversität": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "umweltbildung": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "klimaschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "klima": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "tierschutz": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "tierwohl": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "tierrechte": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "energie": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    # → Bildung
    "berufsbildung": "Bildung", "leseförderung": "Bildung", "medienbildung": "Bildung",
    "volksbildung": "Bildung", "erziehung": "Bildung", "weiterbildung": "Bildung",
    # → Bildung für nachhaltige Entwicklung
    "nachhaltigkeit": "Bildung für nachhaltige Entwicklung",
    "bne": "Bildung für nachhaltige Entwicklung",
    # → Wissenschaft und Forschung
    "wissenschaft": "Wissenschaft und Forschung", "forschung": "Wissenschaft und Forschung",
    "forschung und wissenschaft": "Wissenschaft und Forschung",
    # → Kultur, Medien und Musik (DSEE-Kombibereich; CSV-Split-Fragmente falten zurück)
    "kultur": "Kultur, Medien und Musik", "medien und musik": "Kultur, Medien und Musik",
    "kunst": "Kultur, Medien und Musik", "kunst und kultur": "Kultur, Medien und Musik",
    "heimatpflege": "Kultur, Medien und Musik", "heimatkunde": "Kultur, Medien und Musik",
    "musik": "Kultur, Medien und Musik", "medien": "Kultur, Medien und Musik",
    # → Bauten und Denkmalschutz
    "denkmalschutz": "Bauten und Denkmalschutz", "denkmalpflege": "Bauten und Denkmalschutz",
    # → Migration (DSEE-Bereich; deckt auch das alte "Integration" ab)
    "integration": "Migration", "interkulturelles": "Migration",
    "geflüchtete": "Migration", "flüchtlinge": "Migration", "antirassismus": "Migration",
    "völkerverständigung": "Migration",
    # → Entwicklungszusammenarbeit
    "entwicklungshilfe": "Entwicklungszusammenarbeit",
    "internationales": "Entwicklungszusammenarbeit",
    # → Bevölkerungs- und Katastrophenschutz
    "katastrophenschutz": "Bevölkerungs- und Katastrophenschutz",
    "katastrophenhilfe": "Bevölkerungs- und Katastrophenschutz",
    "zivilschutz": "Bevölkerungs- und Katastrophenschutz",
    # → Engagement für gesellschaftlichen Zusammenhalt/ Demokratie
    "demokratie": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "demokratieförderung": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "demokratiebildung": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "politische bildung": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "civic education": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "ehrenamt": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "engagement": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "bürgerschaftliches engagement": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "zivilgesellschaft": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "gesellschaftlicher zusammenhalt": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "menschenrechte": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    "partizipation": "Engagement für gesellschaftlichen Zusammenhalt/ Demokratie",
    # → Digitalisierung
    "digitale transformation": "Digitalisierung", "digitales leben": "Digitalisierung",
    "technik": "Digitalisierung", "innovation": "Digitalisierung",
    "datensicherheit": "Digitalisierung",
}


def normalisiere_themenfelder(roh: Iterable[str]) -> list[str]:
    """Bildet beliebige (Freitext-)Themenfelder auf das kanonische Set ab.

    Reihenfolge: case-insensitiver Exakt-Treffer → Synonym-Mapping → verwerfen.
    Dedupliziert unter Erhalt der Reihenfolge. Unzuordenbare Werte fallen weg.
    """
    ergebnis: list[str] = []
    for wert in roh:
        if not isinstance(wert, str):
            continue
        key = wert.strip().lower()
        kanonisch = _KANONISCH_LOWER.get(key) or _SYNONYME.get(key)
        if kanonisch and kanonisch not in ergebnis:
            ergebnis.append(kanonisch)
    return ergebnis


# ── Förderarten: geteiltes Vokabular für Korpus- und Such-Seite ───────────────
# Bisher liefen zwei Listen auseinander (Auffälligkeit 2 der Prompt-Analyse): die
# Korpus-Seite (Extraktion/Vorqualifizierung — was ein Programm BIETET) kannte
# Beratung/Stipendium/Preisgelder, die Such-Seite (Suchprofil-/Projektideen-Ableitung
# — wonach gesucht wird) kannte Aktionsfonds/Preis. Da beide Seiten verglichen werden
# können, ist die Vereinigung das kanonische Set. "Preis" und "Preisgelder" meinen
# dasselbe → auf "Preisgelder" gefaltet (der Begriff, den der Korpus-Bestand nutzt).
FOERDERARTEN: tuple[str, ...] = (
    "Zuschuss",
    "Aktionsfonds",
    "Darlehen",
    "Sachleistung",
    "Beratung",
    "Stipendium",
    "Preisgelder",
)
FOERDERARTEN_SET: frozenset[str] = frozenset(FOERDERARTEN)

# Für Prompt-Injektion ("Wähle aus genau diesen Werten: ...") — nie hardcoden.
FOERDERARTEN_PROMPT: str = ", ".join(FOERDERARTEN)

_FOERDERARTEN_KANONISCH_LOWER: dict[str, str] = {f.lower(): f for f in FOERDERARTEN}

# Synonym-Faltung {freitext.lower(): kanonisch}. Wichtigster Fall: "Preis" (Such-Seite)
# → "Preisgelder" (Korpus-Seite). Deckt zusätzlich gängige Freitext-Varianten ab, damit
# Altbestand re-normiert werden kann. Unzuordenbare Werte fallen weg.
_FOERDERARTEN_SYNONYME: dict[str, str] = {
    "preis": "Preisgelder", "preisgeld": "Preisgelder", "förderpreis": "Preisgelder",
    "kredit": "Darlehen",
    "sachleistungen": "Sachleistung", "sachmittel": "Sachleistung",
    "sachbeihilfe": "Sachleistung", "sachbeihilfen": "Sachleistung",
    "zuwendung": "Zuschuss", "beihilfe": "Zuschuss", "beihilfen": "Zuschuss",
    "stipendien": "Stipendium",
    "fonds": "Aktionsfonds",
}


def normalisiere_foerderarten(roh: Iterable[str]) -> list[str]:
    """Bildet beliebige Förderart-Bezeichnungen auf das kanonische Set ab.

    Reihenfolge wie bei normalisiere_themenfelder: case-insensitiver Exakt-Treffer
    → Synonym-Mapping → verwerfen. Dedupliziert unter Erhalt der Reihenfolge.
    """
    ergebnis: list[str] = []
    for wert in roh:
        if not isinstance(wert, str):
            continue
        key = wert.strip().lower()
        kanonisch = _FOERDERARTEN_KANONISCH_LOWER.get(key) or _FOERDERARTEN_SYNONYME.get(key)
        if kanonisch and kanonisch not in ergebnis:
            ergebnis.append(kanonisch)
    return ergebnis


# ── Zielgruppen: zwei getrennte Achsen (Fix C) ────────────────────────────────
# Das Feld "zielgruppen" mischte bisher zwei Dinge: WER beantragen darf (Org-Typ)
# und WEM das Programm nützt (Demografie). Nur der Org-Typ ist eine Berechtigungs-
# Bedingung und darf in Matching-Stufe 1 (Hartfilter) nach Rechtsform ausschließen.
# Demografie-Tags (Jugendliche, Senioren …) dürfen NIE einen Antragsteller wegen
# seiner Rechtsform ausschließen — sonst werden Programme "für Jugendliche" für
# jeden Verein unsichtbar (gemessen: 106 Programme fälschlich ausgeschlossen).

# Kanonische Antragsberechtigten-Typen (Org-Typ-Achse — die EINZIGE filternde Achse).
ANTRAGSBERECHTIGTE: tuple[str, ...] = (
    "Vereine", "Gemeinnützige Organisationen", "Stiftungen", "Unternehmen",
    "Kommunen", "Schulen", "Verbände", "Bildungseinrichtungen",
    "Forschungseinrichtungen", "Religionsgemeinschaften", "Initiativen", "Privatpersonen",
)
ANTRAGSBERECHTIGTE_SET: frozenset[str] = frozenset(ANTRAGSBERECHTIGTE)

# Kanonische Demografie-Zielgruppen (nicht filternd; nur Info + KI-Reranking-Kontext).
ZIELGRUPPEN_DEMOGRAFIE: tuple[str, ...] = (
    "Kinder", "Jugendliche", "Kinder und Jugendliche", "Junge Erwachsene",
    "Erwachsene", "Senioren", "Familien", "Menschen mit Behinderung",
    "Geflüchtete", "Menschen mit Migrationshintergrund", "Benachteiligte",
    "Menschen in Not", "Sportler", "Ehrenamtliche", "Alle Altersgruppen",
)

_ZIELGRUPPEN_KANONISCH_LOWER: dict[str, str] = {
    z.lower(): z for z in (*ANTRAGSBERECHTIGTE, *ZIELGRUPPEN_DEMOGRAFIE)
}

# Synonym-Faltung {freitext.lower(): kanonisch} — Org-Typ-Einträge sind kritisch
# für den Filter, Demografie-Einträge nur kosmetisch.
_ZIELGRUPPEN_SYNONYME: dict[str, str] = {
    # → Org-Typ
    "verein": "Vereine", "eingetragene vereine": "Vereine", "e.v.": "Vereine",
    "sportvereine": "Vereine", "sportverein": "Vereine",
    "gemeinnützige organisationen": "Gemeinnützige Organisationen",
    "organisationen": "Gemeinnützige Organisationen",
    "non-profit-organisationen": "Gemeinnützige Organisationen",
    "zivilgesellschaftliche organisationen": "Gemeinnützige Organisationen",
    "zivilgesellschaft": "Gemeinnützige Organisationen",
    "stiftung": "Stiftungen",
    "ggmbhs": "Unternehmen", "ggmbh": "Unternehmen", "gug": "Unternehmen",
    "gmbh": "Unternehmen", "unternehmen": "Unternehmen",
    "körperschaften des öffentlichen rechts": "Kommunen", "kommune": "Kommunen",
    "kirchengemeinden": "Religionsgemeinschaften", "kirche": "Religionsgemeinschaften",
    "bürgerinitiativen": "Initiativen",
    "einzelpersonen": "Privatpersonen", "natürliche personen": "Privatpersonen",
    "privatperson": "Privatpersonen",
    # → Demografie
    "kindern": "Kinder",
    "jugend": "Jugendliche", "jugendlicher": "Jugendliche",
    "kindern und jugendlichen": "Kinder und Jugendliche",
    "nachwuchssportler": "Sportler",
    "eltern": "Familien",
    "geflüchtete": "Geflüchtete", "flüchtlinge": "Geflüchtete",
    "menschen mit migrationshintergrund": "Menschen mit Migrationshintergrund",
}


def normalisiere_zielgruppen(roh: Iterable[str]) -> list[str]:
    """Faltet bekannte Zielgruppen-Synonyme auf kanonische Werte (beide Achsen).

    Anders als bei Themenfeldern werden UNBEKANNTE Werte BEHALTEN (nur getrimmt),
    nicht verworfen — Demografie ist eine offene Achse und filtert ohnehin nicht.
    Sehr lange Werte (>60 Zeichen, vermutlich ganze Sätze) werden verworfen.
    Dedupliziert unter Erhalt der Reihenfolge.
    """
    ergebnis: list[str] = []
    for wert in roh:
        if not isinstance(wert, str) or not wert.strip():
            continue
        clean = wert.strip()
        if len(clean) > 60:  # offensichtliche Freitext-Sätze, keine Zielgruppe
            continue
        key = clean.lower()
        kanonisch = _ZIELGRUPPEN_KANONISCH_LOWER.get(key) or _ZIELGRUPPEN_SYNONYME.get(key) or clean
        if kanonisch not in ergebnis:
            ergebnis.append(kanonisch)
    return ergebnis


# ── Regionen: Bundesländer + bundesweit ───────────────────────────────────────
# Zwei verwandte, aber NICHT gleiche Mengen:
#   BUNDESLAENDER — die 16 Länder pur. Für den exakten Bundesland-Filter der
#     Förderprogramm-Liste; "bundesweit" ist KEIN Bundesland und gehört nicht hinein.
#   REGIONEN — Auswahl-/Validierungsmenge für das Feld "region" in Org-Profil und
#     Suchprofil (KI-Autofill, Suchprofil-Ableitung): dort ist "bundesweit" ein
#     gültiger Wert (= überregionale Förderung).
BUNDESLAENDER: tuple[str, ...] = (
    "Baden-Württemberg",
    "Bayern",
    "Berlin",
    "Brandenburg",
    "Bremen",
    "Hamburg",
    "Hessen",
    "Mecklenburg-Vorpommern",
    "Niedersachsen",
    "Nordrhein-Westfalen",
    "Rheinland-Pfalz",
    "Saarland",
    "Sachsen",
    "Sachsen-Anhalt",
    "Schleswig-Holstein",
    "Thüringen",
)
REGIONEN: tuple[str, ...] = ("bundesweit", *BUNDESLAENDER)
REGIONEN_SET: frozenset[str] = frozenset(REGIONEN)

# Für Prompt-Injektion ("Genau eines von: ...") — nie hardcoden.
REGIONEN_PROMPT: str = ", ".join(REGIONEN)

_REGIONEN_KANONISCH_LOWER: dict[str, str] = {r.lower(): r for r in REGIONEN}
# Deckungsgleich mit _BUNDESWEIT_VARIANTEN in api/matching/engine.py — das Matching behandelt
# beide Werte schon immer als bundesweit, die Faltung ändert also kein Ergebnis.
_REGIONEN_SYNONYME: dict[str, str] = {"deutschland": "bundesweit", "germany": "bundesweit"}


def normalisiere_region(roh: Iterable[str]) -> list[str]:
    """Faltet die Schreibweise auf den kanonischen Wert aus REGIONEN (D-11 Zweig 1).

    Unbekannte Werte (europaweit, Städte, Neue Bundesländer) werden BEHALTEN, nur getrimmt:
    ob sie auf bundesweit, ein Bundesland oder einen neuen Taxonomiewert gehören, ist
    nicht entschieden (D-11 Zweig 2). Verwerfen würde die Information vernichten.
    Dedupliziert unter Erhalt der Reihenfolge.
    """
    ergebnis: list[str] = []
    for wert in roh:
        if not isinstance(wert, str) or not wert.strip():
            continue
        clean = wert.strip()
        key = clean.lower()
        kanonisch = _REGIONEN_KANONISCH_LOWER.get(key) or _REGIONEN_SYNONYME.get(key) or clean
        if kanonisch not in ergebnis:
            ergebnis.append(kanonisch)
    return ergebnis


# Rechtsform → kompatible Antragsberechtigten-Typen (kanonisch). "sonstige" = alle.
# "Privatpersonen" liegt bei e_v/informell mit drin, weil eine Beraterin/Ehrenamtliche
# eines Vereins realistisch auch Einzelpersonen-Förderungen (Ehrenamtspreise, Stipendien)
# sehen soll. Ohne diese Zuordnung fielen 27 Programme, die NUR "Privatpersonen" als
# antragsberechtigt nennen (v.a. Engagementpreise), bei JEDER Org durch den Hartfilter
# (Stufe 1) — sie nennen einen Org-Typ, den sonst keine Rechtsform abdeckt. Bei gGmbH/
# gUG/Stiftung bewusst NICHT aufgenommen (passt fachlich nicht).
RECHTSFORM_ZU_ANTRAGSBERECHTIGTE: dict[str, list[str]] = {
    "e_v": ["Vereine", "Gemeinnützige Organisationen", "Verbände", "Initiativen", "Privatpersonen"],
    "ggmbh": ["Unternehmen", "Gemeinnützige Organisationen"],
    "gug": ["Unternehmen", "Gemeinnützige Organisationen"],
    "stiftung": ["Stiftungen", "Gemeinnützige Organisationen"],
    "informell": ["Initiativen", "Gemeinnützige Organisationen", "Privatpersonen"],
    "sonstige": list(ANTRAGSBERECHTIGTE),
}


# ── Antragsteller-Typ: die fachliche Achse "wer stellt die Anfrage" (B-09/AP-24) ──────
# Das fachliche Konzept (§1) kennt drei Antragsteller-Gruppen. "rechtsform" beantwortet
# nur "Rechtsform einer Organisation" — Ehrenamtliche (natürliche Personen) und lose
# Initiativen passen nicht darauf. Diese Achse liegt auf anfragen/suchprofile (NICHT auf
# organisations) und steuert den Hartfilter primär: so kann eine Anfrage OHNE verknüpfte
# Organisation korrekt nach Antragsberechtigten filtern (Matching-Anker entkoppelt).
ANTRAGSTELLER_TYPEN: tuple[str, ...] = ("organisation", "ehrenamtlich", "initiative")

# Antragsteller-Typ → kompatible Antragsberechtigten-Typen (kanonisch, Org-Typ-Achse).
# "organisation" fehlt bewusst: es delegiert im Matching an RECHTSFORM_ZU_ANTRAGSBERECHTIGTE
# (braucht die Rechtsform der verknüpften Org zur Verfeinerung — ohne Org kein Filter).
ANTRAGSTELLER_TYP_ZU_ANTRAGSBERECHTIGTE: dict[str, list[str]] = {
    "ehrenamtlich": ["Privatpersonen"],
    "initiative": ["Initiativen", "Gemeinnützige Organisationen", "Privatpersonen"],
}
