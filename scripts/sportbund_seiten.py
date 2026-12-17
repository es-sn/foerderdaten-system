"""Geht alle Seiten einer Sportbund-Webseite durch und markiert Seiten mit Engagement-/Förderbezug.

Hilfsskript für die Sportbund-Recherche (C-19). Es liest jede erreichbare feste Seite
derselben Domain (Sitemap und Linkverfolgung), speichert den bereinigten Text je Seite und listet
PDF-/Office-Downloads. News- und Archivbeiträge (oft Tausende) werden gelesen, wenn ihr URL-Slug
ein Förderwort enthält oder wenn sie zu den neuesten gehören (`--neueste`, nach `lastmod` der
Sitemap, sonst nach Fundreihenfolge — Start- und Übersichtsseiten listen die neuesten zuerst);
der Rest wird gezählt. Führt die Webseite nach Typ getrennte Sitemaps (WordPress/Yoast:
`page-sitemap`, `post-sitemap`, `attachment-sitemap` …), bestimmt deren Name, was feste Seite und was
Beitrag ist; Anhänge, Produkte, Termine und Schlagwortseiten werden nur gezählt. Bewertet wird nichts — das Skript sorgt nur dafür, dass keine Seite
übersehen wird; gelesen und eingeordnet wird in der Sitzung.

    .\\.venv\\Scripts\\python.exe scripts\\sportbund_seiten.py https://kreissportbund.net/ --ziel <ordner>

Ausgabe im Zielordner: `seiten.tsv` (nr, grund, datum, url, titel, foerder, engagement),
`archiv_uebersprungen.tsv`, `downloads.tsv`, `text/<nr>.txt`.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("sportbund_seiten")

KOPF = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
DOWNLOAD_ENDUNGEN = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt")
UEBERSPRINGEN = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip", ".mp4", ".mp3", ".ics")
# Pfade mit Beiträgen statt fester Inhalte: News, Presse, Kalender, Schlagwort- und Seitenlisten.
ARCHIV = re.compile(r"/(news|aktuelles|nachrichten|neuigkeiten|blog|beitrag|beitraege|presse|"
                    r"pressemitteilungen|termine|veranstaltungen|event|events|galerie|page|seite)/"
                    r"|/20\d\d/|tx_news", re.I)
# Listenseiten ohne eigenen Inhalt (Schlagwörter, Kategorien, Autoren) — nur zählen, nie lesen;
# sonst belegen sie z. B. bei Joomla die Plätze der „neuesten“ Beiträge.
LISTENSEITE = re.compile(r"/(component/tags|tags?|category|categories|kategorie|author)/", re.I)
FOERDERWOERTER = ("förder", "foerder", "zuschuss", "zuschüsse", "zuwendung", "antrag", "anträge",
                  "frist", "richtlinie", "fonds", "budget", "stiftung", "finanzier")
ENGAGEMENTWOERTER = ("ehrenamt", "engagement", "freiwillig", "juleica", "jugendleiter",
                     "qualifizier", "mentor", "beteiligung", "jugendteam", "juniorteam",
                     "vereinsentwicklung", "ehrung")


@dataclass
class Seite:
    url: str
    titel: str
    text: str
    foerder: list[str]
    engagement: list[str]
    grund: str = "fest"   # fest · slug (Archiv, Förderwort im Slug) · neueste (Archiv, aktuell)
    datum: str = ""       # lastmod aus der Sitemap, falls vorhanden


@dataclass
class Durchlauf:
    seiten: list[Seite]
    downloads: dict[str, str]
    archiv_uebersprungen: list[str]
    ignoriert: int


def _normiere(url: str) -> str:
    url, _ = urldefrag(url)
    return url.rstrip("/")


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _ist_archiv(url: str) -> bool:
    return bool(ARCHIV.search(urlparse(url).path + "?" + urlparse(url).query))


def _slug_hat_foerderwort(url: str) -> bool:
    slug = urlparse(url).path.lower().replace("-", " ")
    return any(w in slug for w in FOERDERWOERTER + ("ehrenamt", "engagement", "freiwillig"))


def _sitemap_art(karte: str) -> str:
    """Inhaltstyp aus dem Namen einer Teil-Sitemap (WordPress/Yoast teilen nach Typ auf):
    fest · archiv · ignorieren · '' (unbekannt, dann entscheidet der URL-Pfad)."""
    name = urlparse(karte).path.rsplit("/", 1)[-1].lower()
    if re.search(r"attachment|product|tag|categor|author|event|gallery|logo|team|footer|media|user|taxonom", name):
        return "ignorieren"
    if re.search(r"(^|[-_])page", name):
        return "fest"
    if re.search(r"(^|[-_])posts?[-_]|news|beitrag|artikel", name):
        return "archiv"
    return ""


def _sitemap(client: httpx.Client, basis: str, host: str) -> tuple[dict[str, str], dict[str, str]]:
    """URL → lastmod (leer, wenn die Sitemap keins führt), in der Reihenfolge der Sitemap, und
    URL → Inhaltstyp der Teil-Sitemap, aus der sie stammt."""
    urls: dict[str, str] = {}
    arten: dict[str, str] = {}
    offen = deque(urljoin(basis, p) for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml"))
    gesehen: set[str] = set()
    while offen:
        karte = offen.popleft()
        if karte in gesehen:
            continue
        gesehen.add(karte)
        try:
            r = client.get(karte)
        except httpx.HTTPError as exc:
            log.debug("Sitemap %s nicht abrufbar: %s", karte, exc)
            continue
        if r.status_code != 200 or "<loc>" not in r.text:
            continue
        for block in re.findall(r"<(?:url|sitemap)>(.*?)</(?:url|sitemap)>", r.text, re.S):
            loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
            if not loc:
                continue
            mod = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block)
            if loc.group(1).endswith(".xml"):
                offen.append(loc.group(1))
            elif _host(loc.group(1)) == host:
                url = _normiere(loc.group(1))
                urls.setdefault(url, mod.group(1)[:10] if mod else "")
                arten.setdefault(url, _sitemap_art(karte))
    return urls, arten


def _lies_seite(html: str, url: str) -> tuple[Seite, list[str]]:
    soup = BeautifulSoup(html, "lxml")
    # <base href> verschiebt die Auflösung relativer Links (z. B. KSB Bautzen: href="assets/…").
    basis = urljoin(url, soup.base["href"]) if soup.base and soup.base.get("href") else url
    links = [urljoin(basis, a["href"]) for a in soup.find_all("a", href=True)]
    titel = (soup.title.get_text(strip=True) if soup.title else "")[:150]
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "form", "aside"]):
        tag.decompose()
    text = re.sub(r"\n\s*\n+", "\n", soup.get_text("\n", strip=True))
    klein = text.lower()
    return (Seite(url, titel, text, [w for w in FOERDERWOERTER if w in klein],
                  [w for w in ENGAGEMENTWOERTER if w in klein]), links)


def _hole(client: httpx.Client, url: str, gesehen: set[str]) -> tuple[Seite, list[str]] | None:
    try:
        r = client.get(url)
    except httpx.HTTPError as exc:
        log.warning("nicht abrufbar: %s (%s)", url, exc)
        return None
    if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
        return None
    endziel = _normiere(str(r.url).split("?")[0])
    if endziel != url and endziel in gesehen:
        return None   # Weiterleitung oder Query-Variante einer bereits gelesenen Seite
    gesehen.add(endziel)
    return _lies_seite(r.text, str(r.url))


def durchlaufe(start: str, max_seiten: int, neueste: int, unsicher: bool) -> Durchlauf:
    host = _host(start)
    seiten: list[Seite] = []
    downloads: dict[str, str] = {}
    archiv: dict[str, int] = {}   # übersprungener Archivbeitrag → Fundreihenfolge
    gesehen: set[str] = set()
    ignoriert = 0                 # Anhänge, Produkte, Termine, Schlagwörter laut Sitemap
    with httpx.Client(headers=KOPF, follow_redirects=True, timeout=20, verify=not unsicher) as client:
        lastmod, arten = _sitemap(client, start, host)
        # Feste Seiten zuerst, damit ein großes Beitragsarchiv sie nicht aus --max-seiten drängt.
        vorab = sorted(lastmod, key=lambda u: arten.get(u) != "fest")
        warteschlange = deque([_normiere(start), *vorab])
        while warteschlange and len(seiten) < max_seiten:
            url = warteschlange.popleft()
            if url in gesehen:
                continue
            gesehen.add(url)
            art = arten.get(url, "")
            if art == "ignorieren" or LISTENSEITE.search(urlparse(url).path):
                ignoriert += 1
                continue
            ist_archiv = art == "archiv" or (art != "fest" and _ist_archiv(url))
            slug_treffer = ist_archiv and _slug_hat_foerderwort(url)
            if ist_archiv and not slug_treffer:
                archiv.setdefault(url, len(archiv))
                continue
            gelesen = _hole(client, url, gesehen)
            if gelesen is None:
                continue
            seite, links = gelesen
            seite.grund, seite.datum = ("slug" if slug_treffer else "fest"), lastmod.get(url, "")
            seiten.append(seite)
            for link in links:
                ziel = _normiere(link)
                pfad = urlparse(ziel).path.lower()
                if pfad.endswith(DOWNLOAD_ENDUNGEN):
                    downloads.setdefault(ziel, url)
                elif (ziel.startswith("http") and _host(ziel) == host
                      and not pfad.endswith(UEBERSPRINGEN) and ziel not in gesehen):
                    warteschlange.append(ziel)
        rest = set(warteschlange) - gesehen
        if rest:
            log.warning("Abbruch bei %d Seiten, %d Links nicht besucht (--max-seiten erhöhen)",
                        max_seiten, len(rest))

        # Aktuelle Beiträge haben oft Slugs ohne Förderwort — die neuesten deshalb immer lesen.
        nach_aktualitaet = sorted(archiv, key=lambda u: (lastmod.get(u, ""), -archiv[u]), reverse=True)
        for url in nach_aktualitaet[:neueste]:
            gelesen = _hole(client, url, gesehen)
            del archiv[url]
            if gelesen is not None:
                seite, _ = gelesen
                seite.grund, seite.datum = "neueste", lastmod.get(url, "")
                seiten.append(seite)
    return Durchlauf(seiten, downloads, sorted(archiv), ignoriert)


def _entferne_rahmentext(seiten: list[Seite]) -> None:
    """Streicht Zeilen, die auf mehr als einem Drittel der Seiten stehen (Menüs, Seitenleisten,
    Teaser) — sonst trägt jede Seite dieselben Stichworte, und die Markierung sagt nichts."""
    zaehler: dict[str, int] = {}
    for s in seiten:
        for zeile in set(s.text.splitlines()):
            zaehler[zeile] = zaehler.get(zeile, 0) + 1
    grenze = max(3, len(seiten) // 3)
    for s in seiten:
        s.text = "\n".join(z for z in s.text.splitlines() if zaehler[z] <= grenze)
        klein = s.text.lower()
        s.foerder = [w for w in FOERDERWOERTER if w in klein]
        s.engagement = [w for w in ENGAGEMENTWOERTER if w in klein]


def schreibe(lauf: Durchlauf, ziel: Path) -> None:
    (ziel / "text").mkdir(parents=True, exist_ok=True)
    zeilen = ["nr\tgrund\tdatum\turl\ttitel\tfoerder\tengagement"]
    for nr, s in enumerate(lauf.seiten, 1):
        (ziel / "text" / f"{nr:03}.txt").write_text(f"{s.url}\n{s.titel}\n\n{s.text}", encoding="utf-8")
        zeilen.append(f"{nr:03}\t{s.grund}\t{s.datum}\t{s.url}\t{s.titel}\t"
                      f"{','.join(s.foerder)}\t{','.join(s.engagement)}")
    (ziel / "seiten.tsv").write_text("\n".join(zeilen), encoding="utf-8")
    (ziel / "archiv_uebersprungen.tsv").write_text("\n".join(lauf.archiv_uebersprungen), encoding="utf-8")
    (ziel / "downloads.tsv").write_text(
        "\n".join(["datei\tgefunden_auf", *(f"{d}\t{q}" for d, q in sorted(lauf.downloads.items()))]),
        encoding="utf-8")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("start", help="Startseite des Sportbunds")
    ap.add_argument("--ziel", required=True, type=Path, help="Ausgabeordner (Scratchpad)")
    ap.add_argument("--max-seiten", type=int, default=400)
    ap.add_argument("--neueste", type=int, default=30,
                    help="so viele der neuesten Archivbeiträge unabhängig vom Slug lesen")
    ap.add_argument("--unsicher", action="store_true",
                    help="TLS-Zertifikat nicht prüfen (nur wenn die Seite sonst nicht erreichbar ist)")
    args = ap.parse_args()

    lauf = durchlaufe(args.start, args.max_seiten, args.neueste, args.unsicher)
    _entferne_rahmentext(lauf.seiten)
    schreibe(lauf, args.ziel)
    anzahl = {g: sum(s.grund == g for s in lauf.seiten) for g in ("fest", "slug", "neueste")}
    print(f"Seiten gelesen: {len(lauf.seiten)} (fest {anzahl['fest']}, Archiv per Slug "
          f"{anzahl['slug']}, neueste {anzahl['neueste']}) | Archivbeiträge übersprungen: "
          f"{len(lauf.archiv_uebersprungen)} | laut Sitemap ignoriert (Anhänge, Produkte, Termine, "
          f"Schlagwörter): {lauf.ignoriert} | Downloads: {len(lauf.downloads)} | Ausgabe: {args.ziel}")


if __name__ == "__main__":
    main()
