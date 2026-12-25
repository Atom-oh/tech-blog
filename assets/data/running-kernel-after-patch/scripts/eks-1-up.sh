#!/usr/bin/env bash
# Private-only EKS cluster in an EXISTING VPC, plus one "tools" node that is never replaced during the test.
. "$(dirname "$0")/env.sh"; network; C=$P
echo "free IPs before: $(free_ips "${SUBNETS[@]}")" | tee "$OUT/eks-free-ips.txt"
role $P-cluster eks.amazonaws.com AmazonEKSClusterPolicy
role $P-node ec2.amazonaws.com AmazonEKSWorkerNodePolicy AmazonEKS_CNI_Policy AmazonEC2ContainerRegistryReadOnly AmazonSSMManagedInstanceCore
sleep 12   # IAM propagation
acct=$EXPECTED_ACCOUNT
aws eks create-cluster --name $C --kubernetes-version $EKS_VERSION --role-arn "arn:aws:iam::$acct:role/$P-cluster" --tags Project=$TAG \
  --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true --upgrade-policy supportType=STANDARD \
  --resources-vpc-config "subnetIds=$(IFS=,; echo "${SUBNETS[*]}"),endpointPublicAccess=false,endpointPrivateAccess=true" --query cluster.status --output text
aws ec2 create-launch-template --launch-template-name $P-nodes --tag-specifications "ResourceType=launch-template,Tags=[{Key=Project,Value=$TAG}]" --query LaunchTemplate.LaunchTemplateName --output text --launch-template-data "{
  \"MetadataOptions\":{\"HttpTokens\":\"required\",\"HttpPutResponseHopLimit\":1},
  \"TagSpecifications\":[{\"ResourceType\":\"instance\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"},{\"Key\":\"Name\",\"Value\":\"$P-node\"}]},{\"ResourceType\":\"volume\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"}]}]}"
aws eks wait cluster-active --name $C
# Keep few spare Pod IPs per node: this subnet is shared with other work.
aws eks create-addon --cluster-name $C --addon-name vpc-cni --resolve-conflicts OVERWRITE --tags Project=$TAG --query addon.status --output text \
  --configuration-values '{"env":{"WARM_IP_TARGET":"1","MINIMUM_IP_TARGET":"3","WARM_ENI_TARGET":"0"}}'
sleep 20
aws eks create-nodegroup --cluster-name $C --nodegroup-name $P-tools --node-role "arn:aws:iam::$acct:role/$P-node" --subnets "${SUBNETS[1]}" \
  --ami-type AL2023_ARM_64_STANDARD --release-version $NG_NEW --instance-types t4g.small --scaling-config minSize=1,maxSize=1,desiredSize=1 \
  --labels role=tools --launch-template name=$P-nodes --tags Project=$TAG --query nodegroup.status --output text
aws eks wait nodegroup-active --cluster-name $C --nodegroup-name $P-tools
aws eks describe-cluster --name $C --query 'cluster.[status,version,platformVersion,resourcesVpcConfig.endpointPublicAccess]' --output text | tee "$OUT/eks-cluster.txt"
