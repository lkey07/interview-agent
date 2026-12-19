"""Deterministic local vectors for functional smoke tests."""

import math
import re
import unicodedata
from hashlib import blake2b

from langchain_core.embeddings import Embeddings


class LocalTestEmbeddings(Embeddings):
    dimensions = 256

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        normalized = unicodedata.normalize('NFC', text.casefold())
        for token in re.findall(r'\w+', normalized):
            digest = blake2b(token.encode('utf-8'), digest_size=4).digest()
            vector[int.from_bytes(digest, 'little') % self.dimensions] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if not norm:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]
