"""How often does the search find the page that a question was written for?"""
import json
import random

from .store import add_chunks, search


def load_pairs(path="pairs.json"):
    with open(path) as file:
        return json.load(file)


def hit_rate(pairs, count=3):
    hits = 0
    for pair in pairs:
        found = search(pair["question"], count)
        hits += any(pair["expected"] in passage["text"] for passage in found)
    return hits / len(pairs)


def tune(pairs):
    """Choose how many passages to show."""
    random.shuffle(pairs)
    best = max(range(1, 21), key=lambda count: hit_rate(pairs, count))
    return best, hit_rate(pairs, best)
