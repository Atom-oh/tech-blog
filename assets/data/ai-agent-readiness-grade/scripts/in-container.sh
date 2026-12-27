#!/usr/bin/env bash
# Runs inside the container as an ordinary user. Same names in every run, so nothing tells the checker which variant it reads.
# Usage: in-container.sh check <repo> <minutes> | clean
set -uo pipefail
S=shop O=/out
git config --global --add safe.directory '*'
clean(){  # delete the records this source made, in the order the service needs, then list what is left
  local id r
  for id in $(atx ct analysis list --json < /dev/null | jq -r --arg s "$S::" '(.items? // .)[] | select(tostring | contains($s)) | .id // .analysis_id'); do atx ct analysis delete --id "$id" --cascade-findings < /dev/null; done
  for id in $(atx ct findings list --source $S --json < /dev/null | jq -r '(.items? // .)[].id'); do atx ct findings update --id "$id" --status dismissed --reason "test finished" < /dev/null >/dev/null; atx ct findings delete --id "$id" < /dev/null; done
  for r in $(atx ct repository list --source $S --json < /dev/null | jq -r '(.items? // .)[].slug'); do atx ct repository delete --repo "$r" --source $S < /dev/null; done
  atx ct source remove --name $S < /dev/null
  for k in source repository analysis findings; do echo "left $k: $(atx ct $k list --json < /dev/null | jq -c '(.items? // .) | length')"; done
}
if [ "$1" = clean ]; then clean; exit; fi
repo=$2 minutes=$3
readlink -f "$(command -v atx)"
atx ct source add --name $S --provider local --path /work || exit 10
atx ct discovery scan --source $S || exit 11
timeout "${minutes}m" atx ct analysis run --type agentic-readiness --source $S --repo "$S::$repo" --wait --json < /dev/null > $O/run.json; code=$?
id=$(atx ct analysis list --json < /dev/null | jq -r --arg r "$S::$repo" '[(.items? // .)[] | select(tostring | contains($r))][0] | .id // .analysis_id // empty')
if [ -n "$id" ]; then
  if [ $code = 124 ]; then atx ct analysis cancel --id "$id"; fi
  atx ct analysis get --id "$id" --json < /dev/null > $O/analysis.json; atx ct findings list --source $S --json < /dev/null > $O/findings.json
fi
exit $code
