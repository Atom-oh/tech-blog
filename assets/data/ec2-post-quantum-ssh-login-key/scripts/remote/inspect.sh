#!/usr/bin/env bash
# Runs on a server: versions, host keys on disk vs. in sshd's config, key lines that reached authorized_keys, cloud-init's own log.
. /etc/os-release; h=$(getent passwd 1000 | cut -d: -f6)
echo "os: $PRETTY_NAME"; echo "sshd: $(ssh -V 2>&1)"; echo "cloud-init: $(cloud-init --version 2>&1)"
echo "host keys on disk:"; ls -1 --time-style=+%H:%M:%S -l /etc/ssh/ssh_host_*_key | awk '{print "  "$6" "$7}'
echo "HostKey in sshd -T:"; sudo sshd -T 2>/dev/null | grep -i '^hostkey ' | sed 's/^/  /'
echo "mldsa entries in PubkeyAcceptedAlgorithms: $(sudo sshd -T 2>/dev/null | grep -i ^pubkeyaccepted | tr , '\n' | grep -c mldsa)"
echo "authorized_keys:"; awk 'NF{print "  "$1" "$NF}' "$h/.ssh/authorized_keys"
echo "metadata key: $(T=$(curl -sX PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60'); curl -s -H "X-aws-ec2-metadata-token: $T" http://169.254.169.254/latest/meta-data/public-keys/0/openssh-key | awk '{print $1}')"
echo "cloud-init.log lines naming a key type (ssh-keygen runs and any warning):"
sudo grep -hE 'ssh-keygen|mldsa|[Ii]nvalid key|WARNING.*ssh' /var/log/cloud-init.log | grep -v user-data | cut -c1-220 | sed 's/^/  /'
echo "authorized_keys module lines mentioning mldsa: $(sudo grep -c mldsa /var/log/cloud-init.log)"
