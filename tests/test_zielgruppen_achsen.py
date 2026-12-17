"""Zwei Zielgruppen-Achsen: Nur der Org-Typ filtert in Stufe 1, Demografie schließt nie aus.

Der Hartfilter in `api/matching/engine.py` lässt ein Programm durch, wenn es keinen Wert aus
ANTRAGSBERECHTIGTE nennt. Das trägt nur, solange Demografie-Werte nie als Org-Typ gelten.
"""
import pytest

from api.matching.engine import _antragsberechtigte_labels
from utils.taxonomie import (
    ANTRAGSBERECHTIGTE_SET,
    ANTRAGSTELLER_TYP_ZU_ANTRAGSBERECHTIGTE,
    RECHTSFORM_ZU_ANTRAGSBERECHTIGTE,
    ZIELGRUPPEN_DEMOGRAFIE,
    normalisiere_zielgruppen,
)


def test_achsen_ueberschneiden_sich_nicht() -> None:
    assert not ANTRAGSBERECHTIGTE_SET.intersection(ZIELGRUPPEN_DEMOGRAFIE)


@pytest.mark.parametrize("wert", ZIELGRUPPEN_DEMOGRAFIE)
def test_demografie_wird_nie_zum_org_typ(wert: str) -> None:
    assert not ANTRAGSBERECHTIGTE_SET.intersection(normalisiere_zielgruppen([wert]))


@pytest.mark.parametrize("wert", ["Jugend", "Eltern", "Flüchtlinge", "Nachwuchssportler"])
def test_demografie_synonyme_bleiben_demografie(wert: str) -> None:
    assert not ANTRAGSBERECHTIGTE_SET.intersection(normalisiere_zielgruppen([wert]))


def test_filtermengen_enthalten_nur_org_typen() -> None:
    for labels in (*RECHTSFORM_ZU_ANTRAGSBERECHTIGTE.values(), *ANTRAGSTELLER_TYP_ZU_ANTRAGSBERECHTIGTE.values()):
        assert set(labels) <= ANTRAGSBERECHTIGTE_SET


class _Org:
    def __init__(self, rechtsform: str | None) -> None:
        self.rechtsform = rechtsform


def test_organisation_ohne_rechtsform_filtert_nicht() -> None:
    assert _antragsberechtigte_labels("organisation", None) is None
    assert _antragsberechtigte_labels("organisation", _Org(None)) is None


def test_verein_darf_vereinsprogramme() -> None:
    assert "Vereine" in _antragsberechtigte_labels("organisation", _Org("e_v"))


def test_ehrenamtliche_nur_privatpersonen() -> None:
    assert _antragsberechtigte_labels("ehrenamtlich", None) == ["Privatpersonen"]
