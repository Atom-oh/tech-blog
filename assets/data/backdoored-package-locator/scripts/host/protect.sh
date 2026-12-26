#!/bin/bash
# First-boot script: make sure apt can never replace the empty test package with the real one.
systemctl mask --now apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service apt-daily.service apt-daily-upgrade.service || true
printf 'Package: anacron\nPin: release *\nPin-Priority: -1\n' > /etc/apt/preferences.d/pkgfind-lab
