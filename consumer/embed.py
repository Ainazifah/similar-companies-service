from functools import lru_cache

from fastembed import TextEmbedding

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSIONS = 384

_model: TextEmbedding | None = None


def _get_model() -> TextEmbedding:
    global _model
    if _model is None:
        _model = TextEmbedding(model_name=MODEL_NAME)
    return _model


@lru_cache(maxsize=10_000)
def embed(text: str) -> tuple[float, ...]:
    """Embed one description. Cached, because many companies share the same text."""
    vector = next(iter(_get_model().embed([text])))
    return tuple(float(x) for x in vector)