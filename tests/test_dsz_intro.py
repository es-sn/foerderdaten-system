"""D-27: DSZ-Einleitung trotz leerem grid-container am Seitenanfang."""
from bs4 import BeautifulSoup

from crawler.dsz import _intro_text

FOOTER = '<div class="grid-container"><a>Datenschutz</a> <a>Impressum</a></div>'


def _seite(*container: str) -> BeautifulSoup:
    return BeautifulSoup("<body>" + "".join(container) + "</body>", "html.parser")


def _grid(text: str = "", headline: str | None = None) -> str:
    kopf = f'<div class="row"><h3 class="headline">{headline}</h3></div>' if headline else ""
    return f'<div class="grid-container">{kopf}<div class="row">{text}</div></div>'


def test_leerer_container_oben_wird_uebersprungen():
    soup = _seite(_grid(), _grid("Die Stiftung wurde 1968 errichtet."),
                  _grid("Luftfahrt", headline="Förderschwerpunkte"), FOOTER)
    assert _intro_text(soup) == "Die Stiftung wurde 1968 errichtet."


def test_alte_struktur_ohne_leeren_container():
    soup = _seite(_grid("Einleitung."), _grid("Text", headline="Förderschwerpunkte"), FOOTER)
    assert _intro_text(soup) == "Einleitung."


def test_ohne_einleitung_kein_text_aus_sektionen():
    soup = _seite(_grid(), _grid("Text", headline="Förderschwerpunkte"), FOOTER)
    assert _intro_text(soup) is None


def test_stub_seite_ohne_sektionen_nimmt_nicht_den_footer():
    assert _intro_text(_seite(_grid(), FOOTER)) is None
    assert _intro_text(_seite(_grid("Kurztext."), FOOTER)) == "Kurztext."
