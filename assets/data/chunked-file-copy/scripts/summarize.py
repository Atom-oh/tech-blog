"""measured/의 원자료를 본문과 그림이 쓰는 숫자로 모은다.  summarize.py <measured 폴더> > summary.json"""
import json, statistics as st, sys
from collections import defaultdict
from pathlib import Path

D = Path(sys.argv[1])
PUT, GET, STORE = .0045 / 1000, .00035 / 1000, .025          # 서울, 달러
GIB = 1 << 30


def rows(name):
    return [json.loads(l) for l in (D / name).read_text().splitlines() if l.startswith("{")]


def group(data, *keys):
    g = defaultdict(list)
    for r in data:
        g[" ".join(str(r[k]) for k in keys)].append(r)
    return g


def mid(values):
    v = sorted(values)
    return {"n": len(v), "median": round(st.median(v), 3), "min": round(v[0], 3), "max": round(v[-1], 3)}


out = {}
edits = rows("edits.jsonl")
out["base"] = {f"{r['method']} {r['avg'] // 1024}": {k: r[k] for k in ("chunks", "lists", "mean", "at_max")} for r in edits if r["test"] == "base"}
out["edits"] = {k: {"chunks": mid([r["chunks"] for r in g]), "chunk_bytes": mid([r["chunk_bytes"] for r in g]), "list_bytes": mid([r["list_bytes"] for r in g]),
                    "sent": mid([r["chunk_bytes"] + r["list_bytes"] for r in g]), "puts": mid([r["chunks"] + r["lists"] for r in g]),
                    "sent_flat_list": mid([r["chunk_bytes"] + r["flat_list_bytes"] for r in g])}
                for k, g in group([r for r in edits if r["test"] == "edit"], "method", "avg", "kind", "where").items()}
out["spread"] = {k: {"share": mid([r["chunk_bytes"] / GIB for r in g]), "chunks": mid([r["chunks"] for r in g])} for k, g in group(rows("spread.jsonl"), "avg", "edits").items()}
out["opaque"] = {k: {"share": mid([r["chunks"] / r["total_chunks"] for r in g]), "chunks": mid([r["chunks"] for r in g]), "bytes": mid([r["chunk_bytes"] for r in g]), "size": g[0]["size"]}
                 for k, g in group(rows("opaque.jsonl"), "way").items()}
out["tar"] = {f"{r['new']} {r['avg'] // 1024}": {"share": round(r["chunk_bytes"] / r["size"], 4), "bytes": r["chunk_bytes"], "size": r["size"]} for r in rows("tar.jsonl")}

up = rows("upload.jsonl")
out["upload"] = {k: {**{f: mid([r[f] for r in g]) for f in ("sent", "put", "get", "db", "sec", "restore_sec")}, "restored": sum(r["restored"] for r in g)} for k, g in group(up, "method", "edit").items()}
out["upload_all_restored"] = [sum(r["restored"] for r in up), len(up)]
copy = rows("copy.jsonl")
out["copy"] = {k: {"sec": mid([r["sec"] for r in g]), "requests": g[0]["requests"], "same": all(r["same"] for r in g)} for k, g in group([r for r in copy if r["test"] == "copy"], "way", "size").items()}
out["copy_wire"] = {"read": mid([r["wire"][0] for r in copy if r.get("way") == "list"]), "write": mid([r["wire"][1] for r in copy if r.get("way") == "list"])}
out["copy_check"] = [r for r in copy if r["test"] in ("copy-check", "prepare")]
out["read"] = {k: {"sec": mid([r["sec"] for r in g]), "get": g[0]["get"], "ok": all(r["ok"] for r in g)} for k, g in group([r for r in rows("read.jsonl") if r["test"] == "read"], "way").items()}
out["race"] = {k: {"rounds": len(g), "versions": mid([r["versions"] for r in g]), "refused": mid([r["refused"] for r in g]), "other": sum(len(r["other"]) for r in g)} for k, g in group(rows("race.jsonl"), "people", "guarded").items()}
out["names"] = [sum(r["winners"] == 1 and r["points_to_winner"] for r in rows("names.jsonl")), len(rows("names.jsonl"))]
out["cost_per_gib"] = {k.split()[1]: {"first_put_usd": round((v["chunks"] + v["lists"]) * PUT, 8), "read_get_usd": round((v["chunks"] + v["lists"]) * GET, 8),
                                      "months_of_storage": round((v["chunks"] + v["lists"]) * PUT / STORE, 1)} for k, v in out["base"].items() if k.startswith("content")}
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
print()
