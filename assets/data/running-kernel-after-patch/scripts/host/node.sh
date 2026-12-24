# Runs ON an EKS node: record state without changing it. $1 = CVE
export LC_ALL=C; r(){ echo "### $*"; bash -c "$*" 2>&1 | tail -20; return ${PIPESTATUS[0]}; }
r uname -r; r cat /proc/sys/kernel/random/boot_id; r rpm -q kernel; r "rpm -qa 'kernel*' | grep -E '^kernel[0-9.]*-[0-9]' | sort -V"
r rpm -q system-release; r "for k in \$(rpm -qa 'kernel*' | grep -E '^kernel(6\.1[28])?-6'); do echo \$k \$(rpm -q --changelog \$k | grep -c 'set the copy cursor before cloning plaintext'); done"
r dnf versionlock list; r "dnf -q updateinfo list --security"; r "dnf -q --releasever=latest updateinfo list all --cve $1"; r needs-restarting -r; r "lsmod | grep -w ^tls"
r python3 /opt/kernel-check.py "$1"; echo "exit=$?"; r python3 /opt/kernel-check.py "$1" --json
