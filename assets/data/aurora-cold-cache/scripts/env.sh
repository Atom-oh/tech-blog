# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAMES (two existing private subnets in different AZs, Name tags, space separated;
# the DB instances and load servers all go to the AZ of the first one), WORKDIR.
# Nothing here creates a VPC, a public IP, a load balancer or an ingress rule open to the internet.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAMES:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=8
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=re-22; TAG=tech-blog-re-22-ccm; ST=$WORKDIR/state.env; OUT=$WORKDIR/out
CLUSTERS=${CLUSTERS:-"a b"}; ENGINE_VERSION=${ENGINE_VERSION:-17.9}; DB_CLASS=${DB_CLASS:-db.r8g.large}; HOST_TYPE=${HOST_TYPE:-c7g.large}; HOURS=${HOURS:-5}
mkdir -p "$OUT"; touch "$ST"; . "$ST"
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
put(){ echo "$1='$2'" >> "$ST"; export "$1=$2"; }
say(){ echo "$(date -u +%FT%TZ) $*"; }
T="Key=Project,Value=$TAG"
