#!/usr/bin/env bash
# [작업 host] service network, client VPC 연결, Security Group, controller IAM. 그 뒤 ops instance에서 controller를 설치한다.
# 여기서 만든 것만 state에 남기고 99-cleanup.sh가 지운다. 같은 이름의 service network가 이미 있으면 멈춘다.
set -euo pipefail; source "$(dirname "$0")/env.sh"
H="$(cd "$(dirname "$0")" && pwd)"
fresh SN SNVA MADE_LATTICE_ROLE
bind
found=$(aws vpc-lattice list-service-networks --query "items[?name=='$SERVICE_NETWORK'].id" --output text)
[[ -z $found || $found == None ]] || { log "service network $SERVICE_NETWORK exists and is not ours; stop"; exit 1; }
save SN "$(aws vpc-lattice create-service-network --name "$SERVICE_NETWORK" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"

# VPC 연결은 호출하는 cluster의 VPC에만 만든다. server VPC(공유 VPC)는 바꾸지 않는다.
save SG_SNVA "$(new_sg "$V1" "$P-snva" "service network association, from c01 only")"
allow SNVA_C01 "$SG_SNVA" 443 "$CSG_c01"
save SNVA "$(aws vpc-lattice create-service-network-vpc-association --service-network-identifier "$SN" --vpc-identifier "$V1" \
  --security-group-ids "$SG_SNVA" --tags "$TAG_KEY=$TAG_VALUE" --query id --output text)"
until s=$(aws vpc-lattice get-service-network-vpc-association --service-network-vpc-association-identifier "$SNVA" --query status --output text) && [[ $s == ACTIVE ]]; do
  [[ $s == *FAILED* ]] && { log "association $s"; exit 1; }; sleep 5; done

ACCT=$(aws sts get-caller-identity --query Account --output text)
curl -fsSL "https://raw.githubusercontent.com/aws/aws-application-networking-k8s/$LATTICE_CONTROLLER_VERSION/files/controller-installation/recommended-inline-policy.json" -o "$WORK/policy.json"
save LATTICE_POLICY "$(aws iam create-policy --policy-name "$P-lattice-policy" --tags "Key=$TAG_KEY,Value=$TAG_VALUE" \
  --policy-document "file://$WORK/policy.json" --query Policy.Arn --output text)"
aws iam create-role --role-name "$P-lattice-role" --tags "Key=$TAG_KEY,Value=$TAG_VALUE" --assume-role-policy-document \
  '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"pods.eks.amazonaws.com"},"Action":["sts:AssumeRole","sts:TagSession"]}]}' >/dev/null
save MADE_LATTICE_ROLE "$P-lattice-role"
aws iam attach-role-policy --role-name "$P-lattice-role" --policy-arn "$LATTICE_POLICY"

PL=$(aws ec2 describe-managed-prefix-lists --filters "Name=prefix-list-name,Values=com.amazonaws.$AWS_REGION.vpc-lattice" --query 'PrefixLists[0].PrefixListId' --output text)
for c in $SERVER_CLUSTERS; do
  v="CSG_$c"
  allow "PL_${c}_8080" "${!v}" 8080 "$PL"; allow "PL_${c}_15021" "${!v}" 15021 "$PL"
  aws eks create-pod-identity-association --cluster-name "$(eks_name "$c")" --namespace aws-application-networking-system \
    --service-account gateway-api-controller --role-arn "arn:aws:iam::$ACCT:role/$P-lattice-role" >/dev/null
done
sleep 15
"$H/ssh-ops.sh" run "AWS_REGION=$AWS_REGION bash ~/lg/scripts/04-controller.sh '$ACCT'"
