import time, uuid, httpx, os, random
import hazelcast
import asyncio
from fastapi import FastAPI, HTTPException

app = FastAPI()

CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
SERVICE_NAME = os.getenv("SERVICE_NAME", "facade-service")
SERVICE_HOST = os.getenv("SERVICE_HOST", "facade-service")
SERVICE_PORT = int(os.getenv("SERVICE_PORT", "8000"))
SERVICE_ID = f"{SERVICE_NAME}-{SERVICE_HOST}"

stats = {
    "total_logging_time": 0.0,
    "total_counter_time": 0.0,
    "request_count": 0,
}

hz_client = None
message_queue = None


async def read_kv(key: str) -> str:
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(f"{CONSUL_URL}/v1/kv/{key}?raw=true")
        resp.raise_for_status()
        return resp.text.strip()


async def discover_service(service_name: str) -> list[str]:
    """Return base URLs for all healthy instances of service_name."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(
            f"{CONSUL_URL}/v1/health/service/{service_name}?passing=true"
        )
        resp.raise_for_status()
        instances = resp.json()
    if not instances:
        raise HTTPException(status_code=503, detail=f"No healthy {service_name} instances")
    return [
        f"http://{inst['Service']['Address']}:{inst['Service']['Port']}"
        for inst in instances
    ]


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
    global hz_client, message_queue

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
            print(f"[{SERVICE_NAME}] Connected to Hazelcast at {hz_hosts}")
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


async def call_logging(method: str, path: str, **kwargs):
    urls = await discover_service("logging-service")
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


async def call_counter(method: str, path: str, **kwargs):
    urls = await discover_service("counter-service")
    random.shuffle(urls)
    for url in urls:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await getattr(client, method)(f"{url}{path}", **kwargs)
                resp.raise_for_status()
                return resp
        except Exception:
            continue
    raise HTTPException(status_code=503, detail="All counter-service instances unavailable")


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
    print(f"[{SERVICE_NAME}] Queued message id={msg_id} text={text!r}")

    await call_logging("post", "/log", json={**payload, "transaction_id": msg_id, "user_id": "msg"})
    return {"id": msg_id, "status": "queued"}


@app.get("/messages")
async def get_messages():
    log_resp = await call_logging("get", "/logs/msg")
    logs = log_resp.json()

    ms_urls = await discover_service("messages-service")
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

    start_count = time.time()
    res = await call_counter("post", "/update", params={"user_id": user_id, "amount": amount})
    stats["total_counter_time"] += time.time() - start_count
    balance_data = res.json()

    stats["request_count"] += 1
    return {"transaction_id": transaction_id, "balance": balance_data["balance"]}


@app.get("/user/{user_id}")
async def get_user_info(user_id: str):
    res_b = await call_counter("get", f"/balance/{user_id}")
    res_l = await call_logging("get", f"/logs/{user_id}")
    return {
        "balance": res_b.json().get("balance"),
        "transactions": res_l.json(),
    }


@app.get("/accounts")
async def get_all_accounts():
    res = await call_counter("get", "/balances")
    return res.json()


@app.get("/stats")
async def get_performance_stats():
    return stats


@app.post("/reset")
async def reset_all():
    global stats
    stats = {"total_logging_time": 0.0, "total_counter_time": 0.0, "request_count": 0}
    await call_logging("post", "/reset")
    await call_counter("post", "/reset")
    return {"status": "all systems reset"}
