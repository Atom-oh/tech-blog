#!/usr/bin/env bash
# Build OpenSSH 10.6p2 next to the distro sshd on Amazon Linux 2023. The packaged sshd on port 22 is never touched.
# Verifies the release SHA256 (from the release notes) and the PGP signature before compiling.
set -euo pipefail
V=10.6p2 P=/opt/openssh-10.6 PORT=2222
SHA256_B64='muRIcgkM8vBrPPn/FH5/FvMJZxNAdj7S+ZJIOYrinVs='
FPR=7168B983815A5EEF59A4ADFD2A3F414E736060BA      # Damien Miller, RELEASE_KEY.asc
M=https://cdn.openbsd.org/pub/OpenBSD/OpenSSH
dnf -qy install gcc make tar gzip zlib-devel openssl-devel pam-devel gnupg2-minimal shadow-utils >/dev/null
W=$(mktemp -d /var/tmp/openssh-build.XXXX); trap 'rm -rf "$W"' EXIT; cd "$W"
curl -fsSLO $M/portable/openssh-$V.tar.gz; curl -fsSLO $M/portable/openssh-$V.tar.gz.asc; curl -fsSLO $M/RELEASE_KEY.asc
[ "$(openssl dgst -sha256 -binary openssh-$V.tar.gz | base64)" = "$SHA256_B64" ] || { echo "sha256 mismatch" >&2; exit 1; }; echo "sha256 ok"
export GNUPGHOME=$W/gpg; mkdir -m 700 "$GNUPGHOME"; gpg -q --batch --import RELEASE_KEY.asc 2>/dev/null || true   # old revoked keys make gpg return non-zero; VALIDSIG below decides
gpg --batch --status-fd 1 --verify openssh-$V.tar.gz.asc openssh-$V.tar.gz 2>/dev/null > status || true
grep -q "^\[GNUPG:\] VALIDSIG .*$FPR" status || { echo "bad signature" >&2; exit 1; }; echo "pgp signature ok ($FPR)"
tar xzf openssh-$V.tar.gz; cd openssh-$V
{ ./configure --prefix=$P --sysconfdir=$P/etc --with-pam --with-privsep-path=/var/empty/sshd --with-pid-dir=/run && make -j"$(nproc)" && make install-nokeys; } > "$W/build.log" 2>&1 || { tail -20 "$W/build.log"; exit 1; }
# Host keys live under the standard names so that cloud-init's handling of them can be observed.
# The distro's ed25519 host key is group-readable (0640, ssh_keys), which upstream sshd refuses to load, so this sshd gets its own.
# That key sits outside /etc/ssh, so cloud-init does not delete it: delete it before imaging this server, or every copy shares it.
[ -f $P/etc/ssh_host_ed25519_key ] || $P/bin/ssh-keygen -q -t ed25519 -N '' -C '' -f $P/etc/ssh_host_ed25519_key
[ -f /etc/ssh/ssh_host_mldsa44_ed25519_key ] || $P/bin/ssh-keygen -q -t mldsa44-ed25519 -N '' -C '' -f /etc/ssh/ssh_host_mldsa44_ed25519_key
cat > $P/etc/sshd_config <<C
Port $PORT
HostKey $P/etc/ssh_host_ed25519_key
HostKey /etc/ssh/ssh_host_mldsa44_ed25519_key
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM yes
LogLevel VERBOSE
PidFile /run/sshd-10.6.pid
C
# Same EC2 Instance Connect hook as the packaged sshd, when the helper is installed.
if [ -x /opt/aws/bin/eic_run_authorized_keys ]; then cat >> $P/etc/sshd_config <<'C'
AuthorizedKeysCommand /opt/aws/bin/eic_run_authorized_keys %u %f
AuthorizedKeysCommandUser ec2-instance-connect
C
fi
cat > /etc/systemd/system/sshd-10.6.service <<U
[Unit]
Description=OpenSSH $V on port $PORT (lab)
After=network.target sshd-keygen.target cloud-init.service
[Service]
ExecStart=$P/sbin/sshd -D -e -f $P/etc/sshd_config
Restart=on-failure
[Install]
WantedBy=multi-user.target
U
mkdir -p /var/empty/sshd
$P/sbin/sshd -t -f $P/etc/sshd_config; $P/bin/ssh -V; $P/bin/ssh -Q key | grep mldsa
if [ -d /run/systemd/system ]; then systemctl daemon-reload; systemctl enable sshd-10.6 2>/dev/null; systemctl restart sshd-10.6; systemctl is-active sshd-10.6 sshd; fi
