import hazelcast
import asyncio
import os
import httpx
from fastapi import FastAPI

app = FastAPI()

CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
SERVICE_NAME = os.getenv("SERVICE_NAME", "logging-service")
SERVICE_HOST = os.getenv("SERVICE_HOST", "logging-service-1")
SERVICE_PORT = int(os.getenv("SERVICE_PORT", "8001"))
SERVICE_ID = f"{SERVICE_NAME}-{SERVICE_HOST}"

hz_client = None
storage = None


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
    global hz_client, storage

    try:
        await register_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul registration failed (continuing): {e}")

    hz_hosts_str = await read_kv("config/hazelcast/hosts")
    hz_hosts = hz_hosts_str.split(",")
    print(f"[{SERVICE_NAME}] Read Hazelcast hosts from Consul KV: {hz_hosts}")

    for attempt in range(15):
        try:
            hz_client = hazelcast.HazelcastClient(
                cluster_members=hz_hosts,
                cluster_name="dev",
            )
            storage = hz_client.get_map("transactions").blocking()
            print(f"[{SERVICE_NAME}] Connected to Hazelcast cluster at {hz_hosts}")
            return
        except Exception as e:
            print(f"[{SERVICE_NAME}] Hazelcast connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    raise RuntimeError(f"[{SERVICE_NAME}] Could not connect to Hazelcast after 15 attempts")


@app.on_event("shutdown")
async def shutdown():
    if hz_client:
        hz_client.shutdown()
    try:
        await deregister_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul deregistration failed: {e}")


@app.post("/log")
async def log_transaction(data: dict):
    t_id = data.get("transaction_id")
    storage.put(t_id, data)
    print(f"[{SERVICE_NAME}] Logged: {t_id} for user: {data.get('user_id')}")
    return {"status": "success"}


@app.get("/logs/{user_id}")
async def get_user_logs(user_id: str):
    all_entries = storage.values()
    return [msg for msg in all_entries if msg.get("user_id") == user_id]


@app.post("/reset")
async def reset_logs():
    storage.clear()
    return {"status": "logs cleared"}
