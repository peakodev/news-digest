"""Find logged news that may cover the same event as a candidate.

Two rankings are merged by rank: embeddings (same meaning, other words or language) and BM25
(same names, versions, numbers). An arXiv or CVE number found in both texts goes first.
The result is a hint: Claude decides whether it is a duplicate, an update or other news.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

_ID = re.compile(r"arxiv[^\s\d]{0,12}[\s:/]?(\d{4}\.\d{4,5})|(cve-\d{4}-\d{4,7})", re.I)
_WORD = re.compile(r"\w+")
RRF_K = 60


def exact_ids(text: str) -> set[str]:
    """arXiv and CVE numbers named in the text or in its links."""
    return {f"arXiv:{a}" if a else c.upper() for a, c in _ID.findall(text)}


def _tokens(text: str) -> list[str]:
    # Seven letters are a rough stem: enough for Ukrainian and English endings.
    return [w[:7] for w in _WORD.findall(text.lower())]


def bm25(docs: list[str], queries: list[str], k1: float = 1.2, b: float = 0.75) -> list[dict[int, float]]:
    """For each query, {document index: score} of the documents that share a word with it."""
    counts = [Counter(_tokens(d)) for d in docs]
    lengths = [sum(c.values()) for c in counts]
    average = sum(lengths) / max(len(docs), 1) or 1
    index = defaultdict(list)
    for i, c in enumerate(counts):
        for word, n in c.items():
            index[word].append((i, n))
    out = []
    for q in queries:
        scores: dict[int, float] = defaultdict(float)
        for word in set(_tokens(q)):
            found = index.get(word, [])
            idf = math.log(1 + (len(docs) - len(found) + 0.5) / (len(found) + 0.5))
            for i, n in found:
                scores[i] += idf * n * (k1 + 1) / (n + k1 * (1 - b + b * lengths[i] / average))
        out.append(dict(scores))
    return out


def choose(sims, words: dict[int, float], same_id: set[int], k: int,
           min_sim: float, min_words: float) -> list[int]:
    """Indexes of up to k documents, best first. `sims` holds a cosine similarity per document,
    or is None when there are no embeddings."""
    ranks: dict[int, float] = defaultdict(float)
    by_words = sorted(words, key=words.get, reverse=True)
    for r, i in enumerate(by_words, 1):
        ranks[i] += 1 / (RRF_K + r)
    if sims is not None:
        for r, i in enumerate(sorted(range(len(sims)), key=lambda i: -sims[i]), 1):
            ranks[i] += 1 / (RRF_K + r)
    good = {i for i in ranks if words.get(i, 0) >= min_words
            or (sims is not None and sims[i] >= min_sim)} | same_id
    return sorted(good, key=lambda i: (i not in same_id, -ranks.get(i, 0)))[:k]
