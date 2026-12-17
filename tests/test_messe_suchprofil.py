"""B-28: Umrechnung der Ollama-Zeitfelder im Messskript."""
from scripts.messe_suchprofil import kennzahlen


def test_kennzahlen_aus_ollama_antwort():
    antwort = {
        "total_duration": 187_100_000_000,
        "load_duration": 700_000_000,
        "prompt_eval_count": 865,
        "prompt_eval_duration": 2_800_000_000,
        "eval_count": 190,
        "eval_duration": 144_600_000_000,
    }
    k = kennzahlen(antwort)
    assert k["gesamt_s"] == 187.1
    assert k["laden_s"] == 0.7
    assert k["prompt_tok_s"] == 308.9
    assert k["ausgabe_tok_s"] == 1.3


def test_fehlende_felder_ergeben_null_statt_fehler():
    k = kennzahlen({})
    assert k["gesamt_s"] == 0.0
    assert k["prompt_tok_s"] is None and k["ausgabe_tok_s"] is None
