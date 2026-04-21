import hazelcast
import asyncio
import os
from fastapi import FastAPI

app = FastAPI()

HZ_HOSTS = os.getenv(
    "HAZELCAST_HOSTS",
    "hazelcast-1:5701,hazelcast-2:5701,hazelcast-3:5701"
).split(",")
SERVICE_NAME = os.getenv("SERVICE_NAME", "messages-service")

hz_client = None
message_queue = None
messages_store: list = []
consumer_task = None


@app.on_event("startup")
async def startup():
    global hz_client, message_queue, consumer_task
    for attempt in range(15):
        try:
            hz_client = hazelcast.HazelcastClient(
                cluster_members=HZ_HOSTS,
                cluster_name="dev",
            )
            message_queue = hz_client.get_queue("messages-queue").blocking()
            print(f"[{SERVICE_NAME}] Connected to Hazelcast cluster at {HZ_HOSTS}")
            break
        except Exception as e:
            print(f"[{SERVICE_NAME}] Hazelcast connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    else:
        raise RuntimeError(f"[{SERVICE_NAME}] Could not connect to Hazelcast after 15 attempts")

    consumer_task = asyncio.create_task(_consume_loop())


@app.on_event("shutdown")
async def shutdown():
    if consumer_task:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
    if hz_client:
        hz_client.shutdown()


async def _consume_loop():
    loop = asyncio.get_running_loop()
    while True:
        try:
            msg = await loop.run_in_executor(None, lambda: message_queue.poll(timeout=1))
            if msg is not None:
                messages_store.append(msg)
                print(f"[{SERVICE_NAME}] Consumed message: {msg}")
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[{SERVICE_NAME}] Consumer error: {e}")
            await asyncio.sleep(1)


@app.get("/messages")
async def get_messages():
    print(f"[{SERVICE_NAME}] Returning {len(messages_store)} messages")
    return messages_store
