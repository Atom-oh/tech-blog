# Runs ON an EKS node before the replacement. --assumeno: shows what dnf WOULD do and installs nothing.
export LC_ALL=C; r(){ echo "\$ $*"; "$@" 2>&1 | grep -vE 'metadata' | tail -${N:-12}; }
r uname -r; r rpm -q kernel; r dnf versionlock list
echo '$ dnf upgrade --releasever=2023.12.20261219 --assumeno   (kernel lines)'; dnf upgrade --releasever=2023.12.20261219 --assumeno > /tmp/dry.txt 2>&1; grep -ci '^ *kernel' /tmp/dry.txt; grep -iE '^ *kernel|^(Install|Upgrade) ' /tmp/dry.txt
echo '$ the same with the version lock ignored'; dnf upgrade --releasever=2023.12.20261219 --assumeno --disableplugin=versionlock > /tmp/dry2.txt 2>&1; grep -iE '^ *kernel|^(Install|Upgrade) ' /tmp/dry2.txt
