A=<ALB_DNS>
Aip=$(getent ahostsv4 $A | awk 'NR==1{print $1}')
cat > /opt/lab/lat.sh <<S
for i in \$(seq 200); do for g in X25519 X25519MLKEM768; do h=lat-\$(echo \$g|tr A-Z a-z).pq.pqc-lab.internal
curl -sk -o /dev/null --curves \$g --resolve \$h:443:$Aip -w "\$g %{time_connect} %{time_appconnect}\n" https://\$h/new/lat; done; done
S
docker run --rm -v /opt/lab:/w deb13 bash /w/lat.sh > /opt/lab/out/lat.txt
python3 - <<'P'
import statistics as s,collections
d=collections.defaultdict(list)
for l in open('/opt/lab/out/lat.txt'):
    g,a,b=l.split(); d[g].append((float(b)-float(a))*1000)
for g,v in d.items():
    v.sort(); print(g,len(v),'median ms %.3f p10 %.3f p90 %.3f'%(s.median(v),v[len(v)//10],v[len(v)*9//10]))
P
echo "--ssh al2023"; ssh -V 2>&1; ssh -G h 2>/dev/null | grep -i ^kexalg; rpm -q openssh openssl-libs crypto-policies
echo "--segments: ClientHello bytes on 1500-MTU docker bridge"; docker run --rm -v /opt/lab/out:/o shark tshark -r /o/aws.pcap -o tcp.desegment_tcp_streams:TRUE -Y 'tls.handshake.type==1 && ip.src==<DOCKER_NET>.0/24 && tls.handshake.extensions_server_name contains "s3"' -T fields -e ip.src -e tls.handshake.length -e tcp.segment.count -e tcp.len 2>/dev/null
echo "--HRR"; docker run --rm -v /opt/lab/out:/o shark tshark -r /o/alb.pcap -d tcp.port==443,tls -Y 'tls.handshake.type==2 && tcp.port==52018' -T fields -e tls.handshake.random -e tls.handshake.extensions_key_share_selected_group -e tls.handshake.extensions_key_share_group 2>/dev/null
