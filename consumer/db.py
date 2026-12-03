import os
from pathlib import Path

import psycopg

from consumer.clean import CompanyUpsert, StatusChange

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"


def database_url() -> str:
    port = os.environ.get("POSTGRES_PORT", "5432")
    default = f"postgresql://postgres:postgres@127.0.0.1:{port}/companies"
    return os.environ.get("DATABASE_URL", default)


def init_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()


def vector_literal(vector) -> str | None:
    if vector is None:
        return None
    return "[" + ",".join(str(x) for x in vector) + "]"


UPSERT_COMPANY = """
INSERT INTO companies
    (registration_no, company_name, nature_of_business, state, industry,
     data_updated_at, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
ON CONFLICT (registration_no) DO UPDATE SET
    company_name       = EXCLUDED.company_name,
    nature_of_business = EXCLUDED.nature_of_business,
    state              = EXCLUDED.state,
    industry           = EXCLUDED.industry,
    data_updated_at    = EXCLUDED.data_updated_at,
    embedding          = EXCLUDED.embedding
WHERE companies.data_updated_at IS NULL
   OR EXCLUDED.data_updated_at > companies.data_updated_at
"""

APPLY_STATUS = """
INSERT INTO companies (registration_no, status, status_updated_at)
VALUES (%s, 'struck_off', %s)
ON CONFLICT (registration_no) DO UPDATE SET
    status            = 'struck_off',
    status_updated_at = EXCLUDED.status_updated_at
WHERE companies.status_updated_at IS NULL
   OR EXCLUDED.status_updated_at > companies.status_updated_at
"""


def upsert_company(conn, company: CompanyUpsert, vector) -> None:
    conn.execute(UPSERT_COMPANY, (
        company.registration_no, company.company_name, company.nature_of_business,
        company.state, company.industry, company.updated_at, vector_literal(vector),
    ))


def apply_status_change(conn, change: StatusChange) -> None:
    conn.execute(APPLY_STATUS, (change.registration_no, change.updated_at))


def reject(conn, message_id: str | None, reason: str, body: bytes) -> None:
    conn.execute(
        "INSERT INTO rejected_events (message_id, reason, raw_body) "
        "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
        (message_id, reason, body.decode("utf-8", errors="replace")),
    )