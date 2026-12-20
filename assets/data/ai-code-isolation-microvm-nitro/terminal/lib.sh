# shared helpers for asciinema drivers: show a command, then run it
c() { printf '\n\033[38;5;244m# %s\033[0m\n' "$1"; sleep 1.2; }
p() { printf '\033[1;32m$\033[0m %s\n' "$1"; sleep 0.8; eval "$1"; sleep 1.6; }
now() { date +%s.%N; }
el() { python3 -c "import sys;print(f'{float(sys.argv[2])-float(sys.argv[1]):.2f}s')" "$1" "$2"; }
