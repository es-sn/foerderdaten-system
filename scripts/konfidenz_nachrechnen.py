"""Rechnet `konfidenz_score` aus dem Inhalt der Datensätze nach (C-18).

Der Score entsteht in der Extraktion und beschreibt danach nur noch den damaligen Lauf: Crawler,
regelbasierter `antragsstatus`, Normierungen und Korrekturen ändern die Felder später, ohne dass
jemand nachrechnet. Gemessen am 2026-09-22 wich er bei 921 von 1.533 Datensätzen vom Inhalt ab —
in beide Richtungen.

Aufruf (Probelauf zuerst):

    python -m scripts.konfidenz_nachrechnen
    python -m scripts.konfidenz_nachrechnen --apply

Kuratierte Datensätze (`manuell_gepflegt`) bleiben unberührt: Dort ist der Score Teil der
belegten Pflege, nicht das Ergebnis einer Extraktion.
"""
import argparse
from collections import Counter

from db.models import Foerderprogramm
from db.session import SessionLocal
from ki_pipeline.extraktion import konfidenz_aus_datensatz


def main() -> None:
    parser = argparse.ArgumentParser(description="konfidenz_score aus dem Datensatz nachrechnen (C-18)")
    parser.add_argument("--apply", action="store_true", help="schreiben (ohne: nur berichten)")
    parser.add_argument("--zeige", type=int, default=10, help="so viele Beispiele ausgeben")
    args = parser.parse_args()

    zaehler: Counter = Counter()
    beispiele: list[str] = []

    with SessionLocal() as db:
        progs = db.query(Foerderprogramm).filter(
            Foerderprogramm.konfidenz_score.isnot(None),
            Foerderprogramm.manuell_gepflegt.is_(False),
        ).all()

        for p in progs:
            alt = float(p.konfidenz_score)
            neu = konfidenz_aus_datensatz(p)
            zaehler["geprueft"] += 1
            if neu == alt:
                zaehler["gleich"] += 1
                continue
            zaehler["hoeher" if neu > alt else "niedriger"] += 1
            if alt >= 0.70 > neu:
                zaehler["faellt_unter_schwelle"] += 1
            if alt < 0.70 <= neu:
                zaehler["steigt_ueber_schwelle"] += 1
            if len(beispiele) < args.zeige:
                beispiele.append(f"   {alt:.2f} → {neu:.2f}  {p.name[:60]}")
            if args.apply:
                p.konfidenz_score = neu

        if args.apply:
            db.commit()

    for zeile in beispiele:
        print(zeile)
    print(f"\n{'GESCHRIEBEN' if args.apply else 'PROBELAUF'}: {zaehler['geprueft']} geprüft, "
          f"{zaehler['gleich']} unverändert, {zaehler['hoeher']} höher, {zaehler['niedriger']} niedriger "
          f"| {zaehler['steigt_ueber_schwelle']} steigen über 0.70, "
          f"{zaehler['faellt_unter_schwelle']} fallen darunter")


if __name__ == "__main__":
    main()
