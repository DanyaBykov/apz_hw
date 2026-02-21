# apz_hw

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