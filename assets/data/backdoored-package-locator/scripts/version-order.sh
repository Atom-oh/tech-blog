#!/usr/bin/env bash
# Ask the real dpkg and rpm which of two versions is newer, for find-package.py's test. Usage: version-order.sh <versions.txt> > ../measured/version-order.tsv     Needs Docker.
set -euo pipefail; L=public.ecr.aws; echo "# kind	a	b	-1 a is older, 1 a is newer, 0 same   (dpkg --compare-versions, rpm.labelCompare)"
docker run --rm -i --network none $L/docker/library/debian:trixie-slim bash -c 'mapfile -t v; v+=("1.0" "1.0~rc1" "1:0.9" "1.0-1" "1.0+b1" "1.0a" "1.0-1~bpo12+1" "1.10" "1.9" "1.0-0" "0:1.0" "2.3" "1.0.0" "01.0")
for x in 2.3-46 2.3-53.1 2.3-50ubuntu1.1 2.3-50ubuntu1; do for y in "${v[@]}"; do echo "$x $y"; done; done > /tmp/p; for x in "${v[@]: -14}"; do for y in "${v[@]: -14}"; do echo "$x $y"; done; done >> /tmp/p
while read a b; do dpkg --compare-versions "$a" lt "$b" && r=-1 || { dpkg --compare-versions "$a" gt "$b" && r=1 || r=0; }; printf "deb\t%s\t%s\t%s\n" "$a" "$b" $r; done < /tmp/p' < "$1"
docker run --rm -i --network none $L/amazonlinux/amazonlinux:2023 python3 -c '
import rpm
v=["1.5.7-1.amzn2023.0.2","1.5.7-1.amzn2023.0.10","1.5.7-2.amzn2023","1.5.10-1","1.5.7~rc1-1","1.5.7^git1-1","1.5.7a-1","1:1.0-1","1.05-1","1.5-1","1.5.7-1"]
def s(x):
    e,x=x.split(":") if ":" in x else ("0",x); a,b=x.split("-"); return e,a,b
for a in v:
    for b in v: print("rpm",a,b,rpm.labelCompare(s(a),s(b)),sep="\t")'
