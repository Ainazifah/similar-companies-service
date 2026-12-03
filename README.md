# Similar Companies Service

Powers the "Similar companies" panel on the OneCredit portal.

- **Consumer**: reads company events from RabbitMQ (`company-events`), cleans them, embeds each company's business description, and stores everything in Postgres (pgvector).
- **API**: given a company's registration number, returns its most similar companies. The similarity search runs in Postgres with pgvector.

Design decisions, assumptions and open items are in [DESIGN.md](DESIGN.md).

## Requirements

- Docker (running)
- [uv](https://docs.astral.sh/uv/) (installs Python 3.14 for you)
- [just](https://github.com/casey/just)
- **Windows:** run every command in **Git Bash** (the Justfile needs bash)
- Internet on the first run only: the embedding model (about 220 MB) is downloaded once

## Quick start

```bash
just setup      # install dependencies
just up         # start Postgres (pgvector) and RabbitMQ
just publish    # publish the registry feed to the queue
```

### 1. Start the consumer

```bash
uv run python -m consumer.main
```

It prints `processed 100 messages`, `processed 200 messages`, and so on. The feed has 2,518 messages. When the counter reaches `processed 2500 messages` and stops (the last 18 are processed but not printed), the queue is empty. Press `Ctrl+C`.

The consumer creates its tables on start (`sql/schema.sql`), so no manual database setup is needed.

### 2. Start the API (in a second terminal)

```bash
uv run uvicorn api.main:app
```

### 3. Try it

```bash
curl http://127.0.0.1:8000/companies/SYN-001550/similar
```

Or open the same URL in a browser. Interactive docs are at http://127.0.0.1:8000/docs.

### Run the tests

```bash
uv run python -m pytest -v
```

Postgres must be running (`just up`). The API tests insert a few test rows (`SYN-99xxxx`) and delete them afterwards, so loaded data is untouched. The first run downloads the embedding model.

### Reset everything

```bash
just down       # stops the containers and deletes all data
just up
```

## API

### `GET /companies/{registration_no}/similar?limit=10`

`limit` is optional (default 10, from 1 to 50).

```json
{
  "registration_no": "SYN-001550",
  "similar": [
    {
      "registration_no": "SYN-000539",
      "company_name": "Seri Sejahtera Food Sdn. Bhd.",
      "industry": "Food & Beverage",
      "state": "Johor",
      "similarity": 1.0
    },
    {
      "registration_no": "SYN-001650",
      "company_name": "Everbright Pacific Food Sdn. Bhd.",
      "industry": "Food & Beverage",
      "state": "Kuala Lumpur",
      "similarity": 0.9497
    }
  ]
}
```

Results are ordered most similar first. Each item has what the portal needs to draw a card, plus the registration number for the click-through. The company itself and struck-off companies are never returned.

| Status | When |
|---|---|
| 200 | Success. `similar` is an empty list if the company has no business description. |
| 400 | The registration number is malformed (expected `SYN-` followed by 6 digits) |
| 404 | No such company |
| 422 | `limit` is out of range |
| 503 | The database is unreachable |

## Configuration

Defaults work with `docker-compose.yml`. Override with environment variables:

| Variable | Default |
|---|---|
| `DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:5432/companies` |
| `RABBITMQ_URL` | `amqp://guest:guest@127.0.0.1:5672/` |
| `POSTGRES_PORT`, `RABBITMQ_PORT` | used in the default URLs above |

The defaults use `127.0.0.1` rather than `localhost`. On some Windows machines `localhost` resolves to IPv6 first, and every connection stalls while Docker (IPv4 only) is tried.

## Project layout

```
consumer/   queue consumer
  clean.py    parse and clean one raw message (pure function)
  embed.py    embedding model wrapper (cached)
  db.py       Postgres writes (upsert, status change, rejected events)
  main.py     RabbitMQ loop: save first, ack after commit
api/        FastAPI service
sql/        schema.sql (tables and indexes)
tests/      cleaning, embedding and API tests
producer/   provided: replays data/feed.jsonl onto the queue
```