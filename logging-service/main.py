import hazelcast
import asyncio
import os
from fastapi import FastAPI

app = FastAPI()

HZ_HOSTS = os.getenv(
    "HAZELCAST_HOSTS",
    "hazelcast-1:5701,hazelcast-2:5701,hazelcast-3:5701"
).split(",")
SERVICE_NAME = os.getenv("SERVICE_NAME", "logging-service")

hz_client = None
storage = None


@app.on_event("startup")
async def startup():
    global hz_client, storage
    for attempt in range(15):
        try:
            hz_client = hazelcast.HazelcastClient(
                cluster_members=HZ_HOSTS,
                cluster_name="dev",
            )
            storage = hz_client.get_map("transactions").blocking()
            print(f"[{SERVICE_NAME}] Connected to Hazelcast cluster at {HZ_HOSTS}")
            return
        except Exception as e:
            print(f"[{SERVICE_NAME}] Hazelcast connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    raise RuntimeError(f"[{SERVICE_NAME}] Could not connect to Hazelcast after 15 attempts")


@app.on_event("shutdown")
async def shutdown():
    if hz_client:
        hz_client.shutdown()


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
