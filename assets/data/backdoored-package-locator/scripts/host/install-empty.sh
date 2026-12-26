#!/bin/bash
# install-empty.sh <version>: build and install the empty package here, then hold it. make-empty-deb.sh is prepended by the caller.
set -eu
[ -f /etc/apt/preferences.d/pkgfind-lab ] || { echo "not protected, stop"; exit 1; }
# "dpkg-query -W anacron" alone succeeds even when it is not installed, if another package merely mentions the name. Check the status.
[ "$(dpkg-query -W -f '${db:Status-Status}' anacron 2>/dev/null)" != installed ] || { echo "anacron already installed, stop"; exit 1; }
make_empty_deb anacron "$1" /root/empty.deb
dpkg -i /root/empty.deb >/dev/null; echo "anacron hold" | dpkg --set-selections; rm -f /root/empty.deb
echo "installed_at $(date -u +%FT%TZ)"; dpkg-query -W -f '${Package}\t${Version}\t${db:Status-Status}\t${Maintainer}\n' anacron
