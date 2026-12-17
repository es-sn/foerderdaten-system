"""Zuschnitt 2026-11-17: nur Sachsen, bundesweit, europa- und weltweit; leere Region bleibt."""
from types import SimpleNamespace

from crawler.config import CrawlerSettings
from crawler.run import filtere_regionen

ZUGELASSEN = CrawlerSettings().regionen_zugelassen


def _r(*region: str) -> SimpleNamespace:
    return SimpleNamespace(region=list(region))


def test_zugelassene_und_unbekannte_bleiben():
    records = [_r("Sachsen"), _r("Bundesweit"), _r("europaweit"), _r("weltweit"), _r(),
               _r("Thüringen", "Sachsen")]
    behalten, weg = filtere_regionen(records, ZUGELASSEN)
    assert behalten == records and weg == 0


def test_andere_laender_fallen_raus():
    records = [_r("Sachsen-Anhalt"), _r("Thüringen"), _r("Rheinland-Pfalz"), _r("Hamburg")]
    behalten, weg = filtere_regionen(records, ZUGELASSEN)
    assert behalten == [] and weg == 4


def test_sachsen_anhalt_ist_nicht_sachsen():
    behalten, _ = filtere_regionen([_r("Sachsen-Anhalt")], ZUGELASSEN)
    assert behalten == []


def test_konfiguration():
    s = CrawlerSettings()
    assert s.dsee_region_ids == [43]
    assert 16 not in s.dep_region_ids and 18 not in s.dep_region_ids
