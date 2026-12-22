A=<ALB_DNS>; B=<ALB_DNS>; BUCKET=<LOG_BUCKET>
cd /opt/lab; mkdir -p out; Aip=$(getent ahostsv4 $A | awk 'NR==1{print $1}'); Bip=$(getent ahostsv4 $B | awk 'NR==1{print $1}')
IF=$(ip route show default | awk '{print $5}' | head -1)
tcpdump -i $IF -s0 -U -w out/alb.pcap "tcp and (port 443 or port 8443 or port 9443 or port 10443 or port 11443)" 2>out/tcpdump.log & TD=$!; sleep 2
D="docker run --rm -i -v /opt/lab:/w"
sc(){ # label image port-target ip port extra...
 l=$1; img=$2; tn=$3; ip=$4; port=$5; shift 5; h=$l.$tn.pqc-lab.internal
 cmd="printf 'GET /new/$tn/$l HTTP/1.1\r\nHost: $h\r\nUser-Agent: $l\r\nConnection: close\r\n\r\n' | openssl s_client -connect $ip:$port -servername $h -ign_eof $* 2>/dev/null | grep -E '^New,|Negotiated TLS1.3 group|Server Temp Key|Peer Temp Key|backend=' | tr '\n' '|'"
 if [ "$img" = host ]; then r=$(bash -c "$cmd"); else r=$($D $img bash -c "$cmd"); fi; echo "$tn $l :: $r"; }
cu(){ l=$1; img=$2; tn=$3; ip=$4; port=$5; shift 5; h=$l.$tn.pqc-lab.internal
 cmd="curl -sk $* -A $l --resolve $h:$port:$ip https://$h:$port/new/$tn/$l"
 if [ "$img" = host ]; then r=$(bash -c "$cmd"); else r=$($D $img bash -c "$cmd"); fi; echo "$tn $l :: $r"; }
all(){ tn=$1; ip=$2; port=$3
 sc openssl30-deb12 deb12 $tn $ip $port; sc openssl30-ub24 ub24 $tn $ip $port; sc openssl35-deb13 deb13 $tn $ip $port; sc openssl35-al2023 host $tn $ip $port
 sc openssl35-hrr deb13 $tn $ip $port -groups "'*X25519:X25519MLKEM768'"
 cu curl-deb12 deb12 $tn $ip $port; cu curl-deb13 deb13 $tn $ip $port; cu curl-al2023 host $tn $ip $port; cu curl-deb13-tls12 deb13 $tn $ip $port --tls-max 1.2
 for v in 22.10-slim 24-slim; do l=node$(echo $v|tr -d .-); h=$l.$tn.pqc-lab.internal; echo "$tn $l :: $(docker run --rm --add-host $h:$ip -e NODE_TLS_REJECT_UNAUTHORIZED=0 public.ecr.aws/docker/library/node:$v node -e "console.log(process.version,process.versions.openssl);require('https').get('https://$h:$port/new/$tn/$l',r=>r.on('data',d=>process.stdout.write(d)))" 2>/dev/null | tr '\n' ' ')"; done
 for v in 1.23 1.25; do l=go$(echo $v|tr -d .); h=$l.$tn.pqc-lab.internal; echo "$tn $l :: $(docker run --rm --add-host $h:$ip -v /opt/lab/b/goc:/g public.ecr.aws/docker/library/alpine:3.22 /g/go$v https://$h:$port/new/$tn/$l)"; done
}
all pq $Aip 443 & all mixed $Aip 8443 & all classic $Bip 443 & wait $(jobs -p | grep -v "^$TD$")
# old backend (OpenSSL 3.0) behind the PQ ALB
curl -sk --resolve oldbackend.pq.pqc-lab.internal:443:$Aip https://oldbackend.pq.pqc-lab.internal/old/x -A oldbackend
curl -sk --resolve cdk.classic.pqc-lab.internal:9443:$Bip https://cdk.classic.pqc-lab.internal:9443/ -A cdk
sleep 1; kill $TD; wait $TD 2>/dev/null
for i in deb12 deb13 ub24; do docker run --rm $i bash -c "echo $i; openssl version; curl -V | head -1; ssh -V 2>&1; ssh -G h | grep -i ^kexalgorithms" ; done
echo ----nginx; docker logs new 2>&1 | grep -v health | grep uri=/new | sed 's/.*uri=//' | sort | head -60; docker logs old 2>&1 | grep uri=/old | sed 's/.*uri=//'; docker logs new 2>&1 | grep health | sed 's/.*ua=/ua=/' | sort | uniq -c; ls -la out
