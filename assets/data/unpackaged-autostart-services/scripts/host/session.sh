#!/bin/bash
# Log in as each test user, enable the user service, log out, and look again 20 seconds later. Prints one TAB-separated line per observation.
say(){ printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "$2" "$3"; }
look(){ # look <when> <user> <unit>    asks from outside, as root
  say "$1" "$3" "process=$(pgrep -u "$2" -f "sleep infinity" >/dev/null && echo running || echo none) manager=$(systemctl is-active "user@$(id -u "$2")") linger=$(loginctl show-user "$2" -p Linger --value 2>/dev/null || echo no-user) sessions=$(loginctl list-sessions --no-legend | grep -cw "$2")"; }
for x in "labon lab-p3" "laboff lab-p4"; do set -- $x; u=$1 n=$2; unset X
  [ "${MODE:-first}" = first ] && X="systemctl --user daemon-reload; systemctl --user enable --now $n.service 2>/dev/null;"
  su -l "$u" -c "$X sleep 3; systemctl --user is-active $n.service; loginctl show-session \$XDG_SESSION_ID -p Type -p Service -p State --value | paste -sd' '; sleep 5" > /tmp/ses-$u 2>&1 & 
done
sleep 5; for x in "labon lab-p3" "laboff lab-p4"; do set -- $x; look "로그인 중" "$1" "$2"; say "세션" "$2" "$(paste -sd' ' /tmp/ses-$1)"; done
wait; sleep 20; for x in "labon lab-p3" "laboff lab-p4"; do set -- $x; look "로그아웃 20초 뒤" "$1" "$2"; done; rm -f /tmp/ses-*
