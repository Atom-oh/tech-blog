#!/usr/bin/env bash
# Fetch the two public targets at fixed commits. Usage: get-public.sh <targets folder>
set -euo pipefail
out=$(realpath -m "$1"); tmp=$(mktemp -d -p "$(dirname "$out")"); trap 'rm -rf "$tmp"' EXIT
fetch(){ git init -q "$tmp/$1"; git -C "$tmp/$1" fetch -q --depth 1 "https://github.com/$2.git" "$3"; git -C "$tmp/$1" checkout -q FETCH_HEAD; }
fetch ship aws-samples/sample-agentic-readiness-analysis-orchestrator b48fd5ee1c94e56a7da76513ec388b6e00e886e5
fetch spot Atom-oh/eks-all-spot-demo 544d10307166f380f88df8a08ba04bbcd3272b4b
put(){ # put <run> <folder> <name>
  mkdir -p "$out/$1"; cp -a "$2" "$out/$1/$3"; cd "$out/$1/$3"; git init -q -b main; git add -A
  GIT_AUTHOR_DATE=2026-12-26T00:00:00Z GIT_COMMITTER_DATE=2026-12-26T00:00:00Z git -c user.name=dev -c user.email=dev@example.com commit -q -m "Initial commit"; echo "$PWD"; }
for n in 1 2; do (put ship-$n "$tmp/ship/harness/fixtures/portfolio/legacy-shipping-api" legacy-shipping-api); (put spot-$n "$tmp/spot/app" app); done
