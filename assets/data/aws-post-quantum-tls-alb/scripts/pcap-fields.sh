cd /opt/lab/out; f=${1:-alb.pcap}
S="docker run --rm -v /opt/lab/out:/o shark tshark -r /o/$f -d tcp.port==443,tls -d tcp.port==8443,tls -d tcp.port==9443,tls -d tcp.port==10443,tls -d tcp.port==11443,tls -o tcp.desegment_tcp_streams:TRUE"
docker run --rm shark tshark --version | head -1
echo '#CH srcport dstport sni sup_groups keyshare_groups ks_lens ch_len vers'
$S -Y 'tls.handshake.type==1' -T fields -e tcp.stream -e ip.src -e tcp.srcport -e tcp.dstport -e tls.handshake.extensions_server_name -e tls.handshake.extensions_supported_group -e tls.handshake.extensions_key_share_group -e tls.handshake.extensions_key_share_key_exchange_length -e tls.handshake.length 2>/dev/null | grep -v health
echo '#SH'
$S -Y 'tls.handshake.type==2' -T fields -e tcp.stream -e tcp.srcport -e tls.handshake.extensions_key_share_selected_group -e tls.handshake.extensions_key_share_group -e tls.handshake.extensions_key_share_key_exchange_length -e tls.handshake.length -e tls.handshake.random 2>/dev/null | cut -c1-200
