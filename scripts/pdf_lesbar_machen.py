"""PDF für die Kuratierung lesbar machen — Text extrahieren, sonst zu PNG rendern (D-22).

**Warum es das braucht.** Der `/kuratieren`-Skill verlangt, Förderbekanntmachungen aus der
Ursprungsquelle zu lesen. Die Sächsische Aufbaubank veröffentlicht sie als PDF — und zwar
ausnahmslos in einer Form, aus der sich **kein Text extrahieren lässt**: Die Dateien kommen aus
PDF-XChange Lite und enthalten weder Fonts noch Bilder, sondern nur Kurvenoperatoren. Jeder
Buchstabe ist eine Vektorgrafik. Geprüft am 2026-09-16 an zwei Bekanntmachungen (Tafeln 2026,
Regionale Engagementzentren 2027/28): beide ohne Textebene.

Daraus folgt: `pypdf` allein genügt nicht. Es bleibt der Umweg über ein Bild, das dann gelesen
wird. Dieses Skript entscheidet selbst, welcher Weg trägt:

1. Textebene vorhanden → Text ausgeben, fertig (schnell, verlustfrei, für die meisten PDFs).
2. Keine Textebene → Seiten mit PDFium zu PNG rendern und die Pfade nennen.

Beide Bibliotheken stehen in `requirements-dev.txt` und gehören bewusst nicht ins Docker-Image.

Aufruf:
    .venv\\Scripts\\python.exe scripts\\pdf_lesbar_machen.py <datei.pdf> [--dpi 200] [--ziel ORDNER]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader  # noqa: E402

# Unter dieser Zeichenzahl je Seite gilt die Textebene als nicht vorhanden. Reine Kopf- und
# Fußzeilen erzeugen sonst den falschen Eindruck, das PDF sei lesbar.
_MINDESTZEICHEN_JE_SEITE = 40


def _text_je_seite(pfad: Path) -> list[str]:
    return [(seite.extract_text() or "").strip() for seite in PdfReader(pfad).pages]


def _rendern(pfad: Path, ziel: Path, dpi: int) -> list[Path]:
    import pypdfium2  # lokal importiert: nur nötig, wenn wirklich gerendert wird

    ziel.mkdir(parents=True, exist_ok=True)
    bilder: list[Path] = []
    dokument = pypdfium2.PdfDocument(pfad)
    try:
        for nummer, seite in enumerate(dokument, 1):
            name = ziel / f"{pfad.stem}_s{nummer:02d}.png"
            seite.render(scale=dpi / 72).to_pil().save(name)
            bilder.append(name)
    finally:
        dokument.close()
    return bilder


def main() -> None:
    p = argparse.ArgumentParser(description="PDF lesbar machen: Text oder gerenderte Seiten")
    p.add_argument("pdf", type=Path)
    p.add_argument("--dpi", type=int, default=200, help="Auflösung beim Rendern (Standard 200)")
    p.add_argument("--ziel", type=Path, default=None, help="Ablage der PNGs (Standard: neben dem PDF)")
    args = p.parse_args()

    if not args.pdf.is_file():
        raise SystemExit(f"Nicht gefunden: {args.pdf}")

    seiten = _text_je_seite(args.pdf)
    brauchbar = sum(1 for t in seiten if len(t) >= _MINDESTZEICHEN_JE_SEITE)

    if brauchbar:
        print(f"# {args.pdf.name} — {len(seiten)} Seiten, Textebene vorhanden ({brauchbar} mit Text)\n")
        for nummer, text in enumerate(seiten, 1):
            print(f"\n===== Seite {nummer} =====")
            print(text if text else "(leer)")
        return

    print(f"# {args.pdf.name} — {len(seiten)} Seiten, KEINE Textebene (Vektorgrafik oder Scan).")
    print(f"# Wird mit {args.dpi} dpi gerendert; die PNGs danach mit dem Read-Werkzeug lesen.\n")
    for bild in _rendern(args.pdf, args.ziel or args.pdf.parent, args.dpi):
        print(f"{bild}  ({bild.stat().st_size:,} Bytes)")


if __name__ == "__main__":
    main()
