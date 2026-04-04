import time, uuid, httpx, os, random
from fastapi import FastAPI, HTTPException

app = FastAPI()

LOGGING_URLS = os.getenv(
    "LOGGING_SERVICE_URLS",
    "http://logging-service-1:8001,http://logging-service-2:8001,http://logging-service-3:8001"
).split(",")
COUNT_URL = os.getenv("COUNTER_SERVICE_URL", "http://counter-service:8002")

stats = {
    "total_logging_time": 0.0,
    "total_counter_time": 0.0,
    "request_count": 0,
}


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
