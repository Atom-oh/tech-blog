# The article's first scene, run on the CLOSED server. $1 = PUBLIC_ZONE. The made-up name carries nothing; only the domain owner can say it does not exist.
z=$1
echo '$ curl -sS -m 5 https://example.com'; curl -sS -m 5 https://example.com 2>&1 | head -2
echo '$ dig +short example.com'; dig +short example.com
echo '$ dig @1.1.1.1 example.com +time=3 +tries=1'; dig @1.1.1.1 example.com +time=3 +tries=1 | grep ';;' | head -2
echo "\$ dig made-up-just-now-$RANDOM.$z"; dig "made-up-just-now-$RANDOM.$z" | grep -E 'status:|SOA'
