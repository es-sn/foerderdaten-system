"""Crawler-Konfiguration — Standardwerte direkt hier anpassen, nicht in .env.

.env ist ausschließlich für Secrets und Infrastruktur (DB-Passwort, API-Keys).
Hintergrund je Quelle: documentation/quellen_referenz.md.
"""
from pydantic_settings import BaseSettings


class CrawlerSettings(BaseSettings):
    # Höchstens so viele Quellen gleichzeitig (`--source all`). Begrenzt auch die gleichzeitigen
    # DB-Sessions (Pool = 15); bei größerem Pool mit anheben.
    crawl_parallel_max: int = 4

    # Regionaler Zuschnitt (2026-11-17), gilt nach jedem Crawl für alle Quellen. Leere Region
    # (unbekannt) bleibt; Programme anderer Länder werden im Bestand inaktiv.
    regionen_zugelassen: list[str] = ["Sachsen", "bundesweit", "europaweit", "weltweit"]

    # Quellen, deren Programme ohne Vorfilter (Stufe 1) direkt als relevant gelten.
    # Nur für Portale mit ~100 % Passrate — unstrukturierte Quellen nie hier eintragen.
    vorfilter_skip_quellen: set[str] = {"dsee"}

    # Rate-Limits: 0.5 s je Abruf. Tiefer bringt bei DSEE/DSZ nichts, die Server drosseln unter
    # Dauerlast auf ~1 s je Record. Workers = 1 hält die Rate vorhersagbar.

    # DSEE-Förderdatenbank. Region-IDs: 43 Sachsen, 44 Sachsen-Anhalt, 46 Thüringen, 37 Hessen.
    # Die Sachsen-Liste enthält die bundesweiten Programme. Änderung wirkt erst beim nächsten
    # Crawl dieser Quelle (D-17).
    dsee_region_ids: list[int] = [43]
    dsee_pages: int = 99   # Obergrenze, die tatsächliche Seitenzahl wird erkannt
    dsee_timeout: int = 20
    dsee_rate_limit_sec: float = 0.5
    dsee_workers: int = 1

    # Deutscher Engagementpreis. Region-IDs (serverseitiger Filter): 6 bundesweit, 7 europaweit,
    # 19 weltweit, 15 Sachsen, 16 Sachsen-Anhalt, 18 Thüringen. Leere Liste = alle Regionen.
    dep_region_ids: list[int] = [6, 7, 15, 19]
    dep_list_limit: int = 100   # Seitengröße der Übersicht (20 | 50 | 100): 6 statt 37 Abrufe
    dep_timeout: int = 20
    dep_rate_limit_sec: float = 0.5
    dep_workers: int = 1
    dep_max_pages: int = 50     # Sicherheitsgrenze je Region

    # DSEE-Förderalternativen: eine einzelne Seite.
    fa_timeout: int = 20
    fa_rate_limit_sec: float = 0.5

    # DiAS-Förderfinder: Startseite plus 9 Kategorieseiten.
    ffdias_timeout: int = 20
    ffdias_rate_limit_sec: float = 0.5
    ffdias_workers: int = 1

    # Deutsches Stiftungszentrum: A-Z-Übersicht plus ~518 Detailseiten.
    dsz_timeout: int = 20
    dsz_rate_limit_sec: float = 0.5
    dsz_workers: int = 1

    # Stiftung Deutsches Hilfswerk: ein einziger JSON-Endpoint.
    dhw_timeout: int = 20
    dhw_rate_limit_sec: float = 0.5

    # SIGU-Förderfinder: Enumeration über die Sitemap.
    sigu_timeout: int = 20
    sigu_rate_limit_sec: float = 0.5
    sigu_workers: int = 4   # keine Drosselung erkennbar

    # Sächsische Aufbaubank: Zweig „Vereine und Organisationen“, mit dem Fachbereich abgestimmt
    # (2026-08-28, Themendatei SAB-Programmauswahl, nicht veröffentlicht). Pfade DEKODIERT (mit Umlauten), der Crawler kodiert.
    sab_kategorien: list[str] = [
        "/soziale-organisationen",
        "/bildung-und-beschäftigung",
        "/vereine-gesellschaftliche-und-soziale-projekte",
        "/vereine-forschung-innovation-und-technologie",
        "/schulische-infrastruktur",
        "/sport",
        "/tourismus",
        "/vereine-krisen-bewältigen",
        "/internationale-zusammenarbeit",
        "/energie-umwelt-und-landwirtschaft",
    ]
    # Re-Granting: Die Kommune beantragt, der Verein profitiert. Der Crawler ergänzt hier die
    # Zielgruppe „Vereine“ (sonst filtert Matching-Stufe 1 sie weg) und einen Antragsweg-Hinweis.
    sab_regranting_programme: list[str] = [
        "/investitionspakt-sportstätten-ivp-sport-",
        "/investitionspakt-soziale-integration-im-quartier-ivp-iq-1",
        "/investitionsprogramm-barrierefreies-bauen-„lieblingsplätze-für-alle-",
        "/investitionen-teilhabe",
        "/sächsische-kommunalpauschalenverordnung",
    ]
    sab_timeout: int = 25
    sab_rate_limit_sec: float = 0.5
    sab_workers: int = 1

    # Kuratierte Markdown-Dateien (D-21), relativ zum Projektverzeichnis, rekursiv gelesen.
    # Der Import setzt vorfilter_relevant selbst.
    kuratiert_wurzel: str = "kuratiert"
