#!/usr/bin/env bash
# Compare plain string order with dpkg's order for every published version of anacron. Usage: string-vs-dpkg.sh <versions.txt>     Needs Docker.
# versions.txt: one version per line, from https://snapshot.debian.org/mr/package/anacron/ and Launchpad's publishing history.
docker run --rm -i --network none -e LC_ALL=C public.ecr.aws/docker/library/debian:trixie-slim bash -c 'dpkg --version | head -1; n=0; while read -r v; do n=$((n+1))
 yes(){ "$@" && echo yes || echo no; }; s=$([[ ! $v < 2.3-46 ]] && echo yes || echo no); f=$([[ ! $v < 2.3-53.1 ]] && echo yes || echo no); S=$(yes dpkg --compare-versions "$v" ge 2.3-46); F=$(yes dpkg --compare-versions "$v" ge 2.3-53.1)
 [ $s$f = $S$F ] || echo "DIFFERENT $v   string order: 2.3-46 or later=$s, 2.3-53.1 or later=$f   dpkg: $S, $F"
 [ $S$F = yesno ] && echo "IN CVE RANGE $v"; done; echo "$n versions"' < "$1"
