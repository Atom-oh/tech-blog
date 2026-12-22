A=<ALB_DNS>; B=<ALB_DNS>
cd /opt/lab/b; Aip=$(getent ahostsv4 $A | awk 'NR==1{print $1}'); Bip=$(getent ahostsv4 $B | awk 'NR==1{print $1}'); IF=$(ip route show default | awk '{print $5}' | head -1)
# Go 1.25 toolchain, go.mod go 1.25
mkdir -p goc125; cp goc/main.go goc125/; printf 'module x\ngo 1.25\n' > goc125/go.mod
docker run --rm -v $PWD/goc125:/s -w /s -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local public.ecr.aws/docker/library/golang:1.25-alpine go build -o go125m .
docker run --rm -v $PWD:/s public.ecr.aws/docker/library/golang:1.25-alpine sh -c 'for f in /s/goc/go1.23 /s/goc/go1.25 /s/goc125/go125m; do echo $f; go version -m $f | grep -E "go1|DefaultGODEBUG" | tr "\t" " " | grep -oE "go1[0-9.]*$|tlsmlkem=.|tlskyber=.|DefaultGODEBUG" | sort -u | tr "\n" " "; echo; done'
tcpdump -i $IF -s0 -U -w /opt/lab/out/p2.pcap "tcp and (port 443 or port 10443) and (host $Aip or host $Bip)" 2>/dev/null & TD=$!; sleep 1
h=go125mod125.pq.pqc-lab.internal; docker run --rm --add-host $h:$Aip -v $PWD/goc125:/g public.ecr.aws/docker/library/alpine:3.22 /g/go125m https://$h/new/pq/go125mod125
h=go125godebug.pq.pqc-lab.internal; docker run --rm --add-host $h:$Aip -e GODEBUG=tlsmlkem=1 -v $PWD/goc:/g public.ecr.aws/docker/library/alpine:3.22 /g/go1.25 https://$h/new/pq/go125godebug
# AL2023: same OpenSSL, crypto policy changed by the documented command
for p in DEFAULT DEFAULT:PQ; do update-crypto-policies --set $p >/dev/null 2>&1; l=al2023-$(echo $p | tr -d : | tr A-Z a-z); echo "policy $(update-crypto-policies --show)"; grep -i ^groups /etc/crypto-policies/back-ends/opensslcnf.config
 h=$l.pq.pqc-lab.internal; curl -sk -A $l --resolve $h:443:$Aip https://$h/new/pq/$l; echo | openssl s_client -connect $Aip:443 -servername s$h 2>/dev/null | grep -E 'Negotiated|Temp Key'; done
update-crypto-policies --set DEFAULT >/dev/null 2>&1
# ALB-B now has a non-PQ TLS 1.3 listener
h=b2021.classic.pqc-lab.internal; curl -sk -A b2021 --resolve $h:443:$Bip https://$h/new/b2021/curl
sleep 1; kill $TD; wait $TD 2>/dev/null; docker logs new 2>&1 | grep uri=/new/b2021 | sed 's/.*uri=//'
