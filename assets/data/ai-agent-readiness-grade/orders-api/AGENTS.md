# Notes for coding agents

- `app/core.py` holds the rules and knows nothing about HTTP servers or AWS. Keep it that way.
- `Memory` and `Dynamo` in `app/store.py` must keep the same methods and the same answers. Change both together.
- Add a new error through `Problem` with a stable `code`. Never put request content in a log entry.
- A change of a route or a field starts in the API contract, then the code.
- Do not add dependencies to `app/`. Do not edit `template.yaml` without asking.
