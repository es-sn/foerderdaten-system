"""Markdown als PDF: rendert eine Markdown-Datei mit fpdf2 und Arial (A4, intern).

Erzeugt aus `<name>.md` die inhaltsgleiche `<name>.pdf` (Förderbriefings und Übergabedokumente).

Unterstützt genau das, was diese Dokumente nutzen: Überschriften (#, ##, ###), Absätze, Aufzählungen
(- und 1., eingerückt als Unterliste), Zitatblock (>), Trennlinie (---), Tabellen, **fett**, *kursiv*, `code` (ohne
Hervorhebung), Codeblöcke (```, zeilengetreu in Consolas), <URL>, Bilder (`![Unterschrift](pfad)` in eigener
Zeile, Pfad relativ zur Markdown-Datei), Seitenumbruch (`<!-- seitenumbruch -->` in eigener Zeile). Absätze und Listenpunkte dürfen über mehrere
Zeilen umbrochen sein.
Spaltenbreiten werden aus der Textlänge je Spalte berechnet.

Zeichen, die Arial fehlen (✨, 👍, ⚠ …), kommen aus Segoe UI Symbol, einfarbig. Farb-Emoji gibt es nicht.

Aufruf:
    .venv\\Scripts\\python.exe scripts\\md2pdf.py documentation\\X.md
    .venv\\Scripts\\python.exe scripts\\md2pdf.py documentation\\X.md --fusszeile "Titel"
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace
from PIL import Image

SCHRIFTEN = Path(r"C:\Windows\Fonts")
RAND = 15
BREITE = 180  # A4 (210 mm) minus zwei Ränder
SPALTE_MIN = 14  # mm — Mindestbreite auch für kurze Spalten wie „Beleg“ oder „System“

_CODE_MARKE = "\x00CODE"  # Platzhalterzeile für einen Codeblock, damit er nicht in Absätze verschmilzt
_BLOCK_START = re.compile(r"^(#|\||- |> |\d+\. |---\s*$|\x00|!\[|<!--)")
_SEITENUMBRUCH = "<!-- seitenumbruch -->"
_BILD = re.compile(r"^!\[(.*?)\]\((.+?)\)\s*$")
BILD_HOEHE_MAX = 200  # mm — hohe Screenshots werden schmaler statt über eine Seite hinaus
_TRENNZEILE = re.compile(r"^\|[\s\-:|]+\|$")


def _codebloecke_herausloesen(roh: list[str]) -> tuple[list[str], list[str]]:
    """Codeblöcke durch Platzhalter ersetzen; ihr Inhalt bleibt Zeile für Zeile erhalten."""
    aus: list[str] = []
    bloecke: list[str] = []
    i = 0
    while i < len(roh):
        if roh[i].lstrip().startswith("```"):
            einzug = len(roh[i]) - len(roh[i].lstrip())
            i += 1
            inhalt: list[str] = []
            while i < len(roh) and not roh[i].lstrip().startswith("```"):
                inhalt.append(roh[i][einzug:] if roh[i][:einzug].isspace() else roh[i])
                i += 1
            aus.append(f"{_CODE_MARKE}{len(bloecke)}")
            bloecke.append("\n".join(inhalt))
        else:
            aus.append(roh[i])
        i += 1
    return aus, bloecke


def _inline(text: str) -> str:
    """Markdown-Inline-Auszeichnung auf die fpdf2-Syntax abbilden (**fett**, __kursiv__)."""
    text = re.sub(r"<(https?://[^>]+|[^>@\s]+@[^>\s]+)>", r"\1", text)
    text = text.replace("`", "")
    return re.sub(r"(?<!\*)\*(?!\*)([^*]+?)(?<!\*)\*(?!\*)", r"__\1__", text)


def _fuehre_folgezeilen_zusammen(roh: list[str]) -> list[str]:
    """Umgebrochene Absätze und Listenpunkte zu je einer Zeile zusammenziehen."""
    aus: list[str] = []
    for zeile in roh:
        vorher = aus[-1] if aus else ""
        kopf = zeile.lstrip() if zeile.startswith("  ") else zeile
        folgezeile = (
            zeile.strip()
            and not _BLOCK_START.match(kopf)
            and vorher.strip()
            and not vorher.startswith(("|", "#", _CODE_MARKE))
            and vorher.strip() != "---"
        )
        if folgezeile:
            aus[-1] = vorher.rstrip() + " " + zeile.strip()
        else:
            aus.append(zeile)
    return aus


def _spaltenbreiten(pdf: FPDF, zeilen: list[list[str]]) -> list[float]:
    """Breite je Spalte proportional zur Textlänge, aber nie schmaler als ihr längstes Wort."""
    n = len(zeilen[0])
    # Mittlere Zelllänge: Eine einzelne lange Zelle soll ihre Spalte nicht auf Kosten aller anderen aufblähen
    laengen = [max(sum(len(z[i].strip()) for z in zeilen) / len(zeilen), 1) for i in range(n)]
    pdf.set_font("Arial", "B", 8)  # fett ist die breiteste Variante (Kopfzeile, **Programmnamen**)
    untergrenze = [
        max(SPALTE_MIN, min(BREITE * 0.35,  # ein Monsterwort darf die Tabelle nicht sprengen
                            max(pdf.get_string_width(w) for z in zeilen
                                for w in re.sub(r"[*_`]", "", z[i]).split() or [""]) + 3))
        for i in range(n)
    ]
    if sum(untergrenze) > BREITE:
        untergrenze = [u * BREITE / sum(untergrenze) for u in untergrenze]
    breiten = [BREITE * l / sum(laengen) for l in laengen]
    # Zu schmale Spalten auf ihre Untergrenze heben, den Überschuss den übrigen proportional abziehen
    for _ in range(n):
        fest = [b <= u for b, u in zip(breiten, untergrenze)]
        rest = BREITE - sum(u for u, f in zip(untergrenze, fest) if f)
        frei = sum(l for l, f in zip(laengen, fest) if not f) or 1
        neu = [u if f else rest * l / frei for u, l, f in zip(untergrenze, laengen, fest)]
        if neu == breiten:
            break
        breiten = neu
    return breiten


def _auf_spaltenzahl(zeilen: list[list[str]]) -> list[list[str]]:
    # Tippfehler wie „| a || b |“ ergeben Zeilen mit falscher Zellenzahl — nicht abbrechen, angleichen
    n = len(zeilen[0])
    return [z[: n - 1] + [" | ".join(z[n - 1:])] if len(z) > n else z + [""] * (n - len(z)) for z in zeilen]


class _Briefing(FPDF):
    def __init__(self, fusszeile: str, vermerk: str) -> None:
        super().__init__(format="A4")
        self.fusszeile = fusszeile
        self.vermerk = vermerk

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Arial", "", 8)
        self.set_text_color(120)
        teile = [self.fusszeile, self.vermerk, f"Seite {self.page_no()}"]
        self.cell(0, 5, " · ".join(t for t in teile if t), align="C")
        self.set_text_color(0)


def _neues_pdf(fusszeile: str, vermerk: str) -> _Briefing:
    pdf = _Briefing(fusszeile, vermerk)
    pdf.set_margins(RAND, RAND, RAND)
    pdf.set_auto_page_break(True, 16)
    for stil, datei in (("", "arial.ttf"), ("B", "arialbd.ttf"), ("I", "ariali.ttf"), ("BI", "arialbi.ttf")):
        pdf.add_font("Arial", stil, str(SCHRIFTEN / datei))
    pdf.add_font("Consolas", "", str(SCHRIFTEN / "consola.ttf"))
    # Arial hat keine Symbole wie ✨ oder 👍; die Bedienungsanleitung zeigt sie wie auf den Knöpfen
    pdf.add_font("SegoeSymbol", "", str(SCHRIFTEN / "seguisym.ttf"))
    pdf.set_fallback_fonts(["SegoeSymbol"], exact_match=False)
    pdf.add_page()
    return pdf


def _absatz(pdf: FPDF, text: str, groesse: float = 9.5, einzug: float = 0, marke: str | None = None,
            align: str = "J") -> None:
    pdf.set_font("Arial", "", groesse)
    pdf.set_x(RAND + einzug)
    if marke:
        pdf.cell(5, 5, marke)
        pdf.multi_cell(BREITE - einzug - 5, 5, _inline(text), markdown=True, align=align,
                       new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.multi_cell(BREITE - einzug, 5, _inline(text), markdown=True, align=align,
                       new_x="LMARGIN", new_y="NEXT")


def _tabelle(pdf: FPDF, zeilen: list[list[str]]) -> None:
    # Eine Tabelle mit leerer Kopfzeile ist eine Schlüssel-Wert-Tabelle ohne Überschriften
    zeilen = _auf_spaltenzahl(zeilen)
    kopf_leer = all(not zelle.strip() for zelle in zeilen[0])
    daten = zeilen[1:] if kopf_leer else zeilen
    breiten = _spaltenbreiten(pdf, daten)
    pdf.set_font("Arial", "", 8)
    with pdf.table(
        col_widths=breiten,
        width=BREITE,
        markdown=True,
        text_align="LEFT",
        line_height=4,
        first_row_as_headings=not kopf_leer,
        headings_style=FontFace(emphasis="BOLD", fill_color=(225, 232, 240)),
        borders_layout="NONE" if kopf_leer else "HORIZONTAL_LINES",
        padding=1.2,
    ) as tabelle:
        for zeile in daten:
            reihe = tabelle.row()
            for zelle in zeile:
                reihe.cell(_inline(zelle.strip()))
    pdf.ln(2)


def _codeblock(pdf: FPDF, text: str) -> None:
    # Zeilenweise selbst gezeichnet: multi_cell mit fill malt am Seitenumbruch den Hintergrund
    # über schon geschriebene Zeilen
    hoehe, rand = 3.6, 1.5
    pdf.set_font("Consolas", "", 7.5)
    pdf.set_fill_color(242, 242, 242)
    zeichen = int((BREITE - 2 * rand) / pdf.get_string_width("M"))
    zeilen = [z[i:i + zeichen] for z in text.split("\n") for i in range(0, max(len(z), 1), zeichen)]
    gesamt = len(zeilen) * hoehe + 2 * rand
    if pdf.get_y() + gesamt > pdf.page_break_trigger and gesamt < pdf.page_break_trigger - RAND:
        pdf.add_page()
    pdf.ln(0.5)
    pdf.rect(RAND, pdf.get_y(), BREITE, rand, "F")
    y = pdf.get_y() + rand
    for zeile in zeilen:
        if y + hoehe > pdf.page_break_trigger:
            pdf.add_page()
            pdf.set_font("Consolas", "", 7.5)
            y = pdf.get_y()
        pdf.rect(RAND, y, BREITE, hoehe, "F")
        pdf.set_xy(RAND + rand, y)
        pdf.cell(BREITE - 2 * rand, hoehe, zeile)
        y += hoehe
    pdf.rect(RAND, y, BREITE, rand, "F")
    pdf.set_xy(RAND, y + rand)
    pdf.ln(1.5)


def _bildmasse(pfad: Path) -> tuple[float, float]:
    """Breite und Höhe in mm: höchstens BREITE breit und BILD_HOEHE_MAX hoch."""
    with Image.open(pfad) as datei:
        px_breite, px_hoehe = datei.size
    # Kleine Bilder (Login-Ausschnitt) nicht aufblasen: 1 px ≈ 0,15 mm, wie ein Screenshot bei 170 dpi
    breite = min(BREITE, px_breite * 0.15)
    hoehe = breite * px_hoehe / px_breite
    if hoehe > BILD_HOEHE_MAX:
        hoehe = BILD_HOEHE_MAX
        breite = hoehe * px_breite / px_hoehe
    return breite, hoehe


def _platz_nach_ueberschrift(zeilen: list[str], i: int, ordner: Path) -> float:
    """Geschätzter Platz in mm, den eine Überschrift mit dem, was ihr folgt, zusammen braucht.

    Folgen weitere Überschriften und höchstens ein Absatz und dann ein Bild, zählt das Bild mit — sonst steht
    die Überschrift am Seitenende und ihr Inhalt auf der nächsten Seite.
    """
    platz, absaetze = 8.0, 0
    for z in zeilen[i + 1:]:
        if bild := _BILD.match(z):
            return platz + _bildmasse(ordner / bild.group(2))[1] + 6
        if z.startswith("#"):
            platz += 8
            continue
        if not z.strip():
            continue
        absaetze += 1
        platz += (len(z) // 110 + 1) * 5 + 1
        if absaetze > 1 or z.startswith(("|", "- ", _CODE_MARKE)):
            break
    return platz


def _bild(pdf: FPDF, pfad: Path, unterschrift: str) -> None:
    """Bild zentriert, mit Rahmen und Unterschrift."""
    breite, hoehe = _bildmasse(pfad)
    platz = hoehe + (6 if unterschrift else 2)
    if pdf.get_y() + platz > pdf.page_break_trigger:
        pdf.add_page()
    x, y = RAND + (BREITE - breite) / 2, pdf.get_y() + 1
    pdf.image(pfad, x=x, y=y, w=breite, h=hoehe)
    pdf.set_draw_color(200)
    pdf.rect(x, y, breite, hoehe)
    pdf.set_draw_color(0)
    pdf.set_y(y + hoehe + 1)
    if unterschrift:
        pdf.set_font("Arial", "I", 8)
        pdf.set_text_color(90)
        pdf.multi_cell(BREITE, 4, _inline(unterschrift), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)
    pdf.ln(2)


def _ueberschrift(pdf: FPDF, text: str, groesse: float, hoehe: float, farbig: bool) -> None:
    if farbig:
        pdf.set_text_color(20, 50, 90)
    pdf.set_font("Arial", "B", groesse)
    pdf.multi_cell(BREITE, hoehe, _inline(text), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)


def rendere(quelle: Path, ziel: Path, fusszeile: str, vermerk: str = "intern") -> int:
    """Schreibt `ziel` und gibt die Seitenzahl zurück."""
    pdf = _neues_pdf(fusszeile, vermerk)
    roh, codebloecke = _codebloecke_herausloesen(quelle.read_text(encoding="utf-8").splitlines())
    zeilen = _fuehre_folgezeilen_zusammen(roh)
    # Lange URLs lassen sich nicht trennen; im Blocksatz reißen sie große Lücken in die Quellenliste
    align = "J"
    i = 0
    while i < len(zeilen):
        z = zeilen[i]
        if z.startswith("## "):
            align = "L" if re.search(r"\bQuellen\b", z) else "J"
        if z.startswith("|"):
            block = []
            while i < len(zeilen) and zeilen[i].startswith("|"):
                if not _TRENNZEILE.match(zeilen[i].strip()):
                    block.append(zeilen[i].strip().strip("|").split(" | "))
                i += 1
            _tabelle(pdf, block)
            continue
        if z.startswith(("## ", "### ")):
            bedarf = _platz_nach_ueberschrift(zeilen, i, quelle.parent)
            nutzbar = pdf.page_break_trigger - pdf.t_margin
            if pdf.get_y() + bedarf > pdf.page_break_trigger and bedarf < nutzbar:
                pdf.add_page()
        if z.strip() == _SEITENUMBRUCH:
            if pdf.get_y() > pdf.t_margin + 1:
                pdf.add_page()
        elif z.startswith(_CODE_MARKE):
            _codeblock(pdf, codebloecke[int(z[len(_CODE_MARKE):])])
        elif bild := _BILD.match(z):
            _bild(pdf, quelle.parent / bild.group(2), bild.group(1))
        elif z.startswith("# "):
            _ueberschrift(pdf, z[2:], 15, 7, farbig=True)
            pdf.ln(1)
        elif z.startswith("## "):
            pdf.ln(2)
            _ueberschrift(pdf, z[3:], 12, 6, farbig=True)
            pdf.ln(1)
        elif z.startswith("### "):
            pdf.ln(1)
            _ueberschrift(pdf, z[4:], 10.5, 5.5, farbig=False)
            pdf.ln(0.5)
        elif z.strip() == "---":
            pdf.ln(1)
            pdf.line(RAND, pdf.get_y(), RAND + BREITE, pdf.get_y())
            pdf.ln(2)
        elif z.startswith("> "):
            pdf.set_fill_color(236, 242, 248)
            pdf.set_font("Arial", "", 9.5)
            pdf.multi_cell(BREITE, 5, _inline(z[2:]), markdown=True, fill=True, padding=2,
                           new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif (punkt := z.lstrip(" ")).startswith("- ") or re.match(r"^\d+\. ", punkt):
            # Unterlisten: je zwei Leerzeichen Einrückung eine Ebene (unter „1. “ sind es drei)
            tiefe = (len(z) - len(punkt)) // 2
            if punkt.startswith("- "):
                marke, rest = ("•" if tiefe == 0 else "–"), punkt[2:]
            else:
                marke, rest = punkt.split(" ", 1)
            _absatz(pdf, rest, einzug=2 + 5 * tiefe, marke=marke, align=align)
            pdf.ln(0.5)
        elif z.strip():
            # Kursive Kopfzeile („*Internes Dokument …*“) etwas kleiner
            kursiv = z.startswith("*") and not z.startswith("**")
            _absatz(pdf, z, groesse=8.5 if kursiv else 9.5, align=align)
            pdf.ln(1)
        i += 1
    pdf.output(str(ziel))
    return pdf.page_no()


def main() -> None:
    ap = argparse.ArgumentParser(description="Förderbriefing (Markdown) als PDF rendern")
    ap.add_argument("quelle", type=Path, help="Markdown-Datei, z. B. documentation\\X.md")
    ap.add_argument("--fusszeile", default="Förderbriefing", help="Text links vor „· <Vermerk> · Seite n“")
    ap.add_argument("--vermerk", default="intern",
                    help="Vermerk in der Fußzeile, z. B. „vertraulich“; leer lassen (\"\") für keinen")
    ap.add_argument("--ziel", type=Path, help="Ausgabedatei (Standard: gleicher Name mit .pdf)")
    args = ap.parse_args()
    ziel = args.ziel or args.quelle.with_suffix(".pdf")
    seiten = rendere(args.quelle, ziel, args.fusszeile, args.vermerk)
    print(f"geschrieben: {ziel} ({seiten} Seiten)")


if __name__ == "__main__":
    main()
