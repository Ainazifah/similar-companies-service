from contextlib import asynccontextmanager

import logging

logger = logging.getLogger("uvicorn.error")

import psycopg
from fastapi import FastAPI, HTTPException, Query
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import BaseModel

from consumer.clean import normalize_reg
from consumer.db import database_url

pool = ConnectionPool(database_url(), min_size=1, max_size=5, open=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(title="Similar companies", lifespan=lifespan)


class SimilarCompany(BaseModel):
    registration_no: str
    company_name: str | None
    industry: str | None
    state: str | None
    similarity: float


class SimilarResponse(BaseModel):
    registration_no: str
    similar: list[SimilarCompany]


TARGET_SQL = """
SELECT embedding IS NOT NULL FROM companies WHERE registration_no = %s
"""

SIMILAR_SQL = """
SELECT c.registration_no, c.company_name, c.industry, c.state,
       1 - (c.embedding <=> t.embedding) AS similarity
FROM companies t
JOIN companies c
  ON c.registration_no <> t.registration_no
 AND c.status = 'active'
 AND c.embedding IS NOT NULL
WHERE t.registration_no = %s
ORDER BY c.embedding <=> t.embedding,
         (c.industry IS NOT DISTINCT FROM t.industry) DESC,
         (c.state IS NOT DISTINCT FROM t.state) DESC,
         c.registration_no
LIMIT %s
"""


@app.get("/companies/{registration_no}/similar", response_model=SimilarResponse)
def similar_companies(registration_no: str, limit: int = Query(10, ge=1, le=50)):
    reg = normalize_reg(registration_no)
    if reg is None:
        raise HTTPException(status_code=400, detail="invalid registration number")

    try:
        with pool.connection(timeout=3) as conn:
            target = conn.execute(TARGET_SQL, (reg,)).fetchone()
            if target is None:
                raise HTTPException(status_code=404, detail="company not found")
            if not target[0]:  # company has no description, so no embedding
                return SimilarResponse(registration_no=reg, similar=[])
            rows = conn.execute(SIMILAR_SQL, (reg, limit)).fetchall()
    except (psycopg.OperationalError, PoolTimeout):
        logger.exception("database error")
        raise HTTPException(status_code=503, detail="database unavailable")

    return SimilarResponse(
        registration_no=reg,
        similar=[
            SimilarCompany(registration_no=r[0], company_name=r[1], industry=r[2],
                           state=r[3], similarity=round(float(r[4]), 4))
            for r in rows
        ],
    )