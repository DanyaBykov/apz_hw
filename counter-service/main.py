from fastapi import FastAPI
from typing import Dict

app = FastAPI()

balances: Dict[str, float] = {}

@app.post("/update")
async def update_balance(user_id: str, amount: float):
    current = balances.get(user_id, 0.0)
    new_balance = current + amount
    balances[user_id] = new_balance
    return {"balance": new_balance}

@app.get("/balance/{user_id}")
async def get_balance(user_id: str):
    """Returns balance for a specific user"""
    return {"balance": balances.get(user_id, 0.0)}

@app.get("/balances")
async def get_all_balances():
    """Returns all user balances"""
    return balances

@app.post("/reset")
async def reset_balances():
    balances.clear()
    return {"status": "balances cleared"}