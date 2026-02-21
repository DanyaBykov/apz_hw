from fastapi import FastAPI
from typing import Dict, List

app = FastAPI()

storage: Dict[str, dict] = {}

@app.post("/log")
async def log_transaction(data: dict):
    t_id = data.get("transaction_id")
    storage[t_id] = data
    print(f"Logged: {t_id} for User: {data.get('user_id')}")
    return {"status": "success"}

@app.get("/logs/{user_id}")
async def get_user_logs(user_id: str):
    """Returns all transactions for a specific user"""
    return [msg for msg in storage.values() if msg.get("user_id") == user_id]

@app.post("/reset")
async def reset_logs():
    storage.clear()
    return {"status": "logs cleared"}