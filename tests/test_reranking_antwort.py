"""Auswertung der Reranking-Antwort, auch wenn sie abgeschnitten ist (B-24, B-25)."""
from api.matching.engine import _RerankAntwort, _RerankBewertung, _bewertungen_aus_antwort
from utils.claude_aufruf import ClaudeAntwort


def test_schemagerechte_antwort():
    daten = _RerankAntwort(bewertungen=[
        _RerankBewertung(id="a", rating=80, begruendung="passt"),
        _RerankBewertung(id="b", rating=10),
    ])
    antwort = ClaudeAntwort(daten=daten, input_tokens=1, output_tokens=1, stop_reason="end_turn")
    assert _bewertungen_aus_antwort(antwort) == [
        {"id": "a", "rating": 80, "begruendung": "passt"},
        {"id": "b", "rating": 10, "begruendung": None},
    ]


def test_abgeschnittene_antwort_rettet_vollstaendige_eintraege():
    """Bricht die Antwort mitten im dritten Eintrag ab, bleiben die ersten zwei erhalten."""
    text = (
        '{"bewertungen": [{"id": "a", "rating": 80, "begruendung": "passt"}, '
        '{"id": "b", "rating": 10}, {"id": "c", "rati'
    )
    antwort = ClaudeAntwort(daten=None, input_tokens=1, output_tokens=1, stop_reason="max_tokens", text=text)
    gerettet = _bewertungen_aus_antwort(antwort)
    assert [b["id"] for b in gerettet] == ["a", "b"]


def test_leere_antwort():
    antwort = ClaudeAntwort(daten=None, input_tokens=1, output_tokens=0, stop_reason="end_turn", text="")
    assert _bewertungen_aus_antwort(antwort) == []
