# shellcheck shell=bash
# 99-cleanup.sh와 98-verify-gone.sh가 함께 쓰는 조회 함수. env.sh 뒤에 source한다.
# 이 lab의 controller가 만든 Lattice 자원만 고른다(cluster 이름 tag).
# 다른 account가 공유한 자원은 tag를 조회하지 않고 건너뛴다.
ours() { # arn
  local v
  v=$(aws vpc-lattice list-tags-for-resource --resource-arn "$1" \
    --query 'tags."application-networking.k8s.aws/ManagedBy"' --output text) || return 2
  [[ $v == */"$P"-c0[123]/* ]]
}
lattice_list() { # services|target-groups : "id arn" 중 ours만
  local id arn rows acct own=${LAB_ACCOUNT:-}
  rows=$(aws vpc-lattice "list-$1" --query 'items[].[id,arn]' --output text) || return 1
  [[ -n $own ]] || own=$(aws sts get-caller-identity --query Account --output text) || return 1
  [[ -n $own && $own != None ]] || return 1
  while read -r id arn; do
    [[ -n $arn && $arn != None ]] || continue
    IFS=: read -r _ _ _ _ acct _ <<<"$arn"
    [[ -n $acct ]] || return 1
    [[ $acct == "$own" ]] || continue
    local rc=0; ours "$arn" || rc=$?
    ((rc == 2)) && return 1
    ((rc == 0)) && echo "$id"
  done <<<"$rows"
  return 0
}
