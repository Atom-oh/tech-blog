cd /opt/lab/b; R=public.ecr.aws/docker/library
tail -3 /opt/lab/b/java-new/log; pkill tcpdump; sleep 1
docker network create --subnet <DOCKER_NET>.0/24 -o com.docker.network.bridge.name=lab0 lab >/dev/null 2>&1
IF=$(ip route show default | awk '{print $5}' | head -1)
tcpdump -i any -s0 -U -w /opt/lab/out/aws.pcap "tcp port 443 and (net <DOCKER_NET>.0/24 or host $(hostname -I | awk '{print $1}'))" 2>/dev/null & TD=$!; sleep 1
echo start $(date -u +%FT%TZ)
cat > p.py <<'P'
import boto3,ssl,os
from botocore.config import Config
c=Config(user_agent_extra=os.environ['L'],region_name='ap-northeast-2')
boto3.client('s3',config=c).list_buckets(); boto3.client('kms',config=c).list_keys(Limit=1)
print('boto3',boto3.__version__,ssl.OPENSSL_VERSION)
P
r(){ ip=$1; l=$2; shift 2; o=$(docker run --rm --network lab --ip <DOCKER_NET>.$ip -e L=$l -e AWS_REGION=ap-northeast-2 -e AWS_SDK_UA_APP_ID=$l -v $PWD:/b "$@" 2>&1 | tail -2 | tr '\n' ' ' | cut -c1-300); echo "<DOCKER_NET>.$ip $l :: $o"; }
CLI='aws --version; aws s3api list-buckets --query "length(Buckets)" >/dev/null && aws kms list-keys --max-items 1 --query "length(Keys)" >/dev/null && echo done'
r 11 lab-cli215 --entrypoint bash public.ecr.aws/aws-cli/aws-cli:2.15.0 -c "$CLI" &
r 12 lab-clilatest --entrypoint bash public.ecr.aws/aws-cli/aws-cli:latest -c "$CLI" &
r 13 lab-boto-ossl30 py-old python /b/p.py &
r 14 lab-boto-ossl35 py-new python /b/p.py &
wait %3 %4 %5 %6 2>/dev/null
J="java -cp /b/java-new/target/classes:/b/java-new/lib/* L"; JO="java -cp /b/java-old/target/classes:/b/java-old/lib/* L"
r 21 lab-j21-crt $R/maven:3-eclipse-temurin-21 $J crt j21-crt &
r 22 lab-j21-crtfalse $R/maven:3-eclipse-temurin-21 $J crt-false j21-crtfalse &
r 23 lab-j21-apache $R/maven:3-eclipse-temurin-21 $J apache j21-apache &
wait $(jobs -p | grep -v "^$TD$")
r 24 lab-j27-apache $R/eclipse-temurin:27-jdk $J apache j27-apache &
r 25 lab-j21-old-crt $R/maven:3-eclipse-temurin-21 $JO crt j21-old-crt &
r 26 lab-j21-old-crttrue $R/maven:3-eclipse-temurin-21 $JO crt-true j21-old-crttrue &
wait $(jobs -p | grep -v "^$TD$")
export AWS_REGION=ap-northeast-2 AWS_SDK_UA_APP_ID=lab-al2023-default; echo "host $(aws --version) :: $(bash -c "$CLI" | tail -1)"
echo end $(date -u +%FT%TZ); sleep 1; kill $TD; wait $TD 2>/dev/null; ls -l /opt/lab/out/aws.pcap
