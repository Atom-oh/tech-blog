#!/usr/bin/env bash
# Launch servers by name. The first letter picks the image: A, C, R = AL2023 / B, S = Bottlerocket / E = EKS AL2023 image / G = the AMI baked from A1.
# R (AL2023) and S (Bottlerocket) are the replacements: same image, same user data, new disk.
. "$(dirname "$0")/env.sh"; K=${K8S:-1.35}
ssm(){ aws ssm get-parameter --name "$1" --query Parameter.Value --output text; }
[ -n "${AMI_AL:-}" ] || { put AMI_AL "$(ssm /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64)"; put AMI_BR "$(ssm /aws/service/bottlerocket/aws-k8s-$K/arm64/latest/image_id)"; put AMI_EKS "$(ssm /aws/service/eks/optimized-ami/$K/amazon-linux-2023/arm64/standard/recommended/image_id)"
  aws ec2 describe-images --image-ids "$AMI_AL" "$AMI_BR" "$AMI_EKS" --query 'Images[].[Name,CreationDate]' --output text | tee "$OUT/amis.txt"; }
for s in "$@"; do
  case $s in A*|C*|R*) ami=$AMI_AL ud=al2023.yaml;; B*|S*) ami=$AMI_BR ud=bottlerocket.toml;; E*) ami=$AMI_EKS ud=eks-al2023.yaml;; G*) ami=$AMI_BAKED ud=al2023.yaml;; esac
  put "$s" "$(aws ec2 run-instances --image-id "$ami" --instance-type t4g.small --subnet-id "$SUBNET" --security-group-ids "$SG" --no-associate-public-ip-address --iam-instance-profile Name=$P-ec2 \
    --metadata-options HttpTokens=required,HttpPutResponseHopLimit=2 --user-data "file://$HERE/user-data/$ud" --tag-specifications "ResourceType=instance,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-$s}]" "ResourceType=volume,Tags=[{Key=Project,Value=$TAG}]" --query 'Instances[0].InstanceId' --output text)"
done
for s in "$@"; do { online "${!s}"; echo "$(now) $s online" | tee -a "$OUT/online.txt"; } & done; wait
