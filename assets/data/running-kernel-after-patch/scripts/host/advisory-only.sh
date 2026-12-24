# Runs ON a test server: install only the advisory's packages, as the advisory page says, and show what each tool answers before the reboot.
export LC_ALL=C; r(){ echo "\$ $*"; "$@" 2>&1 | tail -${N:-8}; }
r uname -r; N=3 r dnf -y update --advisory ALAS2023-2026-3658 --releasever=2023.12.20261219
r rpm -q kernel system-release; r uname -r; N=3 r dnf -y update; r dnf -q updateinfo list --security; echo "(end of list)"; r needs-restarting -r; r grubby --default-kernel
r dnf -q --releasever=latest updateinfo list all --cve CVE-2026-145930
