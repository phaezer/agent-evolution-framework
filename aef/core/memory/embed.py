"""Text to vectors, on this machine. The offline fallback only matches shared words, and its name says so."""

from __future__ import annotations

import hashlib
import math
import os
import re
from functools import lru_cache
from typing import Any

DIMENSIONS = 384
MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class HashingEmbedder:
    name = "lexical-hash-384"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(text) for text in texts]

    @staticmethod
    def _one(text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        for word in re.findall(r"[a-z0-9_]{3,}", text.lower()):
            value = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
            vector[value % DIMENSIONS] += 1.0 if value >> 63 else -1.0
        size = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / size for x in vector]


class ModelEmbedder:
    name = MODEL

    def __init__(self) -> None:
        from fastembed import TextEmbedding

        self._model: Any = TextEmbedding(MODEL, cache_dir=os.path.expanduser(os.environ.get("AEF_MODEL_CACHE", "~/.cache/aef-models")))

    def embed(self, texts: list[str]) -> list[list[float]]:
        # pi-lens-ignore: unchecked-numeric-parse-python -- numpy numbers
        return [[float(x) for x in vector] for vector in self._model.embed(texts)]


@lru_cache(maxsize=1)
def embedder() -> HashingEmbedder | ModelEmbedder:
    return HashingEmbedder() if os.environ.get("AEF_EMBEDDER") == "lexical" else ModelEmbedder()
