#!/usr/bin/env bash
# Why logins failed (server logs), then the one-line change that makes Fedora 45 accept and offer the new type.
. "$(dirname "$0")/env.sh"
J=$WORKDIR/logs.sh; cat > "$J" <<'R'
journalctl --no-pager -o cat | grep -hE 'unsupported public key|not in PubkeyAccepted|instance.connect|AuthorizedKeysCommand .*failed|denied .*ssh-keygen' | cut -c1-230 | sort | uniq -c | sort -rn | head -14
R
"$HERE/on.sh" "$J" server-log al fc ub
F=$WORKDIR/fedora.sh; cat > "$F" <<'R'
a(){ sshd -T 2>/dev/null | grep -i "^$1 " | cut -d' ' -f2 | tr , '\n' | sort; }
a PubkeyAcceptedAlgorithms > /tmp/p0; a HostKeyAlgorithms > /tmp/h0; rpm -q openssh-server crypto-policies; update-crypto-policies --show
printf 'PubkeyAcceptedAlgorithms +ssh-mldsa44-ed25519\nHostKeyAlgorithms +ssh-mldsa44-ed25519\n' > /etc/ssh/sshd_config.d/10-pqssh.conf
sshd -t && systemctl reload sshd
echo "PubkeyAcceptedAlgorithms, added or removed by the drop-in:"; a PubkeyAcceptedAlgorithms | diff /tmp/p0 - | grep '^[<>]'
echo "HostKeyAlgorithms, added or removed by the drop-in:"; a HostKeyAlgorithms | diff /tmp/h0 - | grep '^[<>]'
R
"$HERE/on.sh" "$F" fedora-allow fc; matrix fedora-allow-login.jsonl '["ed_dir","pq_ud","pq_rc","pq_dir"]' 'fedora*'
