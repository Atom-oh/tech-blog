#!/bin/bash
# Compile the COBOL original once and run it on every case under CASES.
# usage: run-original.sh ORIGINAL_DIR CASES_DIR   (writes ACCTOUT, REJOUT, RPTOUT, RC into each case)
set -euo pipefail
src=$(realpath "$1"); cases=$(realpath "$2"); here=$(cd "$(dirname "$0")" && pwd)
docker build -q -t cobol-golden -f "$here/Dockerfile.cobol" "$here" >/dev/null
docker run --rm --network none -u "$(id -u):$(id -g)" -v "$src:/src:ro" -v "$cases:/cases" cobol-golden sh -c '
  cobc -x -std=ibm -fno-arithmetic-osvs -fbinary-truncate -fsign=ebcdic -o /tmp/intpost /src/INTPOST.cbl
  find /cases -name PARMIN | sort | while read -r f; do
    cd "$(dirname "$f")"; rm -f ACCTOUT REJOUT RPTOUT; rc=0
    /tmp/intpost >/dev/null 2>&1 || rc=$?; echo $rc >RC
  done'
