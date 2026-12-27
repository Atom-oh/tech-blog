#!/usr/bin/env bash
# run.sh <a|b> <이름> <probe 인자...>   서버에서 탐침을 뒤에서 돌리고(인자에 공백을 넣지 않는다), 끝나면 결과를 $WORKDIR/raw/<이름>.jsonl로 받는다
# run.sh -d ...                        시작만 한다. 나중에 run.sh get <a|b> <이름>으로 받는다(실행 중에도 그때까지의 결과를 받는다)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); D=/opt/re-14; mkdir -p "$WORKDIR/raw"
lab() { "$HERE/lab.sh" on "$@"; }
get() { # 결과를 gzip+base64로 나눠 받는다(Session Manager 출력은 한 번에 24,000자까지)
  local w=$1 n=$2 k i; lab "$w" "gzip -9c $D/$n.jsonl | base64 -w 20000 > $D/$n.b64; wc -l < $D/$n.b64; [ -e $D/$n.done ] && echo done || echo running" > "$WORKDIR/get.$n"
  k=$(head -1 "$WORKDIR/get.$n"); for i in $(seq "$k"); do lab "$w" "sed -n ${i}p $D/$n.b64" > "$WORKDIR/get.$n.$i" & done; wait
  for i in $(seq "$k"); do cat "$WORKDIR/get.$n.$i"; done | base64 -di | gunzip > "$WORKDIR/raw/$n.jsonl"; echo "$n $(tail -1 "$WORKDIR/get.$n") $(wc -l < "$WORKDIR/raw/$n.jsonl")줄"; rm -f "$WORKDIR/get.$n" "$WORKDIR/get.$n".*
}
[ "$1" != get ] || { get "$2" "$3"; exit; }
wait=1; [ "$1" != -d ] || { wait=0; shift; }
w=$1 n=$2; shift 2
lab "$w" "cd $D && rm -f $n.done && (nohup sh -c 'python3 -u probe.py config.json $* > $n.jsonl 2> $n.err; echo \$? > $n.done' > /dev/null 2>&1 &)"
[ $wait = 1 ] || exit 0
lab "$w" "while [ ! -e $D/$n.done ]; do sleep .5; done; cat $D/$n.err; exit \$(cat $D/$n.done)"; get "$w" "$n"
