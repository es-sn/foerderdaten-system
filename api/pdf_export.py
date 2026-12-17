"""PDF-Export für Eignungsprüfungs-Berichte im CI der Engagementstiftung Sachsen (AP-12).

CI-Farben der Stiftung:
  Sachsengrün  #008444  RGB(0, 132, 68)    — Primärfarbe, Header, linker Blockstreifen
  Offweiß      #F2F0FF  RGB(242, 240, 255) — Hintergrundboxen
  Obsidian     #030e0d  RGB(3, 15, 14)     — Haupttext
  Orange       #EF903E  RGB(239, 144, 62)  — Ampel: wahrscheinlich berechtigt
  Wassermelone #EF1F4E  RGB(239, 31, 78)   — Ampel: nicht berechtigt

Schrift: Helvetica (fpdf2 built-in, Latin-1) als Fallback.
  TODO: Atkinson Hyperlegible Next als TTF einbinden (font/AtkinsonHyperlegibleNext-*.ttf)
  und add_font() + set_font("AtkinsonHyperlegibleNext", ...) verwenden.

Logo: wird nur eingebunden, wenn `logo/essn_logo_rgb.png` vorhanden ist (im öffentlichen Repo nicht enthalten).
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fpdf import FPDF

from api.schemas.eignungspruefung import ProgrammEignung
from utils.claude_kosten import CLAUDE_MODELL

_LOGO_PFAD = str(Path(__file__).parent.parent / "logo" / "essn_logo_rgb.png")

_SACHSENGRUEN = (0, 132, 68)
_OFFWEISS = (242, 240, 255)
_OBSIDIAN = (3, 15, 14)
_GRAU = (110, 110, 110)
_HELLGRAU = (210, 210, 210)

_AMPEL_FARBEN = {
    "berechtigt": (0, 132, 68),
    "wahrscheinlich_berechtigt": (239, 144, 62),
    "nicht_berechtigt": (239, 31, 78),
    "datenluecke": (90, 110, 140),
    "nicht_geprueft": (110, 110, 110),
}
_AMPEL_LABEL = {
    "berechtigt": "Berechtigt",
    "wahrscheinlich_berechtigt": "Wahrscheinlich berechtigt",
    "nicht_berechtigt": "Nicht berechtigt",
    "datenluecke": "Datenlücke - Quelle prüfen",
    "nicht_geprueft": "Nicht geprüft",
}

# A-08: zweite Achse. Eigene Beschriftung, damit sie im Bericht nicht mit der Berechtigung
# verwechselt wird — „darf nicht" und „darf, passt aber nicht" sind verschiedene Aussagen.
_PASSUNG_LABEL = {
    "passt": "Passt zum Vorhaben",
    "teilweise": "Passt teilweise",
    "passt_nicht": "Passt nicht zum Vorhaben",
}
_PASSUNG_FARBEN = {
    "passt": (0, 132, 68),
    "teilweise": (239, 144, 62),
    "passt_nicht": (239, 31, 78),
}

_STATUS_LABEL = {
    "offen": "Antragstellung möglich",
    "geschlossen": "geschlossen",
    "unbekannt": "Status unbekannt",
}

# A-12 Teil 3: Sortierung der Blöcke. Die Reihenfolge, in der Claude antwortet, ist keine —
# ein "Nicht berechtigt" konnte oben stehen und den Bericht falsch eröffnen.
_AMPEL_REIHENFOLGE = {
    "berechtigt": 0, "wahrscheinlich_berechtigt": 1, "datenluecke": 2, "nicht_geprueft": 3, "nicht_berechtigt": 4,
}


def _anzeige_ampel(ergebnis: ProgrammEignung) -> str:
    """A-13: Eine Datenlücke ersetzt die Ampel — außer bei einem belegten Ausschluss, der steht fest."""
    if ergebnis.datenluecke and ergebnis.ampel != "nicht_berechtigt":
        return "datenluecke"
    return ergebnis.ampel

_HAFTUNGSHINWEIS = (
    "Diese Übersicht ist eine KI-gestützte Vorprüfung auf Grundlage öffentlich zugänglicher "
    "Programmdaten und der uns bekannten Angaben zu Ihrer Organisation. Sie ist weder eine "
    "Rechtsberatung noch eine Förderzusage. Maßgeblich ist immer der Richtlinientext des "
    "Fördergebers in seiner jeweils gültigen Fassung."
)


@dataclass(frozen=True)
class ProgrammStammdaten:
    """Kenndaten je Programm für den Bericht (A-12 Teil 1).

    Bewusst ein eigenes, flaches Objekt statt der ORM-Entität: Der PDF-Export soll nicht von
    `db.models` abhängen, und er füllt es aus der Datenbank — nicht aus dem Request-Body, damit
    ein Dokument, das das Haus verlässt, nicht auf Client-Angaben steht.
    """

    foerdergeber: str | None = None
    antragsstatus: str | None = None
    frist: date | None = None
    betrag_min: float | None = None
    betrag_max: float | None = None
    quellen_url: str | None = None
    antragsseite: str | None = None
    # A-12 Teil 3: Woher die Angaben stammen und wie alt sie sind.
    zuletzt_geprueft: date | None = None
    manuell_gepflegt: bool = False

# Helvetica (Latin-1): Umlaute ä/ö/ü/ß werden unterstützt.
# Nur echte Unicode-Zeichen (außerhalb Latin-1) ersetzen.
_UNICODE_ERSATZ = str.maketrans({
    "—": " - ",   # Em-Dash —
    "–": "-",     # En-Dash –
    "“": '"',     # "
    "”": '"',     # "
    "„": '"',     # „
    "‘": "'",     # '
    "’": "'",     # '
    "…": "...",   # …
    "·": "-",     # ·
    "€": "EUR",
    "→": "->",
})


def _s(text: str) -> str:
    """Ersetzt nicht-Latin-1-kompatible Unicode-Zeichen. Umlaute bleiben erhalten.

    Die Tabelle deckt die häufigen Fälle lesbar ab; alles Übrige wird zu „?". Claude-Begründungen
    sind freier Text — ein einziges unbekanntes Zeichen (etwa „€" in einer Betragsangabe) brach
    sonst den ganzen Export mit FPDFUnicodeEncodingException ab.
    """
    return text.translate(_UNICODE_ERSATZ).encode("latin-1", "replace").decode("latin-1")


_HEADER_H = 22  # Header-Höhe in mm


class _EignungsPDF(FPDF):
    # A-12 Teil 2: vom Adressaten gesetzt, bevor die erste Seite angelegt wird.
    dokument_titel = "Eignungsprüfungs-Bericht"
    fuss_hinweis = "Internes Dokument"

    def header(self):
        # Weißer Header-Bereich (Logo hat weißen Hintergrund)
        self.set_fill_color(255, 255, 255)
        self.rect(0, 0, 210, _HEADER_H, "F")

        # Logo links — Höhe 14 mm, Breite proportional
        if Path(_LOGO_PFAD).exists():
            self.image(_LOGO_PFAD, x=12, y=4, h=14)

        # Dokumenttitel rechts
        self.set_text_color(*_SACHSENGRUEN)
        self.set_font("Helvetica", "B", 9)
        self.set_xy(0, 6)
        self.cell(198, 5, _s(self.dokument_titel), align="R", ln=True)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*_GRAU)
        self.set_x(0)
        self.cell(198, 4, f"Erstellt: {date.today().strftime('%d.%m.%Y')}", align="R", ln=False)

        # Grüne Trennlinie unter dem Header
        self.set_draw_color(*_SACHSENGRUEN)
        self.set_line_width(0.6)
        self.line(0, _HEADER_H, 210, _HEADER_H)
        self.ln(_HEADER_H + 2)

    def footer(self):
        self.set_y(-13)
        self.set_draw_color(*_HELLGRAU)
        self.set_line_width(0.3)
        self.line(12, self.get_y(), 198, self.get_y())
        self.set_text_color(*_GRAU)
        self.set_font("Helvetica", "", 7)
        self.set_xy(12, self.get_y() + 2)
        fuss = f"Seite {self.page_no()}"
        if self.fuss_hinweis:
            fuss += f" | {self.fuss_hinweis}"
        self.cell(0, 4, _s(fuss), align="L")
        self.cell(0, 4, "Engagementstiftung Sachsen", align="R")


def erstelle_eignungspruefung_pdf(
    organisations_name: str,
    ergebnisse: list[ProgrammEignung],
    anfrage_anliegen: str | None = None,
    anfrage_projektidee: str | None = None,
    anfrage_betrag: float | None = None,
    anfrage_foerderarten: list[str] | None = None,
    anfrage_datum: str | None = None,
    stammdaten: dict[str, ProgrammStammdaten] | None = None,
    adressat: str = "intern",
    beraterin_name: str | None = None,
    beraterin_email: str | None = None,
) -> bytes:
    """Baut den Bericht. `stammdaten` je `programm_id` ergänzt Kenndaten und Links (A-12).

    `adressat` steuert, für wen das Dokument geschrieben ist: `intern` nennt Verfahren und Modell
    und trägt den Vermerk „Internes Dokument", `organisation` bekommt Anrede, Ansprechpartnerin,
    nächste Schritte und den Haftungshinweis — und verliert den internen Vermerk.
    """
    extern = adressat == "organisation"

    pdf = _EignungsPDF()
    if extern:
        pdf.dokument_titel = "Ergebnis Ihrer Förderberatung"
        pdf.fuss_hinweis = ""
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_margins(12, _HEADER_H + 4, 12)

    # A-12 Teil 3: Berechtigte zuerst; innerhalb einer Ampelfarbe bleibt Claudes Reihenfolge.
    ergebnisse = sorted(ergebnisse, key=lambda e: _AMPEL_REIHENFOLGE.get(_anzeige_ampel(e), 9))

    # Abschnittstitel
    pdf.set_x(12)
    pdf.set_text_color(*_SACHSENGRUEN)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "Eignungsprüfung Förderprogramme", ln=True)
    pdf.ln(1)

    if extern:
        pdf.set_x(12)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(186, 5, _s(
            "Sehr geehrte Damen und Herren,\n\n"
            "wir haben die unten aufgeführten Förderprogramme daraufhin geprüft, ob Ihre "
            "Organisation dort grundsätzlich antragsberechtigt ist. Bitte beachten Sie die "
            "genannten Fristen und lesen Sie vor einer Antragstellung den Richtlinientext des "
            "Fördergebers."
        ))
        pdf.ln(3)

    def _detail_zeile(label: str, wert: str) -> None:
        pdf.set_x(12)
        pdf.set_text_color(*_GRAU)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(35, 5, f"{label}:", ln=False)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(151, 5, _s(wert))

    _detail_zeile("Organisation", organisations_name)
    if anfrage_datum:
        try:
            from datetime import date as _date
            d = _date.fromisoformat(anfrage_datum[:10])
            _detail_zeile("Anfrage vom", d.strftime("%d.%m.%Y"))
        except ValueError:
            pass
    # A-12 Teil 3: nicht mehr bei 300 Zeichen abschneiden. Der Bericht dokumentiert, worauf das
    # Urteil beruht — ein halbes Anliegen dokumentiert nichts, und `multi_cell` bricht ohnehin um.
    if anfrage_anliegen:
        _detail_zeile("Anliegen", anfrage_anliegen)
    if anfrage_projektidee:
        _detail_zeile("Projektidee", anfrage_projektidee)
    if anfrage_betrag:
        _detail_zeile("Gewünschter Betrag", f"{anfrage_betrag:,.0f} EUR".replace(",", "."))
    if anfrage_foerderarten:
        _detail_zeile("Förderart-Wunsch", ", ".join(anfrage_foerderarten))
    # Die Ansprechpartnerin steht am Schluss bei den nächsten Schritten — dort wird sie gebraucht.
    if not extern:
        _detail_zeile("Verfahren", f"KI-gestützte Vorprüfung, Modell {CLAUDE_MODELL}")


    pdf.ln(2)
    pdf.set_draw_color(*_HELLGRAU)
    pdf.set_line_width(0.3)
    pdf.line(12, pdf.get_y(), 198, pdf.get_y())
    pdf.ln(6)

    # Zusammenfassung
    gesamt = len(ergebnisse)
    n_berechtigt = sum(1 for e in ergebnisse if _anzeige_ampel(e) == "berechtigt")
    n_wahrscheinlich = sum(1 for e in ergebnisse if _anzeige_ampel(e) == "wahrscheinlich_berechtigt")
    n_nicht = sum(1 for e in ergebnisse if _anzeige_ampel(e) == "nicht_berechtigt")
    n_luecke = sum(1 for e in ergebnisse if _anzeige_ampel(e) == "datenluecke")

    pdf.set_text_color(*_SACHSENGRUEN)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Zusammenfassung", ln=True)
    pdf.set_draw_color(*_SACHSENGRUEN)
    pdf.set_line_width(0.4)
    pdf.line(12, pdf.get_y(), 198, pdf.get_y())
    pdf.ln(3)

    pdf.set_text_color(*_OBSIDIAN)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(55, 5, f"Geprüfte Programme: {gesamt}", ln=False)
    _chip(pdf, f"Berechtigt: {n_berechtigt}", "berechtigt")
    pdf.set_x(pdf.get_x() + 3)
    _chip(pdf, f"Wahrscheinlich: {n_wahrscheinlich}", "wahrscheinlich_berechtigt")
    pdf.set_x(pdf.get_x() + 3)
    _chip(pdf, f"Nicht berechtigt: {n_nicht}", "nicht_berechtigt")
    if n_luecke:
        pdf.set_x(pdf.get_x() + 3)
        _chip(pdf, f"Datenlücke: {n_luecke}", "datenluecke")
    pdf.ln(7)

    # A-08: zweite Zeile für die Passungsachse, nur wenn das Modell sie geliefert hat.
    if any(e.passung for e in ergebnisse):
        pdf.set_x(12)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(55, 5, "davon zum Vorhaben:", ln=False)
        for wert, beschriftung in (("passt", "Passt"), ("teilweise", "Teilweise"), ("passt_nicht", "Passt nicht")):
            anzahl = sum(1 for e in ergebnisse if e.passung == wert)
            _chip(pdf, f"{beschriftung}: {anzahl}", wert)
            pdf.set_x(pdf.get_x() + 3)
        pdf.ln(7)

    # Einzelergebnisse
    pdf.set_text_color(*_SACHSENGRUEN)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Einzelergebnisse", ln=True)
    pdf.set_draw_color(*_SACHSENGRUEN)
    pdf.set_line_width(0.4)
    pdf.line(12, pdf.get_y(), 198, pdf.get_y())
    pdf.ln(5)

    for i, ergebnis in enumerate(ergebnisse, 1):
        _programm_block(pdf, i, ergebnis, (stammdaten or {}).get(str(ergebnis.programm_id)))

    if extern:
        _abschluss_extern(pdf, n_berechtigt + n_wahrscheinlich, beraterin_name, beraterin_email)

    return bytes(pdf.output())


def _abschluss_extern(
    pdf: _EignungsPDF, n_verfolgbar: int, beraterin_name: str | None, beraterin_email: str | None
) -> None:
    """Nächste Schritte und Haftungshinweis — nur im Bericht für die Organisation (A-12 Teil 2)."""
    pdf.ln(2)
    pdf.set_x(12)
    pdf.set_text_color(*_SACHSENGRUEN)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Ihre nächsten Schritte", ln=True)
    pdf.set_draw_color(*_SACHSENGRUEN)
    pdf.set_line_width(0.4)
    pdf.line(12, pdf.get_y(), 198, pdf.get_y())
    pdf.ln(3)

    schritte = [
        "Sehen Sie sich zuerst die als berechtigt gekennzeichneten Programme an."
        if n_verfolgbar
        else "Nach dieser Prüfung passt derzeit kein Programm zu Ihrem Vorhaben - "
             "sprechen Sie uns an, wir suchen weiter.",
        "Prüfen Sie die Frist, bevor Sie mit der Antragstellung beginnen.",
        "Lesen Sie den Richtlinientext - dort stehen die verbindlichen Voraussetzungen.",
        "Melden Sie sich bei Rückfragen bei uns, bevor Sie einen Antrag einreichen.",
    ]
    pdf.set_text_color(*_OBSIDIAN)
    pdf.set_font("Helvetica", "", 9)
    for schritt in schritte:
        pdf.set_x(14)
        pdf.cell(4, 5, "-", ln=False)
        pdf.multi_cell(180, 5, _s(schritt))

    if beraterin_name:
        pdf.ln(2)
        pdf.set_x(12)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        kontakt = f"{beraterin_name}, {beraterin_email}" if beraterin_email else beraterin_name
        pdf.multi_cell(186, 5, _s(f"Ihre Ansprechpartnerin: {kontakt}"))

    pdf.ln(4)
    pdf.set_fill_color(*_OFFWEISS)
    pdf.set_text_color(*_GRAU)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_x(12)
    pdf.multi_cell(186, 4, _s(_HAFTUNGSHINWEIS), fill=True)


def _chip(pdf: _EignungsPDF, text: str, ampel: str) -> None:
    farbe = _AMPEL_FARBEN.get(ampel) or _PASSUNG_FARBEN.get(ampel, _GRAU)
    x, y = pdf.get_x(), pdf.get_y()
    breite = pdf.get_string_width(text) + 6
    pdf.set_fill_color(*farbe)
    pdf.rect(x, y + 1, breite, 4, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 7)
    pdf.set_xy(x + 2, y)
    pdf.cell(breite - 2, 6, text, ln=False)
    pdf.set_xy(x + breite + 1, y)
    pdf.set_text_color(*_OBSIDIAN)
    pdf.set_font("Helvetica", "", 9)


def _euro(betrag: float) -> str:
    return f"{betrag:,.0f}".replace(",", ".") + " EUR"


def _betrag_text(min_: float | None, max_: float | None) -> str | None:
    if min_ and max_:
        return f"{_euro(min_)} - {_euro(max_)}"
    if min_:
        return f"ab {_euro(min_)}"
    if max_:
        return f"bis {_euro(max_)}"
    return None


def _frist_text(frist: date | None) -> str:
    """Frist mit Restlaufzeit (B-14 Teil 1).

    Der Bericht wird ausgedruckt und liegt dann Tage später auf dem Tisch — deshalb steht das
    Datum vorn und die Restlaufzeit als Lesehilfe dahinter, mit dem Stichtag der Berechnung.
    """
    if frist is None:
        return "Frist: keine Angabe"
    heute = date.today()
    tage = (frist - heute).days
    datum = frist.strftime("%d.%m.%Y")
    if tage == 0:
        return f"Frist: {datum} (laeuft heute ab)"
    if tage < 0:
        rest = f"abgelaufen seit {-tage} {'Tag' if tage == -1 else 'Tagen'}"
    elif tage == 1:
        rest = "noch 1 Tag"
    else:
        rest = f"noch {tage} Tage"
    return f"Frist: {datum} ({rest}, Stand {heute.strftime('%d.%m.%Y')})"


def _kenndaten(pdf: _EignungsPDF, daten: ProgrammStammdaten) -> None:
    """Eine Zeile Fördergeber · Frist · Betrag · Status (A-12 Teil 1).

    Frist und Betrag stehen auch dann da, wenn sie fehlen: „keine Angabe" ist eine Aussage,
    eine Leerstelle wäre bloß ein Rätsel — und die fehlende Frist war der schwerste Mangel,
    den der Fachbereich am Bericht beanstandet hat.
    """
    teile: list[str] = []
    if daten.foerdergeber:
        teile.append(daten.foerdergeber)
    teile.append(_frist_text(daten.frist))
    betrag = _betrag_text(daten.betrag_min, daten.betrag_max)
    teile.append(f"Förderbetrag: {betrag}" if betrag else "Förderbetrag: keine Angabe")
    if daten.antragsstatus:
        teile.append(_STATUS_LABEL.get(daten.antragsstatus, daten.antragsstatus))

    pdf.set_x(18)
    pdf.set_text_color(*_GRAU)
    pdf.set_font("Helvetica", "", 8)
    pdf.multi_cell(177, 4, _s(" | ".join(teile)))
    pdf.ln(1)


def _links(pdf: _EignungsPDF, daten: ProgrammStammdaten) -> None:
    """Klickbare Adressen, die volle URL sichtbar — der Bericht wird auch ausgedruckt."""
    if daten.antragsseite:
        eintraege = [("Zum Antrag", daten.antragsseite)]
        if daten.quellen_url:
            eintraege.append(("Richtlinientext", daten.quellen_url))
    elif daten.quellen_url:
        eintraege = [("Zum Förderprogramm", daten.quellen_url)]
    else:
        return

    pdf.ln(1)
    for beschriftung, url in eintraege:
        pdf.set_x(18)
        pdf.set_text_color(*_SACHSENGRUEN)
        pdf.set_font("Helvetica", "U", 7)
        pdf.multi_cell(177, 4, _s(f"{beschriftung}: {url}"), link=url)


def _datenstand(pdf: _EignungsPDF, daten: ProgrammStammdaten) -> None:
    """Herkunft und Alter der Programmangaben (A-12 Teil 3).

    Seit [D-21] ist der Unterschied echt: kuratierte Datensätze sind aus den Ursprungsquellen
    belegt, gecrawlte sind maschinell extrahiert. Wer den Bericht liest, muss wissen, welches
    von beidem vor ihm liegt.
    """
    herkunft = "aus den Ursprungsquellen belegt" if daten.manuell_gepflegt else "automatisch erfasst"
    text = f"Programmangaben: {herkunft}"
    if daten.zuletzt_geprueft:
        # Bei gecrawlten Programmen setzt der Crawler das Datum (D-14) — das ist ein Abruf,
        # keine fachliche Prüfung, und darf im Bericht nicht wie eine aussehen.
        verb = "geprüft" if daten.manuell_gepflegt else "zuletzt von der Quelle abgerufen"
        text += f", {verb} am {daten.zuletzt_geprueft.strftime('%d.%m.%Y')}"

    pdf.ln(1)
    pdf.set_x(18)
    pdf.set_text_color(*_GRAU)
    pdf.set_font("Helvetica", "I", 7)
    pdf.cell(0, 4, _s(text), ln=True)


def _programm_block(
    pdf: _EignungsPDF,
    nummer: int,
    ergebnis: ProgrammEignung,
    daten: ProgrammStammdaten | None = None,
) -> None:
    anzeige = _anzeige_ampel(ergebnis)
    farbe = _AMPEL_FARBEN.get(anzeige, _GRAU)
    label = _s(_AMPEL_LABEL.get(anzeige, anzeige))

    y_start = pdf.get_y()
    page_start = pdf.page

    # Programmtitel (volle Breite, linker Einzug für Streifen)
    pdf.set_text_color(*_OBSIDIAN)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_x(18)
    pdf.cell(0, 6, _s(f"{nummer}. {ergebnis.programm_name}"), ln=True)
    pdf.ln(1)

    # Ampel-Badge unterhalb des Titels
    pdf.set_x(18)
    pdf.set_fill_color(*farbe)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    badge_breite = pdf.get_string_width(label) + 8
    pdf.cell(badge_breite, 5, label, fill=True, ln=False)

    # A-08: Passung als zweites Badge daneben — getrennt vom Berechtigungs-Badge.
    if ergebnis.passung:
        passung_label = _PASSUNG_LABEL.get(ergebnis.passung, ergebnis.passung)
        pdf.set_x(pdf.get_x() + 3)
        pdf.set_fill_color(*_PASSUNG_FARBEN.get(ergebnis.passung, _GRAU))
        pdf.cell(pdf.get_string_width(passung_label) + 8, 5, _s(passung_label), fill=True, ln=False)
    pdf.ln(7)

    # Kenndaten aus der Datenbank (A-12 Teil 1)
    if daten is not None:
        _kenndaten(pdf, daten)
    pdf.ln(1)

    # Begründung
    pdf.set_text_color(*_OBSIDIAN)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_x(18)
    pdf.multi_cell(177, 5, _s(ergebnis.begruendung))

    # A-08: Begründung der zweiten Achse getrennt darunter, mit Vorspann — sonst liest sie
    # sich wie eine Fortsetzung der Berechtigungsbegründung.
    if ergebnis.passung_begruendung:
        pdf.ln(1)
        pdf.set_x(18)
        pdf.set_text_color(*_GRAU)
        pdf.set_font("Helvetica", "I", 8)
        pdf.cell(0, 4, "Passung zum Vorhaben:", ln=True)
        pdf.set_x(18)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(177, 5, _s(ergebnis.passung_begruendung))

    if ergebnis.datenluecke_hinweis:
        pdf.ln(1)
        pdf.set_x(18)
        pdf.set_text_color(*_GRAU)
        pdf.set_font("Helvetica", "I", 8)
        pdf.cell(0, 4, "Datenlücke:", ln=True)
        pdf.set_x(18)
        pdf.set_text_color(*_OBSIDIAN)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(177, 5, _s(ergebnis.datenluecke_hinweis))

    # Ausschlusskriterien
    if ergebnis.ausschluss_kriterien:
        pdf.ln(1)
        pdf.set_x(18)
        pdf.set_text_color(*_GRAU)
        pdf.set_font("Helvetica", "I", 8)
        pdf.cell(0, 4, "Ausschlusskriterien:", ln=True)
        for kriterium in ergebnis.ausschluss_kriterien:
            pdf.set_x(21)
            pdf.set_text_color(*_OBSIDIAN)
            pdf.set_font("Helvetica", "", 8)
            pdf.cell(3, 4, "-", ln=False)
            pdf.cell(0, 4, _s(kriterium), ln=True)

    # Adressen zuletzt: erst das Urteil lesen, dann der Weg zum Programm (A-12 Teil 1)
    if daten is not None:
        _links(pdf, daten)
        _datenstand(pdf, daten)

    y_end = pdf.get_y()
    page_end = pdf.page

    # Linker farbiger Streifen — seitenumbruchsicher via Seitenwechsel
    if page_start == page_end:
        pdf.set_fill_color(*farbe)
        pdf.rect(12, y_start, 3, y_end - y_start, "F")
    else:
        seite_aktuell = pdf.page
        # Streifen auf Startseite bis Seitenende
        pdf.page = page_start
        pdf.set_fill_color(*farbe)
        pdf.rect(12, y_start, 3, pdf.h - pdf.b_margin - y_start, "F")
        # Streifen auf Endseite ab Seitenanfang
        pdf.page = seite_aktuell
        pdf.set_fill_color(*farbe)
        pdf.rect(12, pdf.t_margin, 3, y_end - pdf.t_margin, "F")

    pdf.ln(3)

    # Dezenter grauer Trenner zwischen Blöcken
    pdf.set_draw_color(*_HELLGRAU)
    pdf.set_line_width(0.2)
    pdf.line(18, pdf.get_y(), 198, pdf.get_y())
    pdf.ln(5)