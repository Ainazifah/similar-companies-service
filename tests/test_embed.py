import numpy as np

from consumer.embed import DIMENSIONS, embed


def cosine(a, b):
    a, b = np.array(a), np.array(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


def test_embedding_has_expected_size():
    assert len(embed("Boutique hotel in Penang")) == DIMENSIONS


def test_same_meaning_in_malay_and_english_is_closer_than_unrelated():
    hotel_ms = embed("Hotel butik di Seremban")
    hotel_en = embed("Boutique hotel in Penang")
    gloves_en = embed("Production of rubber gloves for export")
    assert cosine(hotel_ms, hotel_en) > cosine(hotel_ms, gloves_en)


def test_same_text_gives_same_vector():
    assert embed("Bakery") == embed("Bakery")