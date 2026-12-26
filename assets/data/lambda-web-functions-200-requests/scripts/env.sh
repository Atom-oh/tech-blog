# 다른 스크립트가 불러 쓰는 공통 설정. bash에서만 쓴다.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?계정 ID를 넣으세요}" "${WORKDIR:?키와 결과를 둘 폴더를 넣으세요}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= WORKDIR
AWS=${AWS_CLI:-aws}; aws() { command "$AWS" "$@"; }; HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); TAG=re-23
BUCKET=re-23-code-$EXPECTED_ACCOUNT-$AWS_REGION
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "다른 계정입니다" >&2; exit 2; }
mkdir -p "$WORKDIR/out"
