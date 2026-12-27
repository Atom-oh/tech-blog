# Testing

```bash
python3 -m unittest discover -s tests -v
```

The tests need no network and no AWS account. `tests/test_api.py` calls `handle()` with the in-memory store. To run the same cases against the DynamoDB
store, install `moto[dynamodb]` first; without it those cases are skipped. Write one test per rule and name it after the rule.
