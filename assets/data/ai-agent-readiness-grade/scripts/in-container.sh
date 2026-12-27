#!/usr/bin/env bash
# Runs inside the container as an ordinary user. Same names in every run, so nothing tells the checker which variant it reads.
# Usage: in-container.sh check <repo> <minutes on the clock> | record <repo> | clean <repo>
set -uo pipefail
S=shop repo=$2 slug=shop::$2
ct(){ atx ct "$@" < /dev/null; }
ids(){ ct analysis list --json | jq -r --arg r "$slug" '(.items? // .)[] | select(.repos == [$r]) | .id'; }   # exactly this repository, nothing else
case $1 in
check)
  git config --global --add safe.directory '*'; readlink -f "$(command -v atx)"
  ct source add --name $S --provider local --path /work || exit 10
  ct discovery scan --source $S || exit 11
  timeout "$3m" atx ct analysis run --type agentic-readiness --source $S --repo "$slug" --wait --json < /dev/null > /out/run.json; code=$?
  [ $code = 124 ] && for id in $(ids); do ct analysis cancel --id "$id"; done
  exit $code;;
record) id=$(ids); [ "$(wc -w <<< "$id")" = 1 ] || { echo "expected one analysis, found: $id" >&2; exit 1; }; ct analysis get --id "$id" --json;;
clean)  # the order the service needs
  for id in $(ids); do ct analysis delete --id "$id" --cascade-findings; done
  ct repository delete --repo "$slug" --source $S; ct source remove --name $S
  for k in source repository analysis findings; do echo "left $k: $(ct $k list --json | jq -c '(.items? // .) | length')"; done;;
esac
