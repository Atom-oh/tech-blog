# run inside the Pod. /tmp/csr.pem must exist (public CSR only). Prints JSON lines; certificates are public data.
now(){ date +%s.%N; }
for mode in max3600 default; do
  t0=$(now)
  if [ $mode = max3600 ]; then extra="--max-duration-seconds 3600"; else extra=""; fi
  out=$(aws sts get-certificate --certificate-signing-request file:///tmp/csr.pem $extra --output json 2>&1); rc=$?
  t1=$(now)
  printf '{"path":"sts","mode":"%s","rc":%s,"t0":%s,"t1":%s}\n' $mode $rc $t0 $t1
  echo "$out" > /tmp/gc-$mode.json
done
rm -rf /tmp/x509; mkdir -p /tmp/x509
for i in 1 2; do
  t0=$(now)
  /tmp/spire-agent api fetch x509 -socketPath /var/run/secrets/pods.eks.amazonaws.com/workloadidentity/agent.sock -write /tmp/x509 > /tmp/x509/fetch-$i.txt 2>&1; rc=$?
  t1=$(now)
  printf '{"path":"socket","fetch":%s,"rc":%s,"t0":%s,"t1":%s}\n' $i $rc $t0 $t1
  cp /tmp/x509/svid.0.pem /tmp/x509/svid-$i.pem 2>/dev/null
  sleep 3
done
rm -f /tmp/x509/svid.0.key
