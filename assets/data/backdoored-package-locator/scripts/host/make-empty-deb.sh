#!/bin/sh
# Build an EMPTY .deb that only has the given name and version. It contains one text file and no program, service, or script.
# Usage: make-empty-deb.sh <name> <version> <output.deb>      Needs dpkg-deb (any Debian or Ubuntu machine or container).
set -eu
d=$(mktemp -d); mkdir -p "$d/DEBIAN" "$d/usr/share/doc/$1"
printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: pkgfind-lab <lab@example.invalid>\nDescription: EMPTY test package, not the real %s\n' "$1" "$2" "$1" > "$d/DEBIAN/control"
echo "Empty test package. Only the name and version match $1 $2." > "$d/usr/share/doc/$1/README.pkgfind-lab"
chmod -R u=rwX,go=rX "$d"; dpkg-deb --root-owner-group --build "$d" "$3" >/dev/null; rm -rf "$d"
