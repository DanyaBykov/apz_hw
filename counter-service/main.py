import aiomysql
import asyncio
import os
import httpx
from fastapi import FastAPI

app = FastAPI()

CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
SERVICE_NAME = os.getenv("SERVICE_NAME", "counter-service")
SERVICE_HOST = os.getenv("SERVICE_HOST", "counter-service")
SERVICE_PORT = int(os.getenv("SERVICE_PORT", "8002"))
SERVICE_ID = f"{SERVICE_NAME}-{SERVICE_HOST}"

DB_HOST = os.getenv("DB_HOST", "mysql")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_USER = os.getenv("DB_USER", "user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "password")
DB_NAME = os.getenv("DB_NAME", "counters")

pool = None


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
    global pool

    try:
        await register_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul registration failed (continuing): {e}")

    queue_name = await read_kv("config/mq/queue_name")
    hz_hosts = await read_kv("config/hazelcast/hosts")
    print(f"[{SERVICE_NAME}] MQ config from Consul KV: queue={queue_name} hz_hosts={hz_hosts}")

    for attempt in range(15):
        try:
            pool = await aiomysql.create_pool(
                host=DB_HOST, port=DB_PORT,
                user=DB_USER, password=DB_PASSWORD,
                db=DB_NAME, autocommit=True,
            )
            break
        except Exception as e:
            print(f"[{SERVICE_NAME}] DB connection attempt {attempt + 1} failed: {e}")
            await asyncio.sleep(3)
    else:
        raise RuntimeError(f"[{SERVICE_NAME}] Could not connect to MySQL after 15 attempts")

    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("""
                CREATE TABLE IF NOT EXISTS balances (
                    user_id VARCHAR(255) PRIMARY KEY,
                    balance DOUBLE NOT NULL DEFAULT 0.0
                )
            """)
    print(f"[{SERVICE_NAME}] Connected to MySQL")


@app.on_event("shutdown")
async def shutdown():
    if pool is not None:
        pool.close()
        await pool.wait_closed()
    try:
        await deregister_consul()
    except Exception as e:
        print(f"[{SERVICE_NAME}] Consul deregistration failed: {e}")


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
