# Design

## Overview

```
feed -> RabbitMQ (company-events) -> consumer -> Postgres + pgvector -> API -> portal
```

- **Consumer** reads each event, cleans it, embeds the business description, and upserts the company.
- **API** takes a registration number and returns the most similar companies. The similarity search runs in Postgres.
- The same code and data were loaded twice (full replay) with identical results, see "Testing".

## Decisions

### Idempotent consumer
RabbitMQ delivers at least once, so duplicates are normal. Every write is safe to repeat:
- `registration_no` is the primary key, so a repeated event updates the same row.
- The message is acked only after the Postgres commit. A crash between commit and ack causes a redelivery, which is harmless.

### Latest information wins, using the source time
Messages can arrive out of order. An event is applied only if its `updatedAt` is newer than the stored one:
```sql
ON CONFLICT (registration_no) DO UPDATE SET ...
WHERE companies.data_updated_at IS NULL OR EXCLUDED.data_updated_at > companies.data_updated_at
```
Data events and struck-off events have separate timestamps (`data_updated_at`, `status_updated_at`), so their relative order does not matter.

### No lost companies
- Bad fields never drop a company. Missing values are stored as NULL.
- Unusable messages (invalid JSON, no valid registration number, bad `data`) go to `rejected_events` with a reason and the raw body, then are acked. They are deduplicated by AMQP `message_id`.
- Rejected messages are stored in Postgres rather than a dead-letter queue, because the registry team owns `company-events` and it must be declared durable with no extra arguments.

### Cleaning (`consumer/clean.py`)
One pure function, `parse_event`, turns raw bytes into `CompanyUpsert`, `StatusChange` or `Rejected`. It is easy to test because it has no I/O.

| Problem in the feed | Handling |
|---|---|
| Duplicate events | Idempotent upsert |
| Older event arriving late | Ignored by the timestamp check |
| Broken JSON, `null`, non-object | Rejected, reason stored |
| Missing, integer or malformed registration number | Rejected (`SYN-` + 6 digits required) |
| Spaces or lowercase in registration number | Trimmed and uppercased |
| Timestamps: `+08:00`, `Z`, no timezone, epoch milliseconds | All converted to UTC |
| Missing or unreadable `updatedAt` | Stored as NULL, which counts as oldest |
| `data` is not an object | Rejected |
| `company-struck-off` | `status = 'struck_off'` |
| Very long, repeated descriptions | Repeats collapsed, capped at 500 characters |
| Empty or null description | Company kept, embedding NULL |
| Inconsistent state casing | Title case |

### Embeddings
- Model: `paraphrase-multilingual-MiniLM-L12-v2` through fastembed (CPU, 384 dimensions, about 220 MB).
- Chosen because descriptions mix English and Malay (for example "Boutique hotel in Penang" and "Hotel butik di Seremban"). An English-only model would not place them together. The multilingual model fits the 384-dimension column.
- Only `nature_of_business` is embedded, not the company name.
- Embeddings are cached by text, because many companies share identical descriptions.

### Similarity query (API)
- Cosine distance (`<=>`), calculated in Postgres.
- Many companies share a description, so scores tie. Ties are ordered by same industry, then same state, then registration number, so results are stable.
- The company itself and struck-off companies are excluded.
- Errors: 400 malformed number, 404 unknown company, 422 bad `limit`, 503 database unavailable. A company without a description returns 200 with an empty list.

## Assumptions
1. A timestamp with no timezone is Malaysia time (+08:00). In the feed, these line up with their neighbours in +08:00 time.
2. Struck-off companies stay in the table but are never recommended.
3. A newer data event does not bring a struck-off company back. Only a status event changes `status`.
4. The newest event replaces all fields, even if its description is empty. This could overwrite a good description with NULL. I treated the latest information as the truth.
5. A company with no description gets an empty list, not a fallback.
6. A struck-off event for an unknown company creates a placeholder row.

## Testing
- 23 automated tests (`uv run python -m pytest`): cleaning, embeddings, and the API (tie-break, hidden companies, limit, 400/404/422/503, empty list).
- **Replay test:** loaded the feed, republished all 2,518 messages, and ran the consumer again. Counts were identical both times: 2,000 companies, 1,961 with embeddings, 8 struck off, 25 rejected events.
- Late events were checked directly: `SYN-000264` kept its newer description although an older event arrived after it.

## Measured
- About 20 ms per API request after warm-up (first request about 0.23 s), local machine, 2,000 companies.
- On Windows, connecting through `localhost` took 130 s, while `127.0.0.1` took 0.03 s (IPv6 tried first, Docker listens on IPv4). Defaults use `127.0.0.1`.
- Recommendation quality was checked by eye on `SYN-001550` (a cafe): all 10 results were Food & Beverage. This is one example, not a systematic evaluation.

## At 10x volume
- **Batching:** embed and write in batches and commit per batch, instead of one message at a time. Ack the batch after the commit.
- **More consumers:** run several consumers on the same queue. Upserts are safe under concurrency, and the timestamp guard handles ordering.
- **Search:** at 2,000 rows an exact scan is fast. At larger scale, take candidates from the HNSW index (`ORDER BY embedding <=> ... LIMIT 100`) and re-rank them with the tie-breaks. Tune `hnsw.ef_search`.
- **Serving:** run several API instances behind a pool, cache responses per company (invalidate when a company changes), or precompute neighbours.
- **Failures:** add a retry limit and a dead-letter path, agreed with the registry team since they own the queue.
- **Monitoring:** queue depth and consumer lag, rejected events per reason, API p95 latency and 5xx rate, and the embedding cache hit rate.

## What's left
- The HNSW index is created, but the current query probably does not use it, because the extra sort keys force an exact sort. Confirm with `EXPLAIN ANALYZE`.
- A message that always fails with an unexpected error is requeued immediately and could loop forever. Needs a retry limit.
- Systematic evaluation of recommendation quality, for example precision of the top 10 by industry, and comparison with another embedding model.
- Fallback to same-industry companies when there is no description.
- Structured logging, CI, and Dockerfiles for the consumer and API.
- Replace `httpx` with `httpx2` in the dev dependencies (test warning).

## AI tools used
Claude (Anthropic) was used as a tutor and pair-programmer: explaining RabbitMQ, pgvector, Docker and the task; drafting the first versions of the cleaning step, consumer, API and tests; and helping debug Windows-specific problems. I ran every command and test, checked the results against the data, and can walk through every file.