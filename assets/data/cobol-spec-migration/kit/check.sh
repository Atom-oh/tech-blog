#!/bin/bash
# Compile src/ and compare the output for sample/ with the original's output.
cd "$(dirname "$0")" && rm -rf out && mkdir out && javac -encoding UTF-8 -d out $(find src -name '*.java') || exit 2
t=$(mktemp -d); cp sample/PARMIN sample/RATEIN sample/ACCTIN sample/TXNIN "$t"; bad=0
java -cp out Intpost "$t"; rc=$?
[ $rc = "$(cat sample/expected/RC)" ] || { echo "exit code $rc"; bad=1; }
for f in ACCTOUT REJOUT RPTOUT; do cmp "$t/$f" "sample/expected/$f" && echo "$f same" || bad=1; done
exit $bad
