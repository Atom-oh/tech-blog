#!/usr/bin/env bash
# Two EKS clusters with the public API endpoint disabled from creation, one managed node group each.
source "$(dirname "$0")/env.sh"
bind
ACCT=$(aws sts get-caller-identity --query Account --output text)
role_arn() { echo "arn:aws:iam::$ACCT:role/$1"; }

create() { # cluster subnet1 subnet2 mark
  aws eks create-cluster --name "$1" --kubernetes-version "$K8S_VERSION" \
    --role-arn "$(role_arn "$P-cluster-role")" \
    --resources-vpc-config "subnetIds=$2,$3,endpointPublicAccess=false,endpointPrivateAccess=true" \
    --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true \
    --upgrade-policy supportType=STANDARD --tags "$TAG_KEY=$TAG_VALUE" >/dev/null
  save "MADE_$4" "$1"
  log "creating $1"
}
create "$C1" "$S1_1" "$S1_2" C1
create "$C2" "$S2_1" "$S2_2" C2
for c in "$C1" "$C2"; do aws eks wait cluster-active --name "$c"; done

for c in "$C1" "$C2"; do
  if [[ $c == "$C1" ]]; then s1=$S1_1 s2=$S1_2; else s1=$S2_1 s2=$S2_2; fi
  aws eks create-addon --cluster-name "$c" --addon-name vpc-cni \
    --configuration-values '{"env":{"WARM_IP_TARGET":"3","MINIMUM_IP_TARGET":"10"}}' >/dev/null
  aws eks create-addon --cluster-name "$c" --addon-name kube-proxy >/dev/null
  aws eks create-addon --cluster-name "$c" --addon-name eks-pod-identity-agent >/dev/null
  aws eks create-nodegroup --cluster-name "$c" --nodegroup-name ng --node-role "$(role_arn "$P-node-role")" \
    --subnets "$s1" "$s2" --instance-types "$NODE_TYPE" --ami-type AL2023_ARM_64_STANDARD \
    --scaling-config minSize=2,maxSize=2,desiredSize=2 --tags "$TAG_KEY=$TAG_VALUE" >/dev/null
  aws eks create-access-entry --cluster-name "$c" --principal-arn "$(role_arn "$P-ops-role")" >/dev/null
  aws eks associate-access-policy --cluster-name "$c" --principal-arn "$(role_arn "$P-ops-role")" \
    --policy-arn arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy --access-scope type=cluster >/dev/null
done
for c in "$C1" "$C2"; do
  aws eks wait nodegroup-active --cluster-name "$c" --nodegroup-name ng
  aws eks create-addon --cluster-name "$c" --addon-name coredns >/dev/null
  aws eks create-pod-identity-association --cluster-name "$c" --namespace kube-system \
    --service-account aws-load-balancer-controller --role-arn "$(role_arn "$P-lbc-role")" >/dev/null
done
for i in 1 2; do
  c="C$i"; c=${!c}
  read -r ep sg <<<"$(aws eks describe-cluster --name "$c" --query 'cluster.[endpoint,resourcesVpcConfig.clusterSecurityGroupId]' --output text)"
  save "EP$i" "${ep#https://}"; save "CSG$i" "$sg"
done
