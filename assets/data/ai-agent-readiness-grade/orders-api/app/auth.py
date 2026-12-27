"""Machine clients. Only a SHA-256 of each random 256-bit key is stored; the key itself is shown once, at creation."""
import hashlib
import secrets


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def new_client(store, client_id, scopes, per_minute=60, daily_orders=50):
    key = secrets.token_urlsafe(32)
    store.put_client({"key_hash": digest(key), "id": client_id, "scopes": sorted(scopes), "active": True,
                      "per_minute": per_minute, "daily_orders": daily_orders})
    return key


def authenticate(store, header):
    kind, _, key = header.partition(" ")
    if kind != "Bearer" or not key:
        return None
    client = store.get_client(digest(key))
    return client if client and client["active"] else None
