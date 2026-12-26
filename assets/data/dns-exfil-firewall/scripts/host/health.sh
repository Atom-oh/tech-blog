# Names that must keep resolving, plus any names given as arguments (CHECK_ALSO: names specific to your environment). Prints name and response code only.
for n in example.com aws.amazon.com www.kernel.org ssm.ap-northeast-2.amazonaws.com sts.ap-northeast-2.amazonaws.com s3.ap-northeast-2.amazonaws.com "$@"; do
  echo "$n $(dig +tries=1 +time=3 A "$n" | sed -n 's/.*status: \([A-Z]*\).*/\1/p') answers=$(dig +short +tries=1 +time=3 A "$n" | grep -c '^[0-9]')"; done
