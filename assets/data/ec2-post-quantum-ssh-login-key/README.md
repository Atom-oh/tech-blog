# EC2 양자내성 SSH 로그인 키: 재현 스크립트와 원자료

[본문](/ec2-post-quantum-ssh-login-key/)의 결과를 만든 스크립트와 측정값입니다. 2026년 12월 23일(UTC 기준 22일 밤~23일 새벽) 서울 리전에서 쟀습니다. 계정 ID, 리소스 ID, 내부 IP, 호스트 이름, 로컬 경로, 공개 키, 지문은 `<PRIVATE_IP>`, `<PUBLIC_KEY>` 같은 자리 표시로 바꿨습니다. EC2 실험의 개인 키는 클라이언트 인스턴스 안에서만 만들고 지웠습니다.

## 실행 순서

컨테이너만 쓰는 예행연습은 Docker가 있으면 됩니다. 개인 키는 지정한 작업 폴더에 생기니 끝나면 폴더를 지우세요.

```bash
scripts/local/run.sh ~/pqssh-local
scripts/local/policy-checks.sh policy-checks.txt   # 암호화 정책이 SSH 클라이언트와 서버에 주는 영향
```

EC2 실험은 이미 있는 VPC와 NAT가 연결된 사설 서브넷이 필요합니다. VPC, 퍼블릭 IP, 로드 밸런서는 만들지 않습니다. 한 번에 최대 8대의 t4g.small이 켜지고 전체는 약 30분 걸립니다. **실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAME=<사설 서브넷의 Name 태그> WORKDIR=~/pqssh-ec2
cd scripts
./1-up.sh                # 보안 그룹, 역할, 클라이언트, 실험용 키
./2-servers.sh           # 경로 1과 3, 서버 3대
./on.sh remote/inspect.sh firstboot al fc ub
./3-routes.sh            # 10.6p2 빌드, 경로 4와 2, 로그인 시험
./import_probe.sh <아무 ECDSA 공개 키> | tee "$WORKDIR/out/api-probe.txt"   # 두 API의 길이와 형식 경계
./4-fedora-and-logs.sh; ./5-bench.sh; ./6-switch.sh; ./7-hostkey-ami.sh; ./8-al2023-kex.sh
./9-teardown.sh          # Project=tech-blog-pqssh 태그가 붙은 것만 삭제하고 없어질 때까지 조회
```

이미지는 실행하는 시점의 최신 공식 AMI를 고르므로 버전이 달라질 수 있습니다. 이번에 쓴 이미지는 `measured/images.txt`에 있습니다. `WORKDIR`에는 계정 정보가 들어 있으니 공개하기 전에 가리세요: `ACCOUNT_ID=$EXPECTED_ACCOUNT python3 sanitize.py "$WORKDIR/out" <대상 폴더>`.

## 키 이름

`ed_`는 ED25519, `pq_`는 mldsa44-ed25519입니다. 뒤의 이름이 등록 경로입니다: `kp` 키 페어, `eic` EC2 Instance Connect, `ud` user data의 `ssh_authorized_keys`, `rc` user data의 `runcmd`, `dir` 직접 추가. 서버 이름은 `al` AL2023, `fc` Fedora 45, `ub` Ubuntu 27.04 개발판이고 뒤의 숫자는 AMI 복제본입니다.

## 결과 파일

| 파일 | 내용 |
|---|---|
| `summary.json` | 아래 원자료로 다시 계산한 로그인 표, 접속 시간, 크기 (`summarize.py`) |
| `route1-import.txt`, `route2-eic-api.txt`, `api-probe.txt` | API 응답 원문과 경계 시험 |
| `routes-login.jsonl`, `route2-eic-login-*.jsonl`, `fedora-allow-login.jsonl` | 로그인 시도별 결과와 클라이언트 로그 |
| `firstboot-*.txt`, `clone-*.txt`, `hostkey-*.txt`, `clone-login-*.jsonl` | 첫 부팅과 AMI 복제본의 키 상태, 클라이언트가 본 호스트 키 |
| `server-log-*.txt`, `eic-helper-*.txt`, `fedora-eic-selinux.txt`, `fedora-allow-fc.txt` | 거부 이유와 서버 설정 |
| `bench.jsonl` | 키와 서명 크기, 접속 시간 표본 120개 |
| `switch.txt`, `al2023-kex.txt`, `build-al.txt`, `teardown.txt` | 전환 순서, 키 교환 전후, 빌드 검증, 삭제 확인 |
| `local-*` | 컨테이너 결과. `local-policy-checks.txt`는 `policy-checks.sh`의 출력. `local-sshd.txt`는 서버 로그에서 사용자 키 판정 줄만 모은 것이고, `local-fedora-policy.txt`는 Fedora 45의 클라이언트 목록과 호스트 키 제시 여부. `pqold`는 OpenSSH 10.5p1로 만든 실험판 키 |

`route2-eic-login-pq_eic.jsonl`의 실패는 API가 키를 거부한 뒤의 결과라 당연한 실패입니다. Fedora 45의 `ed_eic` 실패는 SELinux가 도우미의 `ssh-keygen` 실행을 막은 것으로, `fedora-eic-selinux.txt`에 근거가 있습니다. AL2023의 ed25519 호스트 키 파일은 그룹 읽기 권한(0640)이라 직접 빌드한 sshd가 읽기를 거부합니다. 그래서 2222번 포트의 sshd는 전용 ed25519 호스트 키를 따로 씁니다. 이 키는 cloud-init이 지우지 않으므로 AMI 복제본끼리 같은 키를 나눠 갖습니다. 실험 밖에서는 AMI를 만들기 전에 지우세요.

`eic-helper-*.txt`와 `fedora-eic-selinux.txt`는 실험 중 서버에서 따로 실행한 조회 명령의 출력이라, 이 명령을 담은 스크립트는 없습니다. `9-teardown.sh`는 측정 뒤에 고쳤습니다. 처음에는 키 페어와 IAM 역할을 이름으로 지웠고, 지금은 태그를 확인합니다. 고친 판은 가짜 `aws` 명령으로만 시험했습니다.

그림은 `python3 scripts/render.py measured <출력 폴더>`로 다시 만듭니다.
