# Software architecture hw

## Build

To run this services, all you need to do is run a docker compose from the root directory

```bash
docker-compose up --build
```

## Protocol examples

Below you can see some examples of how to use the protocol from terminal

```bash
curl -X POST "http://localhost:8000/transaction?user_id=user1&amount=100"
{"transaction_id":"de29d6df-604b-490f-affb-ca08140b2eaa","balance":100.0}%
```

```bash
curl "http://localhost:8000/user/user1"
{"balance":100.0,"transactions":[{"transaction_id":"de29d6df-604b-490f-affb-ca08140b2eaa","user_id":"user1","amount":100.0,"timestamp":1771709971.406234}]}%
```

```bash
curl -X POST "http://localhost:8000/transaction?user_id=user2&amount=100"
{"transaction_id":"14106f1c-14b7-4ebb-9771-fe042f0f64d8","balance":100.0}%
```

```bash
curl "http://localhost:8000/user/user1"
{"balance":100.0,"transactions":[{"transaction_id":"de29d6df-604b-490f-affb-ca08140b2eaa","user_id":"user1","amount":100.0,"timestamp":1771709971.406234}]}%
```

```bash
curl "http://localhost:8000/accounts"
{"user1":100.0,"user2":100.0}%
```

```bash
curl -X POST "http://localhost:8000/transaction?user_id=user2&amount=100"
{"transaction_id":"000264f2-023d-4993-b689-999284d41b77","balance":200.0}%
```

```bash
[$] curl "http://localhost:8000/accounts"
{"user1":100.0,"user2":200.0}%
```

```bash
[$] curl -X POST "http://localhost:8000/reset"
{"status":"all systems reset"}%
```

```bash
[$] curl "http://localhost:8000/accounts"
{}%
```

## Performance test

To run the performance test use this command:

```bash
python3.11 perf_client.py
```

or if you wabt to change the test values you can do it like this:

```bash
python3.11 perf_client.py --clients 10 --tx-per-client 10000 --amount 1.0
```

You can adjust the arguments:
- `--clients` — number of concurrent clients (default: 10)
- `--tx-per-client` — transactions per client (default: 10000)
- `--amount` — amount to add/subtract per transaction (default: 1.0)