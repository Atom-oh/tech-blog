#!/usr/bin/env bash
# Is it the length or the type? Pads an ED25519 key with a long comment and tries an ECDSA key, against both APIs.
# Needs $WORKDIR/pub/ed_dir.pub, pq_dir.pub and $1 = any ECDSA public key file.
. "$(dirname "$0")/env.sh"; ec=$1; T=$WORKDIR/probe; mkdir -p "$T"
base="$(cut -d' ' -f1,2 "$WORKDIR/pub/ed_dir.pub") "
pad(){ python3 -c 'import sys;b,n=sys.argv[1],int(sys.argv[2]);sys.stdout.write(b+"c"*(n-len(b)))' "$base" "$1" > "$T/ed-$1.pub"; }
pad 1536; pad 1537; pad 1859; cut -d' ' -f1,2 "$WORKDIR/pub/pq_dir.pub" | tr -d '\n' > "$T/pq-nocomment.pub"; cp "$ec" "$T/ecdsa.pub"
for f in ed-1536 ed-1537 pq-nocomment ecdsa; do s=$(stat -c %s "$T/$f.pub"); r=$(aws ec2 import-key-pair --key-name $P-probe --public-key-material "fileb://$T/$f.pub" --tag-specifications $(NAME=$P-probe; tags key-pair) --query KeyName --output text 2>&1 | sed '/^$/d' || true)
  [ "$r" != $P-probe ] || { aws ec2 delete-key-pair --key-name $P-probe >/dev/null; r=accepted; }; echo "ImportKeyPair $f raw=$s base64=$(( (s+2)/3*4 )): $r"; done
for f in ed-1859 ecdsa pq-nocomment; do echo "SendSSHPublicKey $f raw=$(stat -c %s "$T/$f.pub"): $(aws ec2-instance-connect send-ssh-public-key --instance-id "$I_ub" --instance-os-user ubuntu --ssh-public-key "file://$T/$f.pub" --query Success --output text 2>&1 | sed '/^$/d')"; done
