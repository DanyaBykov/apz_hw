import hazelcast
import asyncio
import os
import httpx
from fastapi import FastAPI

app = FastAPI()

CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
SERVICE_NAME = os.getenv("SERVICE_NAME", "messages-service")
SERVICE_HOST = os.getenv("SERVICE_HOST", "messages-service-1")
SERVICE_PORT = int(os.getenv("SERVICE_PORT", "8003"))
SERVICE_ID = f"{SERVICE_NAME}-{SERVICE_HOST}"

hz_client = None
message_queue = None
messages_store: list = []
consumer_task = None


async def read_kv(key: str) -> str:
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(f"{CONSUL_URL}/v1/kv/{key}?raw=true")
        resp.raise_for_status()
        return resp.text.strip()


async def register_consul():
    payload = {
        "ID": SERVICE_ID,
        "Name": SERVICE_NAME,
        "Address": SERVICE_HOST,
        "Port": SERVICE_PORT,
        "Check": {
            "HTTP": f"http://{SERVICE_HOST}:{SERVICE_PORT}/health",
            "Interval": "10s",
            "Timeout": "2s",
            "DeregisterCriticalServiceAfter": "30s",
        },
    }
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.put(f"{CONSUL_URL}/v1/agent/service/register", json=payload)
        resp.raise_for_status()
    print(f"[{SERVICE_NAME}] Registered with Consul as {SERVICE_ID}")


async def deregister_consul():
    async with httpx.AsyncClient(timeout=5.0) as client:
        await client.put(f"{CONSUL_URL}/v1/agent/service/deregister/{SERVICE_ID}")
    print(f"[{SERVICE_NAME}] Deregistered from Consul")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.on_event("startup")
async def startup():
    global hz_client, message_queue, consumer_task

    try:
        await register_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul registration failed (continuing): {e}")

    hz_hosts_str = await read_kv("config/hazelcast/hosts")
    hz_hosts = hz_hosts_str.split(",")
    queue_name = await read_kv("config/mq/queue_name")
    print(f"[{SERVICE_NAME}] Consul KV: hz_hosts={hz_hosts} queue={queue_name}")

    for attempt in range(15):
        try:
            hz_client = hazelcast.HazelcastClient(
                cluster_members=hz_hosts,
                cluster_name="dev",
            )
            message_queue = hz_client.get_queue(queue_name).blocking()
            print(f"[{SERVICE_NAME}] Connected to Hazelcast cluster at {hz_hosts}")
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
    try:
        await deregister_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul deregistration failed: {e}")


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
