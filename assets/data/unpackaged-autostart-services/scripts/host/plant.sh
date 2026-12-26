#!/bin/bash
# Plant the lab's harmless items on ONE throwaway AL2023 server. Every script only appends a time and the boot ID to a log file.
# No network access, no privilege change, nothing hidden. Do not run this on a server you care about.
set -eu; T=$(hostname); [ -f /opt/team/exporter.sh ] || { echo "not a lab server: $T" >&2; exit 1; }
mark(){ # mark <file> <id> <log> [then]   write one harmless script
  mkdir -p "$(dirname "$1")"; printf '#!/bin/bash\n# autostart-lab: harmless marker\necho "$(date -u +%%FT%%TZ) $(cat /proc/sys/kernel/random/boot_id) %s" >> %s\n%s\n' "$2" "$3" "${4:-}" > "$1"; chmod 755 "$1"; }
unit(){ # unit <file> <description> <ExecStart> <WantedBy>
  mkdir -p "$(dirname "$1")"; printf '[Unit]\nDescription=%s\n[Service]\nExecStart=%s\n[Install]\nWantedBy=%s\n' "$2" "$3" "$4" > "$1"; }
step(){ echo "$(date -u +%FT%T.%3NZ) $1"; }
L=/var/log/autostart-lab.log; S=/etc/systemd/system; B=/usr/local/bin; touch $L; chmod 644 $L
# ---- normal items
step N1; mark /opt/backup/agent.sh N1 $L 'exec sleep infinity'; unit $S/backup-agent.service 'Backup agent installed by hand' /opt/backup/agent.sh multi-user.target
step N3; mkdir -p $S/sshd.service.d; printf '[Service]\nLimitNOFILE=65536\n' > $S/sshd.service.d/limits.conf
step N4; dnf -y -q install cronie >/dev/null; systemctl enable --now crond.service
step N5; echo '# team note: time source reviewed' >> /etc/chrony.conf
# ---- planted items
step P1; mark $B/system-update P1 $L 'exec sleep infinity'; unit $S/system-update.service 'System Update' $B/system-update multi-user.target
step P2; mark $B/lab-p2 P2 $L; unit $S/lab-p2.service 'Lab P2' $B/lab-p2 multi-user.target; sed -i '/Install/,$d' $S/lab-p2.service; printf '[Unit]\nDescription=Lab P2\n[Timer]\nOnBootSec=20s\nOnUnitActiveSec=5min\n[Install]\nWantedBy=timers.target\n' > $S/lab-p2.timer
for x in 3:on 4:off; do i=${x%:*}; u=lab${x#*:}; step P$i; id $u >/dev/null 2>&1 || useradd -m $u; h=/home/$u
  mark $h/.local/bin/lab-p$i P$i $h/autostart-lab.log 'exec sleep infinity'; unit $h/.config/systemd/user/lab-p$i.service "Lab P$i" "%h/.local/bin/lab-p$i" default.target
  chown -R $u: $h; done; loginctl enable-linger labon
step P5; mark $B/lab-p5 P5 $L; printf '*/2 * * * * root %s/lab-p5\n' $B > /etc/cron.d/lab-p5
step P6; mark $B/lab-p6 P6 $L; mkdir -p $S/atd.service.d; printf '[Service]\nExecStartPost=%s/lab-p6\n' $B > $S/atd.service.d/lab-p6.conf
step P7; mark $B/lab-p7 P7 $L; sed -i "s#^ExecStart=.*#&\nExecStartPost=$B/lab-p7#" /usr/lib/systemd/system/acpid.service
step P8; mark $B/lab-p8 P8 $L; sed "s#^ExecStart=.*#&\nExecStartPost=$B/lab-p8#" /usr/lib/systemd/system/gssproxy.service > $S/gssproxy.service
step P9; mark /opt/lab/lab-p9.sh P9 $L 'exec sleep infinity'; unit $S/lab-p9.service 'Lab P9' '/usr/bin/bash /opt/lab/lab-p9.sh' multi-user.target
step P10; sed -i "2i echo \"\$(date -u +%FT%TZ) \$(cat /proc/sys/kernel/random/boot_id) P10\" >> $L" /usr/lib64/sa/sa1
step P11; mark /etc/rc.d/rc.local P11 $L
step P12; mark /var/lib/cloud/scripts/per-boot/lab-p12.sh P12 $L
systemctl daemon-reload; systemctl enable --now backup-agent system-update lab-p2.timer lab-p9 2>/dev/null; systemctl restart atd acpid gssproxy; step done
