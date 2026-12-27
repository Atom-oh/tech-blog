#!/usr/bin/env bash
# ./lab.sh up        이미 있는 VPC의 사설 서브넷에 시험용 EKS 클러스터를 만든다(API 엔드포인트는 사설 전용)
# ./lab.sh survey    노드 그룹을 세 가지 방법으로 1대씩 만들어 메타데이터 기본값을 읽는다(tunnel을 켠 뒤에)
# ./lab.sh nodes N   hop limit 2로 노드 N대를 만든다(본 실험용)
# ./lab.sh tunnel    사설 엔드포인트로 가는 통로를 연다(계속 실행). 다른 셸에서 kubectl을 쓴다
# ./lab.sh down      Project=re-28 태그가 있는 것만 지우고, 없어졌는지 다시 조회한다
#
# 필요한 값: VPC_NAME, SUBNET_NAMES(사설 서브넷 두 개의 Name 태그), WORKDIR(이름과 kubeconfig를 둘 곳)
# VPC, 공인 IP, 로드 밸런서, 인터넷에 여는 인바운드 규칙은 만들지 않는다. 계정 설정도 바꾸지 않는다.
set -euo pipefail
: "${WORKDIR:?}"
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-2} AWS_PAGER=
TAG=re-28 C=re-28-lab; K8S=${K8S:-1.37} PORT=${PORT:-18428}; HERE=$(cd "$(dirname "$0")" && pwd)
export KUBECONFIG=$WORKDIR/kubeconfig; ENV=$WORKDIR/lab.env; mkdir -p "$WORKDIR"; [ ! -e "$ENV" ] || . "$ENV"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
TAGS="Key=Project,Value=$TAG"

network() {
  : "${VPC_NAME:?}" "${SUBNET_NAMES:?}"; local n id pub
  VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
  [[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC를 찾지 못했습니다. 새로 만들지 않고 멈춥니다" >&2; exit 1; }
  SUBNETS=()
  for n in $SUBNET_NAMES; do
    read -r id pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" "Name=tag:Name,Values=$n" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
    [[ $id == subnet-* && $pub == False ]] || { echo "서브넷 $n: 없거나 공인 IP를 주는 서브넷" >&2; exit 1; }
    SUBNETS+=("$id")
  done
}

role() {   # role <이름> <신뢰 정책> <관리형 정책>...
  local r=$1 trust=$2 p; shift 2
  aws iam create-role --role-name "$r" --tags "$TAGS" --assume-role-policy-document "$trust" --query Role.RoleName --output text
  for p in "$@"; do aws iam attach-role-policy --role-name "$r" --policy-arn "arn:aws:iam::aws:policy/$p"; done
}
service() { printf '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"%s"},"Action":%s}]}' "$1" "${2:-\"sts:AssumeRole\"}"; }
reader() { # reader <역할> <폴더>: 시험용 버킷의 한 폴더만 읽는 권한
  aws iam put-role-policy --role-name "$1" --policy-name read-lab-bucket --policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"s3:GetObject\",\"Resource\":\"arn:aws:s3:::$BUCKET/$2/*\"}]}"
}

up() {
  [ ! -e "$ENV" ] || { echo "$ENV가 이미 있습니다. 먼저 ./lab.sh down"; exit 1; }
  network; local id; id=$(od -An -N5 -tx1 /dev/urandom | tr -d ' \n'); BUCKET=re-28-lab-$id
  echo "BUCKET=$BUCKET" > "$ENV"
  # 시험용 버킷과 가짜 데이터
  aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration "LocationConstraint=$AWS_DEFAULT_REGION" > /dev/null
  aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{$TAGS}]"
  aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
  echo '가짜 데이터: 노드 역할만 읽을 수 있다' | aws s3 cp - "s3://$BUCKET/node/fake.txt" --only-show-errors
  echo '가짜 데이터: 앱 역할만 읽을 수 있다' | aws s3 cp - "s3://$BUCKET/app/fake.txt" --only-show-errors
  # 역할. 통로용 서버는 노드와 다른 역할을 쓴다. 노드 역할을 끊어도 관찰할 수 있어야 하기 때문이다
  role re-28-cluster "$(service eks.amazonaws.com)" AmazonEKSClusterPolicy
  role re-28-node "$(service ec2.amazonaws.com)" AmazonEKSWorkerNodePolicy AmazonEKS_CNI_Policy AmazonEC2ContainerRegistryPullOnly
  role re-28-tunnel "$(service ec2.amazonaws.com)" AmazonSSMManagedInstanceCore
  role re-28-app-podid "$(service pods.eks.amazonaws.com '["sts:AssumeRole","sts:TagSession"]')"
  reader re-28-node node; reader re-28-app-podid app
  aws iam create-instance-profile --instance-profile-name re-28-tunnel --tags "$TAGS" > /dev/null
  aws iam add-role-to-instance-profile --instance-profile-name re-28-tunnel --role-name re-28-tunnel
  sleep 12   # IAM 전파
  aws eks create-cluster --name $C --kubernetes-version "$K8S" --role-arn "arn:aws:iam::$ACCOUNT:role/re-28-cluster" --tags Project=$TAG --no-bootstrap-self-managed-addons \
    --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true --upgrade-policy supportType=STANDARD \
    --resources-vpc-config "subnetIds=$(IFS=,; echo "${SUBNETS[*]}"),endpointPublicAccess=false,endpointPrivateAccess=true" --query cluster.status --output text
  aws ecr create-repository --repository-name re-28-pull --tags "$TAGS" --query repository.repositoryName --output text
  aws eks wait cluster-active --name $C
  # 네트워크 정책은 VPC CNI에서 기본으로 꺼져 있어 켠다. 나머지는 모두 기본 설정
  aws eks create-addon --cluster-name $C --addon-name vpc-cni --configuration-values '{"enableNetworkPolicy":"true"}' --tags Project=$TAG --query addon.addonVersion --output text
  local a; for a in kube-proxy eks-pod-identity-agent coredns; do aws eks create-addon --cluster-name $C --addon-name $a --tags Project=$TAG --query addon.addonVersion --output text; done
  # IRSA
  local issuer sub; issuer=$(aws eks describe-cluster --name $C --query cluster.identity.oidc.issuer --output text)
  aws iam create-open-id-connect-provider --url "$issuer" --client-id-list sts.amazonaws.com --tags "$TAGS" > /dev/null
  echo "ISSUER=${issuer#https://}" >> "$ENV"; sub=${issuer#https://}
  role re-28-app-irsa "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Federated\":\"arn:aws:iam::$ACCOUNT:oidc-provider/$sub\"},\"Action\":\"sts:AssumeRoleWithWebIdentity\",\"Condition\":{\"StringEquals\":{\"$sub:aud\":\"sts.amazonaws.com\",\"$sub:sub\":\"system:serviceaccount:shop:irsa\"}}}]}"
  reader re-28-app-irsa app
  aws eks create-pod-identity-association --cluster-name $C --namespace shop --service-account podid --role-arn "arn:aws:iam::$ACCOUNT:role/re-28-app-podid" --tags Project=$TAG --query association.serviceAccount --output text
  # 통로용 서버. 클러스터 보안 그룹을 그대로 쓰므로 인바운드 규칙을 더하지 않는다
  local sg ami; sg=$(aws eks describe-cluster --name $C --query cluster.resourcesVpcConfig.clusterSecurityGroupId --output text)
  ami=resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64
  id=$(aws ec2 run-instances --image-id "$ami" --instance-type t4g.small --subnet-id "${SUBNETS[0]}" --security-group-ids "$sg" --no-associate-public-ip-address \
    --iam-instance-profile Name=re-28-tunnel --metadata-options HttpTokens=required,HttpPutResponseHopLimit=1 \
    --tag-specifications "ResourceType=instance,Tags=[{$TAGS},{Key=Name,Value=re-28-tunnel}]" "ResourceType=volume,Tags=[{$TAGS}]" --query 'Instances[0].InstanceId' --output text)
  echo "TUNNEL=$id" >> "$ENV"; echo "준비됨: $C"
}

template() { # template <이름> <MetadataOptions JSON 또는 빈 값>
  aws ec2 create-launch-template --launch-template-name "$1" --tag-specifications "ResourceType=launch-template,Tags=[{$TAGS}]" --query LaunchTemplate.LaunchTemplateName --output text \
    --launch-template-data "{${2:+\"MetadataOptions\":$2,}\"TagSpecifications\":[{\"ResourceType\":\"instance\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"},{\"Key\":\"Name\",\"Value\":\"$1\"}]},{\"ResourceType\":\"volume\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"}]}]}"
}
group() { # group <이름> <대수> [시작 템플릿 이름]
  aws eks create-nodegroup --cluster-name $C --nodegroup-name "$1" --node-role "arn:aws:iam::$ACCOUNT:role/re-28-node" --subnets "${SUBNETS[@]}" --ami-type AL2023_ARM_64_STANDARD \
    --instance-types t4g.medium --scaling-config "minSize=0,maxSize=8,desiredSize=$2" ${3:+--launch-template name=$3} --tags Project=$TAG --query nodegroup.nodegroupName --output text
}
options() { # 노드 그룹별로 실제 서버에 적용된 값
  aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$C" Name=instance-state-name,Values=running --output json --query \
    'Reservations[].Instances[].{group: Tags[?Key==`eks:nodegroup-name`].Value | [0], tokens: MetadataOptions.HttpTokens, hop: MetadataOptions.HttpPutResponseHopLimit, endpoint: MetadataOptions.HttpEndpoint, ipv6: MetadataOptions.HttpProtocolIpv6}' | jq -c '.[]'
}
survey() {
  network; aws eks describe-nodegroup --cluster-name $C --nodegroup-name re-28-survey-plain > /dev/null 2>&1 || { template re-28-survey-template ""; group re-28-survey-plain 1; group re-28-survey-template 1 re-28-survey-template; }
  # eksctl의 기본값. 이미 있는 VPC와 서브넷을 적어 새 VPC를 만들지 않게 한다
  local sg; sg=$(aws eks describe-cluster --name $C --query cluster.resourcesVpcConfig.clusterSecurityGroupId --output text)
  cat > "$WORKDIR/eksctl.yaml" <<Y
apiVersion: eksctl.io/v1alpha5
kind: ClusterConfig
metadata: {name: $C, region: $AWS_DEFAULT_REGION, version: "$K8S"}
vpc:
  id: $VPC
  securityGroup: $sg
  subnets: {private: {a: {id: ${SUBNETS[0]}}, b: {id: ${SUBNETS[1]}}}}
managedNodeGroups:
  - {name: re-28-survey-eksctl, instanceType: t4g.medium, desiredCapacity: 1, minSize: 0, maxSize: 1, privateNetworking: true, volumeSize: 20,
     amiFamily: AmazonLinux2023, iam: {instanceRoleARN: "arn:aws:iam::$ACCOUNT:role/re-28-node"}, tags: {Project: $TAG}}
Y
  # eksctl은 API 서버에 직접 닿아야 한다. 컨테이너 안에서만 엔드포인트 이름을 통로(./lab.sh tunnel)로 돌린다
  local host; host=$(aws eks describe-cluster --name $C --query cluster.endpoint --output text | sed 's#https://##')
  docker run --rm --network host --add-host "$host:127.0.0.28" -v "$(command -v eksctl):/eksctl:ro" -v "$WORKDIR/eksctl.yaml:/c.yaml:ro" --entrypoint bash public.ecr.aws/lambda/python:3.13 -c '
    python3 -c "
import socket,threading
def pipe(a,b):
    try:
        while d:=a.recv(65536): b.sendall(d)
    except OSError: pass
    finally: b.close()
s=socket.create_server((\"127.0.0.28\",443))
while 1:
    c,_=s.accept(); u=socket.create_connection((\"127.0.0.1\",'"$PORT"'))
    for x in ((c,u),(u,c)): threading.Thread(target=pipe,args=x,daemon=True).start()
" & sleep 1; /eksctl create nodegroup -f /c.yaml --timeout 12m' || echo "eksctl 종료 코드 $?"
  local g; for g in plain template; do aws eks wait nodegroup-active --cluster-name $C --nodegroup-name re-28-survey-$g; done
  options
}
nodes() { network; template re-28-hop2 '{"HttpTokens":"required","HttpPutResponseHopLimit":2}'; group re-28-hop2 "${1:?대수}" re-28-hop2; aws eks wait nodegroup-active --cluster-name $C --nodegroup-name re-28-hop2; options; }

tunnel() {
  local host; host=$(aws eks describe-cluster --name $C --query cluster.endpoint --output text | sed 's#https://##')
  aws eks update-kubeconfig --name $C --kubeconfig "$KUBECONFIG" > /dev/null; chmod 600 "$KUBECONFIG"
  kubectl config set-cluster "$(kubectl config view -o jsonpath='{.clusters[0].name}')" --server="https://127.0.0.1:$PORT" --tls-server-name="$host" > /dev/null
  while true; do aws ssm start-session --target "$TUNNEL" --document-name AWS-StartPortForwardingSessionToRemoteHost \
    --parameters "{\"host\":[\"$host\"],\"portNumber\":[\"443\"],\"localPortNumber\":[\"$PORT\"]}" || true; sleep 2; done
}

# 목록이 여러 쪽이면 --query의 숫자가 쪽마다 나오므로 더한다
count() { local n; n=$("${@:2}" --output text) || { echo "조회 실패: $1"; left=1; return; }; n=$(awk '{s+=$1} END{print s+0}' <<< "$n"); echo "$1: $n"; [ "$n" = 0 ] || left=1; }
down() {
  local g r p s id left=0 try
  for g in $(aws eks list-nodegroups --cluster-name $C --query 'nodegroups[]' --output text 2>/dev/null); do
    [ "$g" = re-28-survey-eksctl ] || aws eks delete-nodegroup --cluster-name $C --nodegroup-name "$g" --query nodegroup.status --output text; done
  # eksctl은 스택에 삭제 보호를 켜 두고 스스로 지울 때 끈다. 여기서는 직접 끈다
  s=eksctl-$C-nodegroup-re-28-survey-eksctl; aws cloudformation update-termination-protection --no-enable-termination-protection --stack-name $s > /dev/null 2>&1 || true
  aws cloudformation delete-stack --stack-name $s; aws cloudformation wait stack-delete-complete --stack-name $s
  for g in $(aws eks list-nodegroups --cluster-name $C --query 'nodegroups[]' --output text 2>/dev/null); do aws eks wait nodegroup-deleted --cluster-name $C --nodegroup-name "$g"; done
  id=$(aws ec2 describe-instances --filters Name=tag:Project,Values=$TAG Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
  [ -z "$id" ] || { aws ec2 terminate-instances --instance-ids $id > /dev/null; aws ec2 wait instance-terminated --instance-ids $id; }
  if aws eks describe-cluster --name $C > /dev/null 2>&1; then aws eks delete-cluster --name $C --query cluster.status --output text; aws eks wait cluster-deleted --name $C; fi
  for g in $(aws ec2 describe-launch-templates --filters Name=tag:Project,Values=$TAG --query 'LaunchTemplates[].LaunchTemplateId' --output text); do aws ec2 delete-launch-template --launch-template-id "$g" > /dev/null; done
  # 노드가 사라진 뒤 남은 CNI의 네트워크 인터페이스
  for g in $(aws ec2 describe-network-interfaces --filters Name=tag:cluster.k8s.amazonaws.com/name,Values=$C Name=status,Values=available --query 'NetworkInterfaces[].NetworkInterfaceId' --output text); do aws ec2 delete-network-interface --network-interface-id "$g"; done
  [ -z "${ISSUER:-}" ] || aws iam delete-open-id-connect-provider --open-id-connect-provider-arn "arn:aws:iam::$ACCOUNT:oidc-provider/$ISSUER" 2>/dev/null || true
  aws iam remove-role-from-instance-profile --instance-profile-name re-28-tunnel --role-name re-28-tunnel 2>/dev/null || true
  aws iam delete-instance-profile --instance-profile-name re-28-tunnel 2>/dev/null || true
  for r in re-28-cluster re-28-node re-28-tunnel re-28-app-podid re-28-app-irsa; do
    for try in 1 2 3 4; do s=$(aws iam list-role-tags --role-name $r --query "Tags[?Key=='Project'].Value | [0]" --output text 2>&1) && break; [[ $s == *NoSuchEntity* ]] && break; sleep 5; done
    [[ $s == *NoSuchEntity* ]] && continue
    [ "$s" = $TAG ] || { echo "태그가 다르거나 조회하지 못해 남겨 둠: $r"; continue; }
    for p in $(aws iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $r --policy-arn "$p"; done
    for p in $(aws iam list-role-policies --role-name $r --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $r --policy-name "$p"; done
    aws iam delete-role --role-name $r
  done
  [ -z "${BUCKET:-}" ] || aws s3 rb "s3://$BUCKET" --force > /dev/null 2>&1 || true
  aws ecr delete-repository --repository-name re-28-pull --force > /dev/null 2>&1 || true
  for try in 1 2 3; do left=0; echo "-- 남은 개수"
    count "클러스터" aws eks list-clusters --query "length(clusters[?starts_with(@,'re-28')])"
    count "서버" aws ec2 describe-instances --filters Name=tag:Project,Values=$TAG Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down --query 'length(Reservations[])'
    count "볼륨" aws ec2 describe-volumes --filters Name=tag:Project,Values=$TAG --query 'length(Volumes)'
    count "시작 템플릿" aws ec2 describe-launch-templates --query "length(LaunchTemplates[?contains(LaunchTemplateName,'re-28')])"
    count "네트워크 인터페이스" aws ec2 describe-network-interfaces --filters "Name=tag:cluster.k8s.amazonaws.com/name,Values=$C" --query 'length(NetworkInterfaces)'
    count "클러스터가 쓰던 네트워크 인터페이스" aws ec2 describe-network-interfaces --filters "Name=description,Values=Amazon EKS $C" --query 'length(NetworkInterfaces)'
    count "보안 그룹" aws ec2 describe-security-groups --filters "Name=group-name,Values=*re-28*" --query 'length(SecurityGroups)'
    count "CloudFormation 스택" aws cloudformation describe-stacks --query "length(Stacks[?contains(StackName,'re-28')])"
    count "로그 그룹" aws logs describe-log-groups --query "length(logGroups[?contains(logGroupName,'re-28')])"
    count "역할" aws iam list-roles --query "length(Roles[?starts_with(RoleName,'re-28') || contains(RoleName,'eksctl-re-28')])"
    count "인스턴스 프로파일" aws iam list-instance-profiles --query "length(InstanceProfiles[?starts_with(InstanceProfileName,'re-28')])"
    count "OIDC 공급자" aws iam list-open-id-connect-providers --query "length(OpenIDConnectProviderList[?contains(Arn,'${ISSUER:-없음}')])"
    count "버킷" aws s3api list-buckets --query "length(Buckets[?starts_with(Name,'re-28')])"
    count "ECR 저장소" aws ecr describe-repositories --query "length(repositories[?starts_with(repositoryName,'re-28')])"
    [ $left = 1 ] || break; sleep 60
  done
  [ $left = 0 ] && rm -f "$ENV" "$KUBECONFIG" "$WORKDIR/eksctl.yaml"
  return $left
}

case "${1:-}" in up|survey|nodes|tunnel|options|down) "$@" ;; *) sed -n 2,7p "$0"; exit 2 ;; esac
