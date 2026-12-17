"""D-11 Zweig 2: Überregionale Programme passieren den Regionsfilter in Stufe 1."""
from api.matching.engine import _UEBERREGIONAL
from crawler.config import CrawlerSettings


def test_europa_und_weltweit_gelten_wie_bundesweit():
    for wert in ("bundesweit", "Bundesweit", "europaweit", "weltweit"):
        assert wert in _UEBERREGIONAL


def test_crawler_zuschnitt_und_matching_passen_zusammen():
    """Was der Crawler außer Sachsen zulässt, muss im Matching für Sachsen sichtbar sein."""
    ueberregional = {w.lower() for w in _UEBERREGIONAL}
    for region in CrawlerSettings().regionen_zugelassen:
        if region != "Sachsen":
            assert region.lower() in ueberregional, region
