# AWS 양자내성 TLS 점검: 측정 자료

[본문](/aws-post-quantum-tls-alb/)의 숫자를 만든 스크립트와 결과입니다. 2026년 12월 22일 서울 리전에서 측정했습니다. 계정 ID, ARN, 리소스 ID, ALB DNS 이름, 버킷 이름, IP, 연결 추적 ID는 `<ACCOUNT_ID>`, `<ALB_DNS>`, `<PRIVATE_IP>` 같은 자리 표시로 바꿨습니다. 내부 IP가 들어 있는 원본 pcap과 CloudTrail 이벤트 전문은 올리지 않았습니다.

| 파일 | 내용 |
|---|---|
| `results/default-policy.txt` | 정책을 생략하고 만든 리스너의 `SslPolicy` (CLI, CDK) |
| `results/client-hello-alb.csv` | ALB에 붙은 클라이언트별 `supported_groups`, `key_share`, ClientHello 크기 |
| `results/connection-log-by-client.csv` | pcap의 출발지 포트와 connection log의 `client_port`를 맞춘 48건 |
| `results/connection-log-masked.txt` | 같은 48건의 connection log 원문 (IP와 ID를 가림) |
| `results/backend-nginx-log.txt` | HTTPS 타깃(nginx)에서 본 ALB의 제안 그룹과 협상 결과 |
| `results/client-hello-aws-endpoints.csv` | AWS CLI와 SDK가 S3, KMS에 보낸 ClientHello와 서버가 고른 그룹 |
| `results/cloudtrail-tlsdetails.jsonl` | 같은 호출 22건의 CloudTrail `tlsDetails` |
| `results/key-share-dissect.txt` | tshark로 풀어 본 ClientHello와 ServerHello의 key share |
| `results/go-and-al2023.txt` | Go 모듈 버전과 AL2023 암호화 정책 실험 |
| `results/handshake-time.txt` | 핸드셰이크 시간 200회씩 |
| `results/versions-and-ssh-kex.txt` | 배포판별 버전과 `ssh -G`의 키 교환 목록 |
| `results/acm-ml-dsa.txt` | ACM의 ML-DSA 인증서 요청과 가져오기 결과 |
| `results/public-endpoint-certs.txt` | 공개 엔드포인트의 협상 그룹과 인증서 서명 |
| `results/teardown-verify.txt` | 리소스 삭제 확인 |
| `iam/` | IAM 조건 키 정책. v1은 정책만 바꾸는 요청을 막지 못했고 v2가 최종 |
| `cdk/` | `sslPolicy`를 생략한 CDK 앱과 합성된 템플릿, 기능 플래그 유무 비교(`flag-on-off.txt`) |
| `scripts/` | 실습 환경 생성과 측정 스크립트 |
| `terminal/negotiate.txt` | 영상의 터미널 출력 |

클라이언트 이름의 `pq`는 PQ 정책 리스너(ALB A:443), `mixed`는 같은 ALB의 2016-08 리스너(8443), `classic`은 다른 ALB(ALB B)를 뜻합니다. ALB B의 리스너는 443이 2016-08이고, `cdk.classic`은 9443의 CDK 리스너, `b2021.classic`은 443을 `ELBSecurityPolicy-TLS13-1-2-Res-2021-06`으로 바꾼 뒤의 연결입니다. `go125`는 `go.mod`가 `go 1.23`, `go125mod125`는 `go 1.25`인 프로그램입니다. `openssl35-hrr`은 `X25519MLKEM768`을 지원 목록에만 넣고 key share는 x25519만 보내도록 설정한 클라이언트입니다. PQ 리스너는 HelloRetryRequest로 다시 요청해 X25519MLKEM768로 연결했습니다.

`scripts/provision.sh`는 기존 VPC를 이름 태그로 찾고, 내부 ALB와 보안 그룹 참조만 씁니다. 다른 계정에서는 `<ACCOUNT_ID>`, `<VPC_NAME>`, `<PRIVATE_SUBNET_NAME>`을 바꾸세요. 측정 스크립트에서는 `<ALB_DNS>`, `<LOG_BUCKET>`, `<DOCKER_NET>`도 바꿔야 합니다. 리스너, 타깃 등록, `/old` 경로 규칙, CDK 배포 명령은 이 스크립트에 들어 있지 않습니다. 기본 정책은 `aws elbv2 create-listener`에서 `--ssl-policy`를 빼고 만든 뒤 `describe-listeners`로 확인합니다. 측정이 끝나면 만든 리소스를 모두 지우고 조회 결과가 not found인지 확인하세요.
