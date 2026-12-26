#!/bin/bash
# After a reboot or on a replacement server: is each planted or normal item still on disk, and did it run in THIS boot?
B=$(cat /proc/sys/kernel/random/boot_id); echo "$1 boot=$B now=$(date -u +%FT%TZ) up=$(cut -d. -f1 /proc/uptime)s sessions=$(loginctl list-sessions --no-legend | wc -l)"
f(){ local id=$1; shift; local e=gone; for x in "$@"; do [ -e "$x" ] && e=present; done; [ -n "$MATCH" ] && { grep -q "$MATCH" "$1" 2>/dev/null && e=present || e=gone; }
  echo -e "$id\tfile=$e\tran=$(cat /var/log/autostart-lab.log /home/*/autostart-lab.log 2>/dev/null | grep -c "$B $id\$")"; }
S=/etc/systemd/system
f P1 $S/system-update.service; f P2 $S/lab-p2.timer; f P3 /home/labon/.config/systemd/user/lab-p3.service; f P4 /home/laboff/.config/systemd/user/lab-p4.service; f P5 /etc/cron.d/lab-p5; f P6 $S/atd.service.d/lab-p6.conf
MATCH=lab-p7 f P7 /usr/lib/systemd/system/acpid.service; f P8 $S/gssproxy.service; f P9 $S/lab-p9.service; MATCH=P10 f P10 /usr/lib64/sa/sa1; f P11 /etc/rc.d/rc.local; f P12 /var/lib/cloud/scripts/per-boot/lab-p12.sh; f N1 $S/backup-agent.service; f N2 $S/team-exporter.service
