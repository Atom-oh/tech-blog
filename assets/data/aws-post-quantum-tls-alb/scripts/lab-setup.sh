set -e
dnf install -y docker tcpdump >/dev/null 2>&1; systemctl start docker
mkdir -p /opt/lab && cd /opt/lab
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 30 -subj /CN=target.internal 2>/dev/null; chmod 644 key.pem
cat > nginx.conf <<'N'
events {}
http {
  log_format t '$time_iso8601 host=$hostname uri=$request_uri ua="$http_user_agent" proto=$ssl_protocol cipher=$ssl_cipher curve=$ssl_curve curves=$ssl_curves';
  access_log /dev/stdout t;
  server { listen 8443 ssl; ssl_certificate /c/cert.pem; ssl_certificate_key /c/key.pem; ssl_protocols TLSv1.2 TLSv1.3;
    location / { default_type text/plain; return 200 "backend=$ssl_protocol $ssl_curve\n"; } }
}
N
R=public.ecr.aws/docker/library
printf '%s\n' $R/debian:12 $R/debian:13 $R/nginx:1.29-trixie $R/nginx:1.28-bookworm $R/node:22.10-slim $R/node:24-slim $R/golang:1.23-alpine $R/golang:1.25-alpine $R/python:3.13-slim-bookworm $R/python:3.13-slim-trixie public.ecr.aws/aws-cli/aws-cli:2.15.0 public.ecr.aws/aws-cli/aws-cli:latest $R/maven:3-eclipse-temurin-21 $R/ubuntu:24.04 $R/alpine:3.22 | xargs -P 5 -I{} sh -c 'docker pull -q {} >/dev/null 2>&1 && echo ok {} || echo FAIL {}'
docker run -d --name new -p 10443:8443 -v /opt/lab:/c -v /opt/lab/nginx.conf:/etc/nginx/nginx.conf:ro $R/nginx:1.29-trixie >/dev/null
docker run -d --name old -p 11443:8443 -v /opt/lab:/c -v /opt/lab/nginx.conf:/etc/nginx/nginx.conf:ro $R/nginx:1.28-bookworm >/dev/null
for n in new old; do docker exec $n nginx -V 2>&1 | grep -E 'version|OpenSSL'; done
uname -r; cat /etc/os-release | grep PRETTY; openssl version; update-crypto-policies --show; grep -i groups /etc/crypto-policies/back-ends/opensslcnf.config
