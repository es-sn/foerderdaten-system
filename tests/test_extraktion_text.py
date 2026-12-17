"""Wie viel Text die Extraktion sieht (E-14 Maßnahme 6, Review Befunde 4, 8, 12)."""
from ki_pipeline import extraktion
from ki_pipeline.config import KIPipelineSettings
from ki_pipeline.extraktion import _claude_text, _ollama_payload


def test_ollama_bekommt_kontextfenster():
    """Ohne num_ctx schneidet Ollama bei 2.048 Token still ab — 4.000 Zeichen passen nicht hinein."""
    settings = KIPipelineSettings()
    optionen = _ollama_payload("prompt", settings)["options"]
    assert optionen["num_ctx"] == settings.extraktion_num_ctx
    assert optionen["temperature"] == 0
    # grob 3,5 Zeichen je Token, plus Prompt-Gerüst und Antwort: das Fenster muss reichen
    assert settings.extraktion_num_ctx * 3.5 > settings.extraktion_max_zeichen_qwen + 4000


def test_claude_bekommt_beschreibung_und_seitentext():
    text = _claude_text("Teaser.", "Bedingungen: bis 5.000 Euro.", 1000)
    assert text.startswith("Teaser.")
    assert "bis 5.000 Euro" in text


def test_claude_ohne_seitentext():
    assert _claude_text("Nur Teaser.", None, 1000) == "Nur Teaser."


def test_claude_text_wird_gekappt():
    assert len(_claude_text("a" * 50, "b" * 5000, 300)) == 300


class _Antwort:
    def raise_for_status(self): pass
    def json(self): return {"message": {"content": '{"themenfelder": [], "foerderarten": []}'}}


def test_qwen_pfad_laeuft_und_sieht_nur_die_beschreibung(monkeypatch):
    """Regression 2026-10-21: Der qwen-Pfad warf NameError (Zeile aus dem Claude-Pfad), der Wochenlauf brach ab."""
    gesendet: list[dict] = []

    class _Client:
        def __init__(self, **_): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def post(self, url, json):
            gesendet.append(json)
            return _Antwort()

    monkeypatch.setattr(extraktion.httpx, "Client", _Client)
    settings = KIPipelineSettings()
    ergebnis = extraktion._extrahiere_via_ollama("Titel", "Geber", "x" * 9000, settings)

    assert ergebnis is not None
    prompt = gesendet[0]["messages"][1]["content"]
    assert "x" * settings.extraktion_max_zeichen_qwen in prompt
    assert "x" * (settings.extraktion_max_zeichen_qwen + 1) not in prompt
