import aiomysql
import asyncio
import os
from fastapi import FastAPI

app = FastAPI()

DB_HOST = os.getenv("DB_HOST", "mysql")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "password")
DB_NAME = os.getenv("DB_NAME", "counters")

pool = None


@app.on_event("startup")
async def startup():
    global pool
    for attempt in range(15):
        try:
            pool = await aiomysql.create_pool(
                host=DB_HOST, port=DB_PORT,
                user=DB_USER, password=DB_PASSWORD,
                db=DB_NAME, autocommit=True,
            )
            break
        except Exception as e:
            print(f"DB connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    else:
        raise RuntimeError("Could not connect to MySQL after 15 attempts")

    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("""
                CREATE TABLE IF NOT EXISTS balances (
                    user_id VARCHAR(255) PRIMARY KEY,
                    balance DOUBLE NOT NULL DEFAULT 0.0
                )
            """)
    print("counter-service connected to MySQL")


@app.on_event("shutdown")
async def shutdown():
    pool.close()
    await pool.wait_closed()


@app.post("/update")
async def update_balance(user_id: str, amount: float):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("""
                INSERT INTO balances (user_id, balance) VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE balance = balance + VALUES(balance)
            """, (user_id, amount))
            await cur.execute("SELECT balance FROM balances WHERE user_id = %s", (user_id,))
            row = await cur.fetchone()
    return {"balance": row[0]}


@app.get("/balance/{user_id}")
async def get_balance(user_id: str):
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT balance FROM balances WHERE user_id = %s", (user_id,))
            row = await cur.fetchone()
    return {"balance": row[0] if row else 0.0}


@app.get("/balances")
async def get_all_balances():
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT user_id, balance FROM balances")
            rows = await cur.fetchall()
    return {row[0]: row[1] for row in rows}


@app.post("/reset")
async def reset_balances():
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("DELETE FROM balances")
    return {"status": "balances cleared"}
