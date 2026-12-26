"""The same agent behind the AgentCore Runtime contract: POST /invocations, GET /ping. With PROTOCOL=MCP it is a tool server on 8000.
Payload {"mode": "ask"} runs the agent once, {"mode": "hello"} just answers, {"mode": "stream", "seconds": N} sends one line a second,
{"mode": "work", "run": id} starts a thread that writes the time to DynamoDB every second until the session ends."""
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loop

MCP, busy = os.environ.get("PROTOCOL") == "MCP", threading.Event()


def work(run):
    import boto3
    t = boto3.client("dynamodb", region_name=loop.REGION); n = 0
    while True:
        t.put_item(TableName=os.environ["HEARTBEAT_TABLE"], Item={"run": {"S": run}, "n": {"N": str(n)}, "at": {"N": f"{time.time():.3f}"}}); n += 1; time.sleep(1)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def reply(self, body, code=200):
        b = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.reply({"status": "HealthyBusy" if busy.is_set() else "Healthy"})
    def do_POST(self):
        p = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        if MCP: return self.mcp(p)
        mode = p.get("mode", "ask")
        if mode == "stream":
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.send_header("connection", "close"); self.end_headers(); self.close_connection = True
            for i in range(int(p.get("seconds", 60))):
                self.wfile.write(f"data: {i} {time.time():.3f}\n\n".encode()); self.wfile.flush(); time.sleep(1)
            return
        if mode == "work":
            busy.set(); threading.Thread(target=work, args=(p["run"],), daemon=True).start(); return self.reply({"started": p["run"]})
        self.reply(loop.converse_agent() if mode == "ask" else {"hello": True})
    def mcp(self, p):
        if "id" not in p: self.send_response(202); self.send_header("content-length", "0"); return self.end_headers()
        r = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "re-09-mcp", "version": "1"}},
             "tools/list": {"tools": [{"name": "lookup_order", "description": "주문 상태 조회", "inputSchema": loop.SCHEMA}]}}.get(p.get("method"), {})
        self.reply({"jsonrpc": "2.0", "id": p["id"], "result": r})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000 if MCP else 8080), H).serve_forever()
