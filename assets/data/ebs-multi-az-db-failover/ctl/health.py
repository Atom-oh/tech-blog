"""Protocol-level liveness: a TCP accept is not 'serving' (PG keeps listening through a shutdown checkpoint)."""
import socket
import struct


def pg_startup_packet(user: str = "bench", db: str = "bench") -> bytes:
    body = struct.pack("!I", 196608) + b"user\0" + user.encode() + b"\0database\0" + db.encode() + b"\0\0"
    return struct.pack("!I", len(body) + 4) + body


def pg_state(first: bytes) -> str:
    """'ok' when the server asks for auth (or already says ready); 'not_ready' on 57P03 (starting/shutting down/recovery)."""
    if not first:
        return "bad"
    if first[:1] in (b"R", b"Z"):
        return "ok"
    if first[:1] == b"E":
        return "not_ready" if b"57P03" in first else "error"
    return "bad"


def db_ok(engine: str, ip: str, timeout: float = 0.5) -> bool:
    port = 3306 if engine == "mysql" else 5432
    try:
        with socket.create_connection((ip, port), timeout=timeout) as s:
            s.settimeout(timeout)
            if engine == "mysql":  # mysqld closes its listeners when shutdown begins; the greeting proves it is serving
                return bool(s.recv(1))
            s.sendall(pg_startup_packet())
            # an auth/hba error still means a backend is serving: never fail over on it
            return pg_state(s.recv(256)) in ("ok", "error")
    except OSError:
        return False
