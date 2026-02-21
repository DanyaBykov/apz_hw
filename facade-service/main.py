import time, uuid, httpx, os
from fastapi import FastAPI
from typing import Dict

app = FastAPI()

LOG_URL = os.getenv("LOGGING_SERVICE_URL", "http://logging-service:8001")
COUNT_URL = os.getenv("COUNTER_SERVICE_URL", "http://counter-service:8002")

stats = {
    "total_logging_time": 0.0,
    "total_counter_time": 0.0,
    "request_count": 0
}

@app.post("/transaction")
async def handle_transaction(user_id: str, amount: float):
    transaction_id = str(uuid.uuid4())
    payload = {
        "transaction_id": transaction_id,
        "user_id": user_id, 
        "amount": amount,
        "timestamp": time.time()
    }

    async with httpx.AsyncClient() as client:
        start_log = time.time()
        await client.post(f"{LOG_URL}/log", json=payload)
        stats["total_logging_time"] += (time.time() - start_log)

        start_count = time.time()
        res = await client.post(f"{COUNT_URL}/update", params={"user_id": user_id, "amount": amount})
        stats["total_counter_time"] += (time.time() - start_count)
        
        balance_data = res.json()
    
    stats["request_count"] += 1
    return {"transaction_id": transaction_id, "balance": balance_data['balance']}

@app.get("/user/{user_id}")
async def get_user_info(user_id: str):
    """Returns user balance and all their transactions"""
    async with httpx.AsyncClient() as client:
        res_b = await client.get(f"{COUNT_URL}/balance/{user_id}")
        res_l = await client.get(f"{LOG_URL}/logs/{user_id}")
    
    return {
        "balance": res_b.json().get("balance"),
        "transactions": res_l.json()
    }

@app.get("/accounts")
async def get_all_accounts():
    """Returns balances for all clients"""
    async with httpx.AsyncClient() as client:
        res = await client.get(f"{COUNT_URL}/balances")
    return res.json()

@app.get("/stats")
async def get_performance_stats():
    """Endpoint to read accumulated timing """
    return stats

@app.post("/reset")
async def reset_all():
    """Resets timers and triggers memory clear in sub-services """
    global stats
    stats = {"total_logging_time": 0.0, "total_counter_time": 0.0, "request_count": 0}
    async with httpx.AsyncClient() as client:
        await client.post(f"{LOG_URL}/reset")
        await client.post(f"{COUNT_URL}/reset")
    return {"status": "all systems reset"}