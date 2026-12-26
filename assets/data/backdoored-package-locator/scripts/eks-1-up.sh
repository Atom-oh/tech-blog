#!/usr/bin/env bash
# Private-only EKS cluster in an EXISTING VPC with two small nodes. No CoreDNS: the test Pods use the host network and need no name lookup.
. "$(dirname "$0")/env.sh"; network; C=$P
role $P-cluster eks.amazonaws.com AmazonEKSClusterPolicy
role $P-node ec2.amazonaws.com AmazonEKSWorkerNodePolicy AmazonEKS_CNI_Policy AmazonEC2ContainerRegistryPullOnly AmazonSSMManagedInstanceCore
sleep 12   # IAM propagation
aws eks create-cluster --name $C --kubernetes-version $EKS_VERSION --role-arn "arn:aws:iam::$EXPECTED_ACCOUNT:role/$P-cluster" --tags Project=$TAG --no-bootstrap-self-managed-addons \
  --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true --upgrade-policy supportType=STANDARD \
  --resources-vpc-config "subnetIds=$(IFS=,; echo "${SUBNETS[*]}"),endpointPublicAccess=false,endpointPrivateAccess=true" --query cluster.status --output text
aws ec2 create-launch-template --launch-template-name $P-nodes --tag-specifications "ResourceType=launch-template,Tags=[{Key=Project,Value=$TAG}]" --query LaunchTemplate.LaunchTemplateName --output text --launch-template-data "{
  \"MetadataOptions\":{\"HttpTokens\":\"required\",\"HttpPutResponseHopLimit\":1},
  \"TagSpecifications\":[{\"ResourceType\":\"instance\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"},{\"Key\":\"Name\",\"Value\":\"$P-node\"}]},{\"ResourceType\":\"volume\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"}]}]}"
aws eks wait cluster-active --name $C
aws eks create-addon --cluster-name $C --addon-name vpc-cni --resolve-conflicts OVERWRITE --tags Project=$TAG --query addon.status --output text \
  --configuration-values '{"env":{"WARM_IP_TARGET":"1","MINIMUM_IP_TARGET":"1","WARM_ENI_TARGET":"0"}}'
aws eks create-addon --cluster-name $C --addon-name kube-proxy --tags Project=$TAG --query addon.status --output text
aws eks create-nodegroup --cluster-name $C --nodegroup-name $P-nodes --node-role "arn:aws:iam::$EXPECTED_ACCOUNT:role/$P-node" --subnets "${SUBNETS[1]}" \
  --ami-type AL2023_ARM_64_STANDARD --instance-types t4g.medium --scaling-config minSize=2,maxSize=2,desiredSize=2 \
  --launch-template name=$P-nodes --tags Project=$TAG --query nodegroup.status --output text
aws eks wait nodegroup-active --cluster-name $C --nodegroup-name $P-nodes
aws eks describe-cluster --name $C --query 'cluster.[status,version,platformVersion,resourcesVpcConfig.endpointPublicAccess]' --output text | tee "$OUT/eks-cluster.txt"
