#!/bin/bash
# Does merely ASKING about a logged-out user's service start it? Then: stop user services without starting anything.
B=$(cat /proc/sys/kernel/random/boot_id); n(){ grep -c "$B $1\$" "/home/$2/autostart-lab.log"; }; run(){ pgrep -u "$1" -f 'sleep infinity' >/dev/null && echo running || echo none; }
sleep 12; echo "before      lab-p4 process=$(run laboff) runs-this-boot=$(n P4 laboff)"
cat /home/laboff/.config/systemd/user/lab-p4.service >/dev/null; sleep 2; echo "after cat   lab-p4 process=$(run laboff) runs-this-boot=$(n P4 laboff)"
systemctl --user -M laboff@ status lab-p4.service --no-pager >/dev/null 2>&1; sleep 1; echo "after -M    lab-p4 process=$(run laboff) runs-this-boot=$(n P4 laboff)"
sleep 14; echo "15s later   lab-p4 process=$(run laboff)"
for u in labon laboff; do loginctl disable-linger $u; systemctl mask --now user@$(id -u $u).service 2>&1; done; sleep 2
echo "masked      lab-p3 process=$(run labon) lab-p4 process=$(run laboff)"; a=$(n P3 labon)/$(n P4 laboff)
for u in labon laboff; do su -l $u -c 'sleep 3; echo "login ok as $(id -un)"'; done; echo "after login lab-p3 process=$(run labon) lab-p4 process=$(run laboff) runs $a -> $(n P3 labon)/$(n P4 laboff)"
ls -l /home/labon/.config/systemd/user/lab-p3.service /home/laboff/.config/systemd/user/lab-p4.service | cut -d' ' -f1,3-
for u in labon laboff; do systemctl unmask user@$(id -u $u).service 2>&1; done; loginctl enable-linger labon
