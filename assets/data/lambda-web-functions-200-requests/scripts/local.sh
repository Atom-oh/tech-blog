#!/usr/bin/env bash
# AWS 없이 내 컴퓨터에서 앱을 한 프로세스로 띄우고, 두 경로에 40명을 동시에 보내 섞인 답을 센다.
set -euo pipefail
cd "$(dirname "$0")"
WORKDIR=$(mktemp -d); export WORKDIR; pid=
trap '[ -z "$pid" ] || kill "$pid"; rm -rf "$WORKDIR"' EXIT
openssl genpkey -algorithm ed25519 -out "$WORKDIR/key.pem" 2>/dev/null
cp ../app/{index.js,package.json,package-lock.json} "$WORKDIR/"
(cd "$WORKDIR" && npm ci --omit=dev --silent)
APP_PUBLIC_KEY=$(openssl pkey -in "$WORKDIR/key.pem" -pubout -outform DER | base64 | tr -d '\n') PORT=${PORT:-8923} node "$WORKDIR/index.js" >/dev/null &
pid=$!
for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:${PORT:-8923}/" && break; sleep 0.2; done
for path in /me/leaky /me/fixed /file/leaky /file/fixed; do
  node load.mjs "http://127.0.0.1:${PORT:-8923}" "$path?ms=200" 40 |
    node -e 'const r=require("fs").readFileSync(0,"utf8").trim().split("\n").map(JSON.parse); console.log(process.argv[1].padEnd(12), "섞인 답", r.filter(x=>x.asked!==x.answered).length, "/", r.length)' "$path"
done
