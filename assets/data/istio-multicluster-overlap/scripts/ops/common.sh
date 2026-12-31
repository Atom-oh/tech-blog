# Sourced by every script on the ops instance.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lab.env"
export AWS_REGION AWS_PAGER=""
ISTIO_VERSION="${ISTIO_VERSION:-1.32.2}"
export PATH="$HOME/bin:$HOME/istio-$ISTIO_VERSION/bin:$PATH"
ISTIO_DIR="$HOME/istio-$ISTIO_VERSION"
k1() { kubectl --context c1 "$@"; }
k2() { kubectl --context c2 "$@"; }
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
