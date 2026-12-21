for p in "$@"; do kubectl exec -i -n ${p%%/*} ${p##*/} -- sh -c 'cat > /tmp/probe.sh' < probe.sh; done
