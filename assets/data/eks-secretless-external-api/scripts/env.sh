export AWS=${AWS:-aws}          # AWS CLI 2.44.5+
export AWS_REGION=ap-northeast-2 AWS_DEFAULT_REGION=ap-northeast-2 AWS_PAGER=""
export ACCT=$($AWS sts get-caller-identity --query Account --output text)
export CLUSTER=ep07-jwt PROJECT=tech-blog-reinvent-ep07 VPC_NAME="<VPC_NAME>"
export PROV=arn:aws:iam::$ACCT:workload-identity-provider/ep07-jwt
export TD=ep07.lab.internal AUD=https://partner-api.ep07.example
export KUBECONFIG=$PWD/kubeconfig
# SA -> one role + one template each, so one revocation never touches another group
export GROUPS_="main:a role:b tpl:a assoc:a attest:a"   # template = SA name
export GUEST="guest:a:main rep:a:rep denyrep:c:main"         # guest: valid identity the API does not allow; rep, denyrep: repeated revocations
