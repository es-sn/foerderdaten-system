"""Zentrale Registry aller verfügbaren Crawler.

Neue Quelle hinzufügen:
  1. Neue Datei anlegen: crawler/meine_quelle.py  (erbt von BaseCrawler)
  2. Factory-Funktion hier eintragen
  3. Schlüssel im CRAWLERS-Dict registrieren

Das ist das Java-Map<String, Supplier<BaseCrawler>>-Muster.
"""
from typing import Callable

from crawler.base import BaseCrawler
from crawler.config import CrawlerSettings
from crawler.deutsches_hilfswerk import DeutschesHilfswerkCrawler
from crawler.dsee import DseeCrawler
from crawler.dsz import DszCrawler
from crawler.engagementpreis import EngagementpreisCrawler
from crawler.foerderalternativen import FoerderalternativenCrawler
from crawler.foerderfinder_dias import FoerderfinderDiasCrawler
from crawler.kuratiert import KuratiertCrawler
from crawler.sab import SabCrawler
from crawler.sigu import SiguCrawler

# Typ-Alias: Factory-Funktion nimmt Settings, gibt fertigen Crawler zurück
CrawlerFactory = Callable[[CrawlerSettings], BaseCrawler]


def _dsee(settings: CrawlerSettings) -> BaseCrawler:
    return DseeCrawler(
        region_ids=settings.dsee_region_ids,
        pages=settings.dsee_pages,
        timeout=settings.dsee_timeout,
        rate_limit_sec=settings.dsee_rate_limit_sec,
        workers=settings.dsee_workers,
    )


def _engagementpreis(settings: CrawlerSettings) -> BaseCrawler:
    return EngagementpreisCrawler(
        timeout=settings.dep_timeout,
        rate_limit_sec=settings.dep_rate_limit_sec,
        workers=settings.dep_workers,
        max_pages=settings.dep_max_pages,
        region_ids=settings.dep_region_ids,
        list_limit=settings.dep_list_limit,
    )


def _foerderalternativen(settings: CrawlerSettings) -> BaseCrawler:
    return FoerderalternativenCrawler(
        timeout=settings.fa_timeout,
        rate_limit_sec=settings.fa_rate_limit_sec,
    )


def _dsz(settings: CrawlerSettings) -> BaseCrawler:
    return DszCrawler(
        timeout=settings.dsz_timeout,
        rate_limit_sec=settings.dsz_rate_limit_sec,
        workers=settings.dsz_workers,
    )


def _foerderfinder_dias(settings: CrawlerSettings) -> BaseCrawler:
    return FoerderfinderDiasCrawler(
        timeout=settings.ffdias_timeout,
        rate_limit_sec=settings.ffdias_rate_limit_sec,
        workers=settings.ffdias_workers,
    )


def _deutsches_hilfswerk(settings: CrawlerSettings) -> BaseCrawler:
    return DeutschesHilfswerkCrawler(
        timeout=settings.dhw_timeout,
        rate_limit_sec=settings.dhw_rate_limit_sec,
    )


def _sab(settings: CrawlerSettings) -> BaseCrawler:
    return SabCrawler(
        kategorien=settings.sab_kategorien,
        regranting_programme=settings.sab_regranting_programme,
        timeout=settings.sab_timeout,
        rate_limit_sec=settings.sab_rate_limit_sec,
        workers=settings.sab_workers,
    )


def _kuratiert(settings: CrawlerSettings) -> BaseCrawler:
    return KuratiertCrawler(wurzel=settings.kuratiert_wurzel)


def _sigu(settings: CrawlerSettings) -> BaseCrawler:
    return SiguCrawler(
        timeout=settings.sigu_timeout,
        rate_limit_sec=settings.sigu_rate_limit_sec,
        workers=settings.sigu_workers,
    )


# -----------------------------------------------------------------------
# Hier alle aktiven Crawler eintragen.
# Schlüssel = Name für --source CLI-Argument.
# -----------------------------------------------------------------------
CRAWLERS: dict[str, CrawlerFactory] = {
    "dsee": _dsee,
    "engagementpreis": _engagementpreis,
    "foerderalternativen": _foerderalternativen,
    "foerderfinder_dias": _foerderfinder_dias,
    "dsz": _dsz,
    "deutsches_hilfswerk": _deutsches_hilfswerk,
    "sigu": _sigu,
    "sab": _sab,
    "kuratiert": _kuratiert,
}