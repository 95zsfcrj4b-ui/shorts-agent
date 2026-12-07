"""Offline tests: no API keys or network needed.  Run:  python -m pytest -q"""
import json

import pytest

from agent import dedupe
from agent.captions import chunk_words
from agent.schemas import Script
from agent.scriptwriter import validate, word_count
from agent.tts import Word, estimate_timings

DEMO = json.load(open("fixtures/demo_script.json"))


def test_demo_script_is_valid():
    s = Script.model_validate(DEMO)
    assert validate(s) == []
    assert 55 <= word_count(s) <= 115


def test_validate_catches_problems():
    bad = dict(DEMO)
    bad["scenes"] = DEMO["scenes"][:1]
    bad["sources"] = []
    problems = validate(Script.model_validate(bad))
    assert any("words" in p for p in problems)
    assert any("sources" in p.lower() for p in problems)


def test_duplicate_titles_and_scripts():
    past = [{"title": "Why Costco Refuses to Raise the $1.50 Hot Dog", "subject": "Costco",
             "created_at": "2099-01-01T00:00:00+00:00"}]
    assert dedupe.is_duplicate_title("Why Costco refuses to raise its $1.50 hot dog price", "Costco", past, 30)
    assert dedupe.is_duplicate_title("How IKEA's maze works", "Costco", past, 30)  # same company recently
    assert dedupe.is_duplicate_title("How IKEA's maze makes you spend", "IKEA", past, 30) is None
    text = " ".join(s["narration"] for s in DEMO["scenes"])
    assert dedupe.is_duplicate_script(text, [text])
    assert not dedupe.is_duplicate_script(text, ["A totally different script about airline credit cards."])


def test_timings_and_captions():
    words = estimate_timings("Costco's hot dog has cost a dollar fifty since 1985.".split(), 3.0)
    assert words[0].start < words[-1].end <= 3.0
    assert all(w.end > w.start for w in words)
    chunks = chunk_words(words)
    assert sum(len(c) for c in chunks) == len(words)
    assert all(len(c) <= 3 for c in chunks)


def test_word_type():
    w = Word("hi", 0.1, 0.2)
    assert w.end > w.start
