#!/bin/bash
# Read-only check of ONE server's own package database. Usage: check-package.sh <package name>
# Prints one JSON line. status: installed (or dpkg's word for a half-done install), not-installed, or unknown when the database could not be read.
# unknown also exits 3, so Run Command reports Failed instead of Success. "dpkg-query -W NAME" alone is not enough: it succeeds for a package that is only mentioned by another one.
n=$1; db=none; v=; st=unknown
if command -v dpkg-query >/dev/null; then db=dpkg
  if o=$(dpkg-query -W -f '${db:Status-Status} ${Version}\n' "$n" 2>/dev/null); then
    o=$(grep -vE '^(not-installed|config-files)( |$)' <<<"$o"); st=not-installed
    [ -z "$o" ] || { st=$(cut -d' ' -f1 <<<"$o" | sort -u | paste -sd,); v=$(cut -d' ' -f2 <<<"$o" | paste -sd,); }
  elif [ $? = 1 ] && dpkg-query -W dpkg >/dev/null 2>&1; then st=not-installed; fi      # "no such package" counts only if the database itself is readable
elif command -v rpm >/dev/null; then db=rpm
  if o=$(rpm -q --qf '%{EPOCHNUM}:%{VERSION}-%{RELEASE}\n' "$n" 2>/dev/null); then st=installed; v=$(paste -sd, <<<"$o"); elif rpm -q rpm >/dev/null 2>&1; then st=not-installed; fi; fi
f=$(command -v "$n" || true); o=
[ -z "$f" ] || case $db in dpkg) o=$(dpkg-query -S "$f" 2>/dev/null | cut -d: -f1);; rpm) o=$(rpm -qf --qf '%{NAME}' "$f" 2>/dev/null) || o=;; esac
. /etc/os-release
printf '{"os":"%s:%s","db":"%s","status":"%s","version":"%s","file":"%s","owner":"%s"}\n' "$ID" "$VERSION_ID" "$db" "$st" "$v" "$f" "$o"
[ "$st" != unknown ] || exit 3
