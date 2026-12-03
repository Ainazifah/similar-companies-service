import asyncio
import os

import aio_pika
import psycopg

from consumer import db
from consumer.clean import Rejected, StatusChange, parse_event
from consumer.embed import embed

QUEUE_NAME = "company-events"


def rabbitmq_url() -> str:
    port = os.environ.get("RABBITMQ_PORT", "5672")
    return os.environ.get("RABBITMQ_URL", f"amqp://guest:guest@127.0.0.1:{port}/")


def handle(conn, body: bytes, message_id: str | None) -> None:
    """Process one message. Commits to Postgres before returning."""
    try:
        result = parse_event(body)
        if isinstance(result, Rejected):
            db.reject(conn, message_id, result.reason, body)
        elif isinstance(result, StatusChange):
            db.apply_status_change(conn, result)
        else:
            text = result.nature_of_business
            vector = embed(text) if text else None
            db.upsert_company(conn, result, vector)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


async def main() -> None:
    conn = psycopg.connect(db.database_url())
    try:
        db.init_schema(conn)
        connection = await aio_pika.connect_robust(rabbitmq_url())
        async with connection:
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=10)
            queue = await channel.declare_queue(QUEUE_NAME, durable=True)

            done = 0
            async with queue.iterator() as messages:
                async for message in messages:
                    # The message is acked only after handle() has committed.
                    async with message.process(requeue=True):
                        await asyncio.to_thread(
                            handle, conn, message.body, message.message_id
                        )
                    done += 1
                    if done % 100 == 0:
                        print(f"processed {done} messages", flush=True)
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("stopped")