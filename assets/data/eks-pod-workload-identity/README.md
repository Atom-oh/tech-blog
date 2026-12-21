# Pod 단위 워크로드 ID: 측정 자료

[본문](/eks-pod-workload-identity/)의 숫자를 만든 스크립트, 매니페스트, 정책, 원본 결과입니다. 측정은 2026년 12월 21일 UTC 05시 20분~06시 46분에 서울 리전(ap-northeast-2)에서 했고, X.509용 Private CA만 us-east-1에 primary를 만들어 서울로 복제했습니다. 계정 ID는 `<ACCOUNT_ID>`, provider의 issuer 호스트 앞부분은 `<PROVIDER_ID>`, IAM 리소스 ID는 `<ROLE_ID>`·`<PROVIDER_RESOURCE_ID>`·`<TEMPLATE_RESOURCE_ID>`, 임시 액세스 키 ID는 `<ACCESS_KEY_ID>`, CA ID는 `<CA_ID>`, 인스턴스·VPC·서브넷·보안 그룹·시작 템플릿 ID는 `<INSTANCE_ID>`·`<vpc-ID>` 같은 자리 표시로 바꿨습니다. 사설 IP는 `<PRIVATE_IP>`, 작업 PC IP는 `<WORKSTATION_IP>`, 로컬 작업 폴더 경로는 `<WORKDIR>`, 클러스터 엔드포인트는 `<CLUSTER_ENDPOINT>`입니다. JWT 원문은 어디에도 남기지 않았습니다(남은 자리는 `<JWT_REDACTED>`).

| 폴더 | 내용 |
|---|---|
| `scripts/` | 작업 PC에서 돌린 스크립트. `env.sh`(변수, Pod 만들기 함수), `revoke.py`(측정 E: 방법 하나를 N회, 떠 있는 Pod의 폴러 두 개와 새 Pod 확인), `trail_latency.py`(측정 B), `verify_jwt.py`(측정 D: 공개 JWKS로 검증), `teardown.sh`(정리 순서와 not found 확인), 그림 생성기 `render_flow.py`·`render_access.py`·`render_revoke.py`, 민감 값 가리기 `sanitize.py` |
| `scripts/pod/` | Pod 안에서 돈 스크립트. `probe.sh`(S3 목록 한 번 → JSON 한 줄), `poll.sh`(fresh/cached 폴러), `newpod.sh`(새 Pod가 받은 것: 세션 토큰 길이, 호출자 ARN, JWT `sub`, 소켓, S3), `credpeek.sh`(자격 증명 응답의 모양만), `jwtpeek.sh`(JWT 헤더·클레임만), `socketjwt.sh`(SPIFFE Workload API로 JWT 두 번), `x509pod.sh`(X.509 두 경로). 이미지에 `tar`가 없어 `pushall.sh`가 `kubectl exec -i … cat >`로 넣습니다 |
| `manifests/` | 네임스페이스·서비스 계정(`00-ns.yaml`)과 탐침 Pod 틀(`pod.tmpl.yaml`, `public.ecr.aws/aws-cli/aws-cli:2.44.5`) |
| `policies/` | Pod 역할 정책과 신뢰 정책, 노드 시작 템플릿, 버킷 정책 다섯 가지(`bp-*.json`), attestation 정책 두 가지(`attest-pod.json`, 회수용 `attest-deny.json`), trail 버킷 정책과 이벤트 선택기, CA 설정 |
| `results/` | 측정별 원본. 대조군 `A0-control.jsonl`, A `A-research-only.jsonl`, P·S `P-per-pod-*.jsonl`·`S-session-tag.jsonl`, B `B-cloudtrail-latency.jsonl`(이벤트 원문 포함)·`B-assumerole-event.json`, C `C-ns-wildcard.jsonl`, D `D-*.json(l)`, E `E1`~`E4`(회차 요약)와 `-raw.jsonl`(폴러 호출 하나하나), X.509 `H-*`, 자격 증명과 Pod 스펙 모양 `cred-shape-*.txt`·`pod-spec-*` |
| `node/` | 노드 쪽 관찰. 에이전트 DaemonSet(`pia-ds.yaml`), CSIDriver(`spiffe-csidriver.yaml`), 애드온 설정 스키마(`pia-config-schema.json`), 에이전트 로그(`agent-logs.txt`는 측정 초반, `agent-logs-x509.txt`는 측정 E·X.509 직후 15분, `agent-x509-excerpt.txt`는 X.509 발급 줄), CSI 드라이버 로그 |

`E*-raw.jsonl`의 한 줄은 폴러의 호출 한 번입니다. `label`은 `E-<방법>-<회차>`, `mode`는 `fresh`(매번 새 CLI 프로세스)나 `cached`(시작할 때 받은 자격 증명을 환경 변수로 재사용), `result`는 `ok`·`denied`·`cred_error`·`error`입니다. 회차 요약의 `*_after_s`는 동작 API가 돌아온 시각을 0으로 잰 초입니다. `E3`의 새 Pod `s3` 값이 `denied`인 것은 회수 때문이 아니라 그 Pod 이름이 버킷 정책의 허용 목록(`bp-allow3.json`)에 없기 때문입니다. `E3`·`E4` 1~2회차 도중에 `newpod.sh`에 S3 확인을 넣어서, 그 앞의 새 Pod에는 `s3` 값이 없습니다.

## 다시 돌려 볼 때

- AWS CLI는 2.44.5 이상이 필요합니다. 이전 버전에는 `iam create-workload-identity-provider`, `sts get-web-identity-token --token-type JWT_SVID`, `sts get-certificate`가 없습니다. Pod 이미지도 같은 버전을 씁니다.
- EKS Pod Identity Agent 애드온은 `v1.5.0-eksbuild.3` 이상이어야 하고, 애드온 설정에 `{"workloadIdentity":{"enabled":true}}`를 넣어야 CSI 드라이버가 함께 배포됩니다. association을 먼저 켜면 그 서비스 계정의 새 Pod가 `ContainerCreating`에서 멈춥니다.
- 노드 역할에 `sts:GetTrustBundles`를 더해야 합니다(`policies/node-role-inline.json`). 스크립트는 `scripts/`, `scripts/pod/`, `policies/`, `manifests/`의 파일을 작업 폴더 하나에 모아 두고 그 안에서 돌렸습니다(정책 파일을 상대 경로로 읽습니다).
- `scripts/env.sh`의 `<ACCOUNT_ID>`, 서브넷, 버킷 이름을 바꾼 뒤 `source scripts/env.sh`로 시작합니다. Pod 스크립트는 `scripts/pod/pushall.sh <pod> <ns>`로 넣습니다.
- 회수 측정은 `SA=worker RUNPOD=worker-a TPLNAME=ep06-eks-pod python3 scripts/revoke.py attestation 5 150 out.jsonl`처럼 돌립니다. `bucket-deny`는 창 60초로 쟀습니다.
- X.509를 재려면 service-affiliated CA를 us-east-1에 만들고 워크로드 리전으로 복제한 뒤 provider에 X.509 outbound signer를 붙입니다. 서명 시작까지 최소 1시간을 기다려야 하고, CA는 만든 순간부터 월 요금이 붙습니다.
- 다 쓴 뒤에는 `scripts/teardown.sh`의 단계를 `k8s → cluster → trail → signer → iam_wid → ca → roles → verify` 순서로 돌리고, `verify`의 모든 줄이 `NOT_FOUND`(CA는 `DELETED`)인지 확인합니다. X.509 signer는 disable하면 `INACTIVE`가 아니라 `VALIDATING`이 되고, 그 상태에서 지울 수 있습니다. 이번 정리 기록은 `results/teardown.jsonl`과 `results/teardown-verify.jsonl`에 있습니다.
