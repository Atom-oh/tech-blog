export AWS=<WORKDIR>
export AWS_REGION=ap-northeast-2 AWS_DEFAULT_REGION=ap-northeast-2
export ACCT=<ACCOUNT_ID>
export CLUSTER=ep06-wid
export PROJECT=tech-blog-reinvent-ep06
export SUBNETS="<subnet-ID> <subnet-ID>"   # private subnets of the existing VPC (2 AZs)
export BUCKET=ep06-wid-data-$ACCT
export TRAIL_BUCKET=ep06-wid-trail-$ACCT
export NS=ep06
export ROLE=ep06-wid-pod-role
export KUBECONFIG=<WORKDIR>
mkpod(){ # name ns sa
  sed -e "s/__NAME__/$1/" -e "s/__NS__/$2/" -e "s/__SA__/$3/" -e "s/__BUCKET__/$BUCKET/" manifests/pod.tmpl.yaml | kubectl apply -f - >/dev/null; }
