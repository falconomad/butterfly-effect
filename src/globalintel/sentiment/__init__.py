"""Market sentiment: how news about S&P 500 companies is worded. Apart from the economic engine.

This package shares the news source, the company list and small helpers with the engine. It never
reads or writes the engine's scores, events or evidence, and the engine never reads this package.
tests/test_sentiment_apart.py checks that. See docs/sentiment.md.
"""

from ..health import DATA as ENGINE
from ..health import ROOT

HOME = ENGINE.parent / "sentiment"     # beside the engine's folder, not in it
TABLES = ROOT / "data" / "sentiment"
RULES = "names-1"        # which company a headline is about: names.py, mentions.py, data/sentiment
FIGURES = "figures-1"    # how the day and the changes are calculated: figures.py

__all__ = ["FIGURES", "HOME", "ROOT", "RULES", "TABLES"]
