#!/bin/bash
# Runs in Bottlerocket's control container. plant: try the four places. after: see what is left. Harmless: the unit only touches a file.
case $1 in
plant) IN='H=/.bottlerocket/rootfs; r(){ sheltie "$@" 2>&1; echo "  rc=$?"; }; echo "boot=$(cat /proc/sys/kernel/random/boot_id)"
echo "a. unit in /etc"; printf "[Unit]\nDescription=Lab B-a\n[Service]\nType=oneshot\nExecStart=/usr/bin/touch /local/lab-ran-a\n[Install]\nWantedBy=multi-user.target\n" > $H/etc/systemd/system/lab-a.service; echo "  write rc=$?"
r systemctl daemon-reload; r systemctl enable lab-a.service; r systemctl start lab-a.service; ls -l --time-style=full-iso $H/local/lab-ran-a
echo "b. file in /usr"; r touch /usr/lib/systemd/system/lab-b.service
echo "c. file in /local"; r touch /local/lab-c'
  apiclient exec admin bash -c "$IN" </dev/null 2>&1
  echo "d. host container through the settings API"; S=$(apiclient get settings.host-containers.admin.source | grep -o '[0-9]*\.dkr[^"]*')
  apiclient set host-containers.lab-d.source="$S" host-containers.lab-d.enabled=true host-containers.lab-d.superpowered=false; echo "  rc=$?"; sleep 5;;
esac
IN='H=/.bottlerocket/rootfs; echo "boot=$(cat /proc/sys/kernel/random/boot_id) now=$(date -u +%FT%TZ)"; for f in etc/systemd/system/lab-a.service etc/systemd/system/multi-user.target.wants/lab-a.service local/lab-ran-a local/lab-c; do echo "$f: $(stat -c "present %y" $H/$f 2>/dev/null || ([ -L $H/$f ] && echo present link || echo gone))"; done
for u in lab-a.service host-containers@lab-d.service; do echo "$u: $(sheltie systemctl show $u -p LoadState -p ActiveState -p ActiveEnterTimestamp --value 2>&1 | paste -sd" ")"; done'
apiclient exec admin bash -c "$IN" </dev/null 2>&1; echo "settings: $(apiclient get settings.host-containers | grep -oE '"(admin|control|lab-d|amazon-guardduty-agent)"' | paste -sd' ')"
