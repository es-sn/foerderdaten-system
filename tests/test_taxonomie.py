"""Kontrollierte Taxonomie: Kommawerte bleiben ein Wert, Frontend-Spiegel bleibt synchron."""
import re
from pathlib import Path

import pytest

from utils.taxonomie import (
    ANTRAGSBERECHTIGTE,
    FOERDERARTEN,
    THEMENFELDER,
    THEMENFELDER_PROMPT,
    ZIELGRUPPEN_DEMOGRAFIE,
    normalisiere_themenfelder,
)

KOMMAWERTE = ("Kultur, Medien und Musik", "Umwelt-/Naturschutz, Klimaschutz und Tierschutz")
TS_DATEI = Path(__file__).resolve().parent.parent / "frontend" / "src" / "constants" / "taxonomie.ts"


@pytest.mark.parametrize("wert", KOMMAWERTE)
def test_kommawert_bleibt_ein_wert(wert: str) -> None:
    assert normalisiere_themenfelder([wert]) == [wert]


def test_split_fragmente_falten_auf_den_kombiwert() -> None:
    """Der DSEE-Crawler splittet am Komma; beide Hälften müssen verlustfrei zurückfalten."""
    assert normalisiere_themenfelder(["Kultur", "Medien und Musik"]) == ["Kultur, Medien und Musik"]
    assert normalisiere_themenfelder(["Umwelt-/Naturschutz", "Klimaschutz und Tierschutz"]) == [
        "Umwelt-/Naturschutz, Klimaschutz und Tierschutz"
    ]


def test_prompt_trennt_nicht_am_komma() -> None:
    assert THEMENFELDER_PROMPT.split(" | ") == list(THEMENFELDER)


def test_unbekannte_werte_fallen_weg() -> None:
    assert normalisiere_themenfelder(["Gesundheit", "Sport", "  BILDUNG "]) == ["Sport und Bewegung", "Bildung"]


def _ts_liste(name: str) -> list[str]:
    text = TS_DATEI.read_text(encoding="utf-8")
    treffer = re.search(rf"export const {name}\s*=\s*\[(.*?)\]", text, re.DOTALL)
    assert treffer, f"{name} fehlt in taxonomie.ts"
    return re.findall(r"'([^']*)'", treffer.group(1))


@pytest.mark.parametrize("ts_name, python_werte", [
    ("THEMENFELDER_OPTIONEN", THEMENFELDER),
    ("FOERDERARTEN_OPTIONEN", FOERDERARTEN),
    ("ANTRAGSBERECHTIGTE_OPTIONEN", ANTRAGSBERECHTIGTE),
    ("ZIELGRUPPEN_DEMOGRAFIE_OPTIONEN", ZIELGRUPPEN_DEMOGRAFIE),
])
def test_frontend_spiegel_ist_synchron(ts_name: str, python_werte: tuple[str, ...]) -> None:
    assert _ts_liste(ts_name) == list(python_werte)
