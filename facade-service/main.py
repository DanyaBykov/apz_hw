import time, uuid, httpx, os, random
import hazelcast
import asyncio
from fastapi import FastAPI, HTTPException

app = FastAPI()

LOGGING_URLS = os.getenv(
    "LOGGING_SERVICE_URLS",
    "http://logging-service-1:8001,http://logging-service-2:8001,http://logging-service-3:8001"
).split(",")
COUNT_URL = os.getenv("COUNTER_SERVICE_URL", "http://counter-service:8002")
MESSAGES_URLS = os.getenv(
    "MESSAGES_SERVICE_URLS",
    "http://messages-service-1:8003,http://messages-service-2:8003"
).split(",")
HZ_HOSTS = os.getenv(
    "HAZELCAST_HOSTS",
    "hazelcast-1:5701,hazelcast-2:5701,hazelcast-3:5701"
).split(",")

stats = {
    "total_logging_time": 0.0,
    "total_counter_time": 0.0,
    "request_count": 0,
}

hz_client = None
message_queue = None


@app.on_event("startup")
async def startup():
    global hz_client, message_queue
    for attempt in range(15):
        try:
            hz_client = hazelcast.HazelcastClient(
                cluster_members=HZ_HOSTS,
                cluster_name="dev",
            )
            message_queue = hz_client.get_queue("messages-queue").blocking()
            print(f"[facade-service] Connected to Hazelcast at {HZ_HOSTS}")
            return
        except Exception as e:
            print(f"[facade-service] Hazelcast connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    raise RuntimeError("[facade-service] Could not connect to Hazelcast after 15 attempts")


@app.on_event("shutdown")
async def shutdown():
    if hz_client:
        hz_client.shutdown()


async def call_logging(method: str, path: str, **kwargs):
    """Pick a random logging-service instance; fall back to next if unavailable."""
    urls = LOGGING_URLS.copy()
    random.shuffle(urls)
    for url in urls:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await getattr(client, method)(f"{url}{path}", **kwargs)
                resp.raise_for_status()
                return resp
        except Exception:
            continue
    raise HTTPException(status_code=503, detail="All logging-service instances unavailable")


@app.post("/message")
async def post_message(text: str):
    if message_queue is None:
        raise HTTPException(status_code=503, detail="Queue not available")

    msg_id = str(uuid.uuid4())
    payload = {"id": msg_id, "text": text, "timestamp": time.time()}

    loop = asyncio.get_running_loop()
    queued = await loop.run_in_executor(None, lambda: message_queue.offer(payload))
    if not queued:
        raise HTTPException(status_code=503, detail="Message queue is full")
    print(f"[facade-service] Queued message id={msg_id} text={text!r}")

    await call_logging("post", "/log", json={**payload, "transaction_id": msg_id, "user_id": "msg"})

    return {"id": msg_id, "status": "queued"}


@app.get("/messages")
async def get_messages():
    log_resp = await call_logging("get", "/logs/msg")
    logs = log_resp.json()

    ms_urls = MESSAGES_URLS.copy()
    random.shuffle(ms_urls)
    ms_messages = None
    chosen_url = None
    for url in ms_urls:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                ms_resp = await client.get(f"{url}/messages")
                ms_resp.raise_for_status()
                ms_messages = ms_resp.json()
                chosen_url = url
                break
        except Exception:
            continue
    if ms_messages is None:
        raise HTTPException(status_code=503, detail="All messages-service instances unavailable")

    return {
        "from_logging_service": logs,
        "from_messages_service": ms_messages,
        "messages_service_url": chosen_url,
    }


@app.post("/transaction")
async def handle_transaction(user_id: str, amount: float):
    transaction_id = str(uuid.uuid4())
    payload = {
        "transaction_id": transaction_id,
        "user_id": user_id,
        "amount": amount,
        "timestamp": time.time(),
    }

    start_log = time.time()
    await call_logging("post", "/log", json=payload)
    stats["total_logging_time"] += time.time() - start_log

    async with httpx.AsyncClient() as client:
        start_count = time.time()
        res = await client.post(f"{COUNT_URL}/update", params={"user_id": user_id, "amount": amount})
        stats["total_counter_time"] += time.time() - start_count
        balance_data = res.json()

    stats["request_count"] += 1
    return {"transaction_id": transaction_id, "balance": balance_data["balance"]}


@app.get("/user/{user_id}")
async def get_user_info(user_id: str):
    async with httpx.AsyncClient() as client:
        res_b = await client.get(f"{COUNT_URL}/balance/{user_id}")
    res_l = await call_logging("get", f"/logs/{user_id}")
    return {
        "balance": res_b.json().get("balance"),
        "transactions": res_l.json(),
    }


@app.get("/accounts")
async def get_all_accounts():
    async with httpx.AsyncClient() as client:
        res = await client.get(f"{COUNT_URL}/balances")
    return res.json()


@app.get("/stats")
async def get_performance_stats():
    return stats


@app.post("/reset")
async def reset_all():
    global stats
    stats = {"total_logging_time": 0.0, "total_counter_time": 0.0, "request_count": 0}
    await call_logging("post", "/reset")
    async with httpx.AsyncClient() as client:
        await client.post(f"{COUNT_URL}/reset")
    return {"status": "all systems reset"}
