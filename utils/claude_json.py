"""Anführungszeichen-Reparatur für die Textrettung im Reranking (B-25, C-20).

Seit E-14 Schritt 2 antworten alle Claude-Aufrufe über ein festes Schema (`utils/claude_aufruf.py`).
Nur wenn eine Reranking-Antwort abgeschnitten ist, liest `api/matching/engine.py` den Rohtext selbst und
braucht diese Reparatur.
"""
import re


def repariere_anfuehrungszeichen(text: str) -> str:
    # Claude öffnet Zitate mit „ und schließt sie oft mit geradem " — das beendet den JSON-String
    # mitten im Text. Das gerade Zeichen nach einem offenen „ wird zum typografischen “.
    return re.sub(r"„([^\"„“\n]*)\"", r"„\1“", text)
