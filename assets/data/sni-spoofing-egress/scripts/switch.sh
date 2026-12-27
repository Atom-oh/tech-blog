#!/usr/bin/env bash
# switch.sh <회차>: ALERT에서 REJECT로 바꾸고, 조회된 적 없는 IP에 0.5초마다 TCP 연결을 걸어 실제로 막히기 시작한 때를 본다
set -euo pipefail; . "$WORKDIR/lab.env"; AWS=${AWS:-aws}; HERE=$(cd "$(dirname "$0")" && pwd); IP=3.5.254.214; n=$1
upd() { "$AWS" network-firewall describe-firewall-policy --firewall-policy-arn "$POLICY" > "$WORKDIR/sw.json"; jq --arg a "$1" '.FirewallPolicy | .Route53ResolvedIPValidation.Action=$a' "$WORKDIR/sw.json" > "$WORKDIR/sw2.json"
  echo "$(date -u +%FT%TZ) $1 요청"; "$AWS" network-firewall update-firewall-policy --firewall-policy-arn "$POLICY" --update-token "$(jq -r .UpdateToken "$WORKDIR/sw.json")" --firewall-policy "file://$WORKDIR/sw2.json" --query FirewallPolicyResponse.FirewallPolicyStatus --output text; "$HERE/lab.sh" synced; }
upd ALERT; sleep 20
"$HERE/lab.sh" on a "cd /opt/re-14; (nohup python3 -c '
import socket,time,json
t0=time.time()
while time.time()-t0<130:
    s=socket.socket(); s.settimeout(2); t=time.time()
    try: s.connect((\"$IP\",443)); o=\"reached\"
    except ConnectionRefusedError: o=\"blocked-syn\"
    except OSError: o=\"timeout\"
    s.close(); print(json.dumps({\"exp\":\"switch\",\"t\":time.strftime(\"%FT%TZ\",time.gmtime(t)),\"ip\":\"$IP\",\"out\":o}),flush=True); time.sleep(.5)
' > switch-$n.jsonl 2>&1; touch switch-$n.done) > /dev/null 2>&1 &"
upd REJECT; "$HERE/lab.sh" on a "while [ ! -e /opt/re-14/switch-$n.done ]; do sleep 1; done"; "$HERE/run.sh" get a switch-$n
