#!/usr/bin/env bash
# Run one readiness check. Usage: 2-check.sh <run name> <limit in agent minutes>   (needs $WORKDIR/targets/<run name>/<repo>/.git)
. "$(dirname "$0")/env.sh"
run=$1 limit=$2; src=$(dirname "$(ls -d "$WORKDIR/targets/$run"/*/.git)"); repo=$(basename "$src"); out=$WORKDIR/out/$run
[ -e "$out" ] && { echo "$run was already run" >&2; exit 1; }
"$HERE/budget.py" reserve "$run" "$limit"                 # stops here when the money could run out
mkdir -p "$out"; cp -a "$src" "$out/$repo"; chmod -R a+rwX "$out"
creds=$(mktemp -p "$WORKDIR"); trap 'rm -f "$creds"' EXIT
aws sts assume-role --role-arn "arn:aws:iam::$EXPECTED_ACCOUNT:role/$ROLE" --role-session-name "$run" --duration-seconds 7200 --query Credentials --output json |
  jq -r '"AWS_ACCESS_KEY_ID=\(.AccessKeyId)\nAWS_SECRET_ACCESS_KEY=\(.SecretAccessKey)\nAWS_SESSION_TOKEN=\(.SessionToken)"' > "$creds"
date -u +%FT%TZ > "$out/started"; code=0
# Root only blocks the instance metadata address, then drops every capability before the CLI starts.
docker run --rm --name "re-31-$run" --user root --cap-add NET_ADMIN --env-file "$creds" -e AWS_REGION -e HOME=/home/runner -e REPO="$repo" -e LIMIT="$limit" \
  -v "$out/$repo:/work/$repo" $IMAGE bash -c 'ip route add blackhole 169.254.169.254 && exec setpriv --reuid runner --regid runner --init-groups --bounding-set=-all --inh-caps=-all --no-new-privs \
  bash -c "git config --global --add safe.directory \"*\"; readlink -f \$(which atx); atx custom def exec -n AWS/agentic-readiness-analysis -p /work/$REPO -x -t -d --classic --limit $LIMIT"' \
  > "$out/log.txt" 2>&1 < /dev/null || code=$?
date -u +%FT%TZ > "$out/ended"; echo $code > "$out/exit"
"$HERE/budget.py" settle "$run" "$out/log.txt"
find "$out/$repo" -name '*ara-report*' -not -path '*/.git/*' | sed "s|$out/||"; echo "exit $code"
