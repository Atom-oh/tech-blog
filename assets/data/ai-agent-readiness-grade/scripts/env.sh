# Shared settings. Required: EXPECTED_ACCOUNT, WORKDIR (outside /tmp and outside any repository).
# Nothing here changes account-wide or organization settings, connects a repository, or opens the network.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= WORKDIR
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); ROLE=re-31-atx-run; TAG=tech-blog-re-31; IMAGE=re-31-atx; SLR=AWSServiceRoleForAWSTransformCustom LOGS=/aws/TransformCustom
mkdir -p "$WORKDIR"/{targets,out}
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
