# Which ways out are open? Ordinary name only (example.com). Prints ok / blocked for each path.
t(){ local n=$1; shift; if "$@" >/dev/null 2>&1; then echo "$n ok"; else echo "$n blocked"; fi; }
d(){ [ -n "$(dig +short +tries=1 +time=4 "$@" | grep -v '^;')" ]; }
t "web https://example.com" curl -sS -m 6 -o /dev/null https://example.com
t "vpc-dns example.com" d example.com A
t "other-dns-udp 1.1.1.1:53" d @1.1.1.1 example.com A
t "other-dns-tcp 1.1.1.1:53" d +tcp @1.1.1.1 example.com A
t "doh dns.google:443" curl -sS -m 6 -f -o /dev/null 'https://dns.google/resolve?name=example.com&type=A'
