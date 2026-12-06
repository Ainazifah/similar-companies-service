import psycopg
import pytest
from fastapi.testclient import TestClient

from api.main import app
from consumer.db import database_url, init_schema, vector_literals

DIM = 384


def unit(k):
    return [1.0 if i == k else 0.0 for i in range(DIM)]


# registration_no, name, industry, state, status, embedding
ROWS = [
    ("SYN-990001", "Target Co", "Retail", "Selangor", "active", unit(0)),
    ("SYN-990002", "Twin Same Place", "Retail", "Selangor", "active", unit(0)),
    ("SYN-990003", "Twin Other State", "Retail", "Johor", "active", unit(0)),
    ("SYN-990005", "Struck Off Twin", "Retail", "Selangor", "struck_off", unit(0)),
    ("SYN-990006", "No Description", "Retail", "Selangor", "active", None),
]


def cleanup():
    with psycopg.connect(database_url()) as conn:
        conn.execute("DELETE FROM companies WHERE registration_no LIKE 'SYN-99%'")
        conn.commit()


@pytest.fixture(scope="module")
def client():
    with psycopg.connect(database_url()) as conn:
        init_schema(conn)
    cleanup()
    with psycopg.connect(database_url()) as conn:
        for reg, name, industry, state, status, vec in ROWS:
            conn.execute(
                "INSERT INTO companies (registration_no, company_name, industry, state, "
                "status, embedding) VALUES (%s, %s, %s, %s, %s, %s::vector)",
                (reg, name, industry, state, status, vector_literal(vec)),
            )
        conn.commit()
    with TestClient(app) as test_client:
        yield test_client
    cleanup()


def regs(response):
    return [item["registration_no"] for item in response.json()["similar"]]


def test_returns_card_fields_most_similar_first(client):
    response = client.get("/companies/SYN-990001/similar")
    assert response.status_code == 200
    first = response.json()["similar"][0]
    assert set(first) == {"registration_no", "company_name", "industry", "state", "similarity"}
    assert first["similarity"] == 1.0


def test_ties_prefer_same_industry_then_same_state(client):
    found = regs(client.get("/companies/SYN-990001/similar"))
    assert found[:2] == ["SYN-990002", "SYN-990003"]


def test_company_itself_is_not_recommended(client):
    assert "SYN-990001" not in regs(client.get("/companies/SYN-990001/similar"))


def test_struck_off_companies_are_not_recommended(client):
    assert "SYN-990005" not in regs(client.get("/companies/SYN-990001/similar"))


def test_limit_is_respected(client):
    assert len(regs(client.get("/companies/SYN-990001/similar?limit=2"))) == 2


def test_limit_out_of_range_is_422(client):
    assert client.get("/companies/SYN-990001/similar?limit=100").status_code == 422


def test_company_without_description_gets_empty_list(client):
    response = client.get("/companies/SYN-990006/similar")
    assert response.status_code == 200
    assert response.json()["similar"] == []


def test_unknown_company_is_404(client):
    assert client.get("/companies/SYN-999999/similar").status_code == 404


def test_malformed_registration_number_is_400(client):
    assert client.get("/companies/abc/similar").status_code == 400


def test_lowercase_registration_number_is_accepted(client):
    assert client.get("/companies/syn-990001/similar").status_code == 200


def test_database_down_is_503(client, monkeypatch):
    def broken(*args, **kwargs):
        raise psycopg.OperationalError("down")

    monkeypatch.setattr("api.main.pool.connection", broken)
    assert client.get("/companies/SYN-990001/similar").status_code == 503