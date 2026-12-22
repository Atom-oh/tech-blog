#!/usr/bin/env bash
# Create the private-only test cluster and identities. Never creates a VPC, NAT, public IP, LB or inbound rule.
# Usage: source env.sh; bash setup.sh <iam|wid|cluster|nodes|addons|assoc>
set -euo pipefail
[ "$ACCT" = "${EXPECTED_ACCOUNT:?set EXPECTED_ACCOUNT}" ] || { echo "wrong account"; exit 1; }
T="Key=Project,Value=$PROJECT"
step_iam(){
  for p in cluster:eks node:ec2 pod-a:pods pod-b:pods pod-c:pods; do
    $AWS iam create-role --role-name ep07-jwt-${p%%:*}-role --assume-role-policy-document file://policies/trust-${p##*:}.json --tags $T --query Role.RoleName --output text; done
  $AWS iam attach-role-policy --role-name ep07-jwt-cluster-role --policy-arn arn:aws:iam::aws:policy/AmazonEKSClusterPolicy
  for p in AmazonEKSWorkerNodePolicy AmazonEKS_CNI_Policy AmazonEC2ContainerRegistryReadOnly AmazonSSMManagedInstanceCore; do
    $AWS iam attach-role-policy --role-name ep07-jwt-node-role --policy-arn arn:aws:iam::aws:policy/$p; done
  $AWS iam put-role-policy --role-name ep07-jwt-node-role --policy-name trust-bundles --policy-document file://policies/node-role-inline.json
  for r in a b c; do $AWS iam put-role-policy --role-name ep07-jwt-pod-$r-role --policy-name own-jwt --policy-document file://policies/pod-role-policy.json; done
}
step_wid(){
  $AWS iam create-workload-identity-provider --provider-name ep07-jwt --scheme SPIFFE --workload-identity-domain $TD --description "tech-blog ep07 measurement" --tags $T --output json > out/provider.json
  for g in $GROUPS_ rep; do g=${g%%:*}; bash setup.sh template $g; done
}
step_template(){ # also used to restore a deleted template
  sed "s/__ACCT__/$ACCT/g" policies/attest.tmpl.json > out/attest.json
  $AWS iam create-workload-identity-template --name ep07-$1 --workload-identity-provider-arn $PROV \
    --path-pattern "$1/{aws:RequestedRegion}/eks/{aws:WorkloadAttestation/aws/eks/ClusterName}/ns/{aws:WorkloadAttestation/aws/eks/Namespace}/sa/{aws:WorkloadAttestation/aws/eks/ServiceAccount}" \
    --attestation-policy file://out/attest.json --tags $T --query Arn --output text
}
step_cluster(){
  V=$($AWS ec2 describe-vpcs --filters Name=tag:Name,Values=$VPC_NAME --query 'Vpcs[0].VpcId' --output text); [ "$V" != None ]
  S=$($AWS ec2 describe-subnets --filters Name=vpc-id,Values=$V Name=tag:Name,Values='<VPC_STACK>/PrivateSubnet*' --query 'Subnets[].SubnetId' --output text); echo $S > out/subnets.txt
  $AWS eks create-cluster --name $CLUSTER --kubernetes-version 1.36 --role-arn arn:aws:iam::$ACCT:role/ep07-jwt-cluster-role \
    --resources-vpc-config "subnetIds=$(echo $S|tr ' ' ,),endpointPublicAccess=false,endpointPrivateAccess=true" \
    --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true --tags Project=$PROJECT --query cluster.status --output text
}
step_nodes(){
  LT=$($AWS ec2 create-launch-template --launch-template-name ep07-jwt-nodes --launch-template-data file://policies/lt.json --tag-specifications "ResourceType=launch-template,Tags=[{$T}]" --query LaunchTemplate.LaunchTemplateId --output text)
  $AWS eks create-nodegroup --cluster-name $CLUSTER --nodegroup-name ep07-ng --node-role arn:aws:iam::$ACCT:role/ep07-jwt-node-role --subnets $(cat out/subnets.txt) \
    --instance-types t4g.medium --ami-type AL2023_ARM_64_STANDARD --scaling-config minSize=2,maxSize=2,desiredSize=2 --launch-template id=$LT --tags Project=$PROJECT --query nodegroup.status --output text
}
step_addons(){
  $AWS eks create-addon --cluster-name $CLUSTER --addon-name eks-pod-identity-agent --addon-version v1.5.0-eksbuild.3 --configuration-values '{"workloadIdentity":{"enabled":true}}' --tags Project=$PROJECT --query addon.status --output text
}
step_assoc(){ : > out/associations.txt
  for g in $GROUPS_ $GUEST; do IFS=: read -r sa r t <<<"$g"; t=${t:-$sa}
    id=$($AWS eks create-pod-identity-association --cluster-name $CLUSTER --namespace ep07 --service-account $sa --role-arn arn:aws:iam::$ACCT:role/ep07-jwt-pod-$r-role \
      --workload-identity-config "{\"enabled\":true,\"templateArn\":\"arn:aws:iam::$ACCT:workload-identity-template/ep07-$t\",\"providerArn\":\"$PROV\"}" --tags Project=$PROJECT --query association.associationId --output text)
    echo "$sa $id" >> out/associations.txt; done; cat out/associations.txt
}
s=$1; shift; "step_$s" "$@"
