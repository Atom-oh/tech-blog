#!/bin/bash
# Read-only check of ONE server's own package database. Usage: check-package.sh <package name>
# Prints one JSON line. "dpkg-query -W NAME" alone is not enough: it succeeds for a package that is only mentioned by another one.
n=$1; db=none; v=; st=
if command -v dpkg-query >/dev/null; then db=dpkg; st=$(dpkg-query -W -f '${db:Status-Status}\n' "$n" 2>/dev/null | sort -u | paste -sd,); [[ ,$st, == *,installed,* ]] && v=$(dpkg-query -W -f '${Version}\n' "$n" | paste -sd,)
elif command -v rpm >/dev/null; then db=rpm; v=$(rpm -q --qf '%{EPOCHNUM}:%{VERSION}-%{RELEASE}\n' "$n") && st=installed || { v=; st=not-installed; }; fi
f=$(command -v "$n" || true); o=
[ -z "$f" ] || case $db in dpkg) o=$(dpkg-query -S "$f" 2>/dev/null | cut -d: -f1);; rpm) o=$(rpm -qf --qf '%{NAME}' "$f" 2>/dev/null) || o=;; esac
. /etc/os-release
printf '{"os":"%s:%s","db":"%s","status":"%s","version":"%s","file":"%s","owner":"%s"}\n' "$ID" "$VERSION_ID" "$db" "$st" "$v" "$f" "$o"
