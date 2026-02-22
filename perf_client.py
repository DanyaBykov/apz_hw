import argparse
import threading
import time
from dataclasses import dataclass

import requests

FACADE_URL = "http://localhost:8000"


@dataclass
class WorkerResult:
    success: int = 0
    failed: int = 0
    status_422: int = 0


def worker(user_id: str, n: int, amount: float, result: WorkerResult, shared_id: str | None = None) -> None:
    target_user = shared_id if shared_id is not None else user_id
    with requests.Session() as session:
        for _ in range(n):
            try:
                response = session.post(
                    f"{FACADE_URL}/transaction",
                    params={"user_id": target_user, "amount": amount},
                    timeout=10,
                )
                if response.status_code == 200:
                    result.success += 1
                else:
                    result.failed += 1
                    if response.status_code == 422:
                        result.status_422 += 1
            except requests.RequestException:
                result.failed += 1


def reset_system() -> None:
    requests.post(f"{FACADE_URL}/reset", timeout=20)


def read_stats() -> dict:
    response = requests.get(f"{FACADE_URL}/stats", timeout=20)
    response.raise_for_status()
    return response.json()


def print_stats_contribution(stats: dict, elapsed: float) -> None:
    log_time = float(stats.get("total_logging_time", 0.0))
    counter_time = float(stats.get("total_counter_time", 0.0))
    requests_count = int(stats.get("request_count", 0))
    print(
        "Service contribution: "
        f"logging={log_time:.3f}s, counter={counter_time:.3f}s, "
        f"facade_count={requests_count}"
    )
    if elapsed > 0:
        print(
            "Share of total elapsed: "
            f"logging={100 * log_time / elapsed:.2f}%, "
            f"counter={100 * counter_time / elapsed:.2f}%"
        )


def run_scenario_1(num_clients: int, tx_per_client: int, amount: float) -> None:
    print("Running scenario 1...")
    reset_system()
    threads: list[threading.Thread] = []
    results: list[WorkerResult] = []
    start = time.time()

    for i in range(num_clients):
        res = WorkerResult()
        results.append(res)
        thread = threading.Thread(target=worker, args=(f"user{i + 1}", tx_per_client, amount, res))
        threads.append(thread)
        thread.start()

    for thread in threads:
        thread.join()

    elapsed = time.time() - start
    total = num_clients * tx_per_client
    success = sum(r.success for r in results)
    failed = sum(r.failed for r in results)
    failed_422 = sum(r.status_422 for r in results)
    print(f"Scenario 1: total={total}, success={success}, failed={failed}, 422={failed_422}")
    print(f"Scenario 1 throughput: {success / elapsed:.2f} req/s, elapsed={elapsed:.2f}s")

    for i in range(num_clients):
        response = requests.get(f"{FACADE_URL}/user/user{i + 1}", timeout=20)
        payload = response.json()
        print(f"user{i + 1} -> balance={payload.get('balance')}, tx={len(payload.get('transactions', []))}")

    stats = read_stats()
    print_stats_contribution(stats, elapsed)


def run_scenario_2(num_clients: int, tx_per_client: int, amount: float) -> None:
    print("\nRunning scenario 2...")
    reset_system()
    shared_id = "shared_user"
    threads: list[threading.Thread] = []
    results: list[WorkerResult] = []
    start = time.time()

    for i in range(num_clients):
        res = WorkerResult()
        results.append(res)
        thread = threading.Thread(target=worker, args=(f"user{i + 1}", tx_per_client, amount, res, shared_id))
        threads.append(thread)
        thread.start()

    for thread in threads:
        thread.join()

    elapsed = time.time() - start
    total = num_clients * tx_per_client
    success = sum(r.success for r in results)
    failed = sum(r.failed for r in results)
    failed_422 = sum(r.status_422 for r in results)
    print(f"Scenario 2: total={total}, success={success}, failed={failed}, 422={failed_422}")
    print(f"Scenario 2 throughput: {success / elapsed:.2f} req/s, elapsed={elapsed:.2f}s")

    response = requests.get(f"{FACADE_URL}/user/{shared_id}", timeout=20)
    payload = response.json()
    print(f"shared_user -> balance={payload.get('balance')}, tx={len(payload.get('transactions', []))}")

    stats = read_stats()
    print_stats_contribution(stats, elapsed)


def main() -> None:
    parser = argparse.ArgumentParser(description="Performance client for microservice task")
    parser.add_argument("--clients", type=int, default=10, help="Number of concurrent clients")
    parser.add_argument("--tx-per-client", type=int, default=10000, help="Transactions per client")
    parser.add_argument("--amount", type=float, default=1.0, help="Amount to add/subtract per transaction")
    args = parser.parse_args()

    run_scenario_1(args.clients, args.tx_per_client, args.amount)
    run_scenario_2(args.clients, args.tx_per_client, args.amount)


if __name__ == "__main__":
    main()
