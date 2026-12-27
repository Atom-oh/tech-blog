#!/usr/bin/env bash
# Run one readiness check, save its results, delete its records. Usage: 2-check.sh <run name> <limit in minutes>   (needs $WORKDIR/targets/<run name>/<repo>/.git)
. "$(dirname "$0")/env.sh"
run=$1 limit=$2; src=$(dirname "$(ls -d "$WORKDIR/targets/$run"/*/.git)"); repo=$(basename "$src"); out=$WORKDIR/out/$run
[ -e "$out" ] && { echo "$run was already run" >&2; exit 1; }
exec 9> "$WORKDIR/one-at-a-time"; flock -n 9 || { echo "another check is running" >&2; exit 1; }
"$HERE/budget.py" reserve "$run" "$limit"                 # stops here when the money could run out or an earlier cost is unknown
mkdir -p "$out/home"; cp -a "$src" "$out/$repo"; chmod -R a+rwX "$out"
creds=$(mktemp -p "$WORKDIR"); trap 'rm -f "$creds"' EXIT
aws sts assume-role --role-arn "arn:aws:iam::$EXPECTED_ACCOUNT:role/$ROLE" --role-session-name check --duration-seconds 7200 --query Credentials --output json |
  jq -r '"AWS_ACCESS_KEY_ID=\(.AccessKeyId)\nAWS_SECRET_ACCESS_KEY=\(.SecretAccessKey)\nAWS_SESSION_TOKEN=\(.SessionToken)"' > "$creds"
# Root only blocks the instance metadata address, then drops every capability before the CLI starts.
box(){ docker run --rm --name re-31-check --user root --cap-add NET_ADMIN --env-file "$creds" -e AWS_REGION -e HOME=/home/runner -e ATXCT_DATA_DIR=/out/home -e ATXCT_DO_NOT_LEARN=1 \
  -v "$out/$repo:/work/$repo" -v "$out:/out" -v "$HERE/in-container.sh:/in-container.sh:ro" $IMAGE \
  bash -c 'ip route add blackhole 169.254.169.254 && exec setpriv --reuid runner --regid runner --init-groups --bounding-set=-all --inh-caps=-all --no-new-privs bash /in-container.sh "$@"' _ "$@" < /dev/null; }
date -u +%FT%TZ > "$out/started"; code=0
box check "$repo" "$limit" > "$out/log.txt" 2>&1 || code=$?
date -u +%FT%TZ > "$out/ended"; echo $code > "$out/exit"
box clean > "$out/clean.txt" 2>&1 || true
"$HERE/budget.py" settle "$run" "$out/analysis.json"
grep '^left' "$out/clean.txt" || echo "clean-up did not report, see clean.txt"; echo "exit $code"
