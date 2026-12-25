# 보안 패치 뒤에도 그대로인 실행 중 커널: 스크립트와 원자료

[본문](/running-kernel-after-patch/)의 숫자와 출력을 만든 스크립트, 매니페스트, 원자료입니다. 2026년 12월 24일 서울 리전(ap-northeast-2)에서 쟀습니다. 계정 ID, 인스턴스와 네트워크의 리소스 ID, 내부 IP, 노드 이름은 `<ACCOUNT_ID>`, `<INSTANCE-1>`, `<NODE-1>` 같은 자리 표시로 바꿨습니다. 같은 번호는 같은 대상입니다. `boot_id`는 부팅마다 새로 생기는 무작위 값이고 서버가 모두 삭제돼서 그대로 두었습니다.

공격 코드나 개념 증명은 쓰지 않았습니다. 판정은 공지, 패키지 버전, 변경 기록, 실행 상태로만 합니다.

## 내 서버만 확인하려면

```bash
sudo python3 -I scripts/kernel-check.py CVE-2026-145930          # 사람이 읽는 출력
sudo python3 -I scripts/kernel-check.py CVE-2026-145930 --json   # 여러 서버를 모을 때
```

Amazon Linux 2023 전용입니다. 종료 코드는 수정됨 0, 재부팅 필요 10, 업데이트 필요 20, 판단 불가 30입니다. 패키지와 설정은 바꾸지 않습니다. `dnf`와 `rpm`이 스스로 남기는 캐시와 로그만 생깁니다. `-I`는 같은 폴더에 놓인 다른 파이썬 파일을 root로 불러오지 않게 합니다. EKS에서는 Pod가 아니라 노드에서 실행해야 합니다.

## 실험을 다시 하려면

이미 있는 VPC와 NAT가 연결된 사설 서브넷 두 개, AWS CLI, Session Manager 플러그인, `kubectl`이 필요합니다. VPC, 퍼블릭 IP, 로드 밸런서는 만들지 않습니다. 수정 전 커널로 도는 서버가 잠시 생기니 **비밀 값이나 다른 작업물을 두지 마세요. 실패해도 마지막 정리는 꼭 실행하세요.**

```bash
export EXPECTED_ACCOUNT=<계정 ID> VPC_NAME=<VPC의 Name 태그> SUBNET_NAMES="<사설 서브넷 1> <사설 서브넷 2>" WORKDIR=~/kernelpatch
cd scripts
./ec2-1-up.sh                 # 보안 그룹, 역할, 탐침 서버 1대
./ec2-2-run.sh ab 5           # A와 B: 5대, 약 11분
./ec2-2-run.sh c1 5           # C: 같은 AMI에서 라이브 패치, 약 6분
./ec2-2-run.sh c2 5           # C의 원리: 이전 AMI에서 다른 CVE의 라이브 패치, 약 6분
./eks-1-up.sh                 # 사설 전용 EKS 1.35와 고정 노드 1대, 약 10분
./eks-tunnel.sh               # 다른 터미널에서 계속 켜 두기
./eks-2-run.sh 1              # E와 D: 노드 그룹 하나를 만들고 바꾸고 지움. 본문은 1, 2, 3으로 세 번. 한 번에 약 18분
python3 summarize.py "$WORKDIR/out" > summary.json
./teardown.sh                 # Project=tech-blog-kernelpatch 태그가 붙은 것만 지우고 없어질 때까지 조회
```

한 번씩만 확인한 결과는 서버나 노드가 켜져 있을 때 따로 얻었습니다. 같은 확인을 하는 명령은 아래와 같습니다. `env.sh`는 오류가 나면 셸을 끝내니 `bash`를 새로 열고 실행하세요.

```bash
bash; . ./env.sh; export KUBECONFIG=$WORKDIR/kubeconfig
id=$(./launch.sh advisory "$OLD_AMI_NAME" "$SSG"); online "$id"; on "$id" host/advisory-only.sh   # advisory-only.txt
on <교체 전 노드의 인스턴스 ID> host/eks-node-dnf.sh                                              # eks-node-dnf.txt
kubectl run al2023 --rm -i --restart=Never --image=public.ecr.aws/amazonlinux/amazonlinux:2023 -- python3 - $CVE < kernel-check.py   # check-in-al2023-container.txt. 판단 불가라 종료 코드 30
```

노드 그룹이 사라진 직후에는 EKS가 `ResourceInUseException`으로 클러스터 삭제를 잠시 거절할 수 있습니다. `teardown.sh`는 받아들일 때까지 다시 시도하고, 끝까지 남은 것이 있으면 `REMAINING`이나 `STILL PRESENT`를 적고 실패로 끝납니다. 그때는 잠시 뒤 다시 실행하세요.

`WORKDIR`에는 계정 정보가 들어 있으니 공개하기 전에 가리세요: `ACCOUNT_ID=$EXPECTED_ACCOUNT python3 sanitize.py "$WORKDIR/out" <대상 폴더>`. 라이브 패치 저장소에 이 CVE의 공지가 있는지는 `python3 scripts/livepatch-feed.py CVE-2026-145930`으로 어디서든 조회할 수 있습니다.

## 측정 방법

- **A와 B는 같은 서버 5대에서 이어서** 쟀습니다. 업데이트 직후의 상태가 A이고, 그 서버를 재부팅한 것이 B입니다. 업데이트 시간은 `dnf upgrade` 명령의 시간이고, 재부팅 시간은 재부팅 요청부터 새 커널이 보낸 첫 HTTP 응답까지입니다. 둘 사이에 상태를 기록하느라 쓴 약 10초는 뺐습니다. B의 합계는 서버마다 두 시간을 더한 뒤 구한 중앙값입니다. 재부팅 요청에는 2초의 예약 시간이 들어 있습니다.
- **EC2의 중단 시간**은 옛 부팅의 마지막 응답부터 새 부팅의 첫 응답까지입니다. 같은 서브넷의 탐침 서버가 0.1초마다 새 연결로 요청했고, 0.5초 안에 답이 없으면 실패로 셌습니다.
- **EKS의 부하**는 교체하지 않는 노드에서 앱마다 초당 20개씩 새 연결로 보냈습니다. 제한 시간은 1초입니다. `web`은 복제본 2개와 PodDisruptionBudget(`minAvailable: 1`), `single`은 복제본 1개에 PDB가 없습니다. 둘 다 `preStop` 5초, 1초 간격의 readiness probe를 씁니다. 중단 시간은 이어진 실패의 길이에 요청 간격 0.05초를 더하고, 그런 구간이 여럿이면 모두 합한 값입니다. `single`은 세 번 모두 옮겨 가는 동안 약 1.4초가 끊겼고, 두 번째와 세 번째는 그 뒤 70~100초쯤에 요청 한 개가 따로 실패했습니다.
- **노드 상태**는 3초 간격으로 조회했으므로 그만큼의 오차가 있습니다.

## 원자료를 읽을 때

- `eks-*/node-*.txt`의 판정 뒤에 적힌 `exit=0`은 판정 스크립트의 종료 코드가 아니라 뒤에 붙인 `tail`의 종료 코드입니다. 판정은 `판정:` 줄이나 JSON의 `verdict`를 보세요. `scripts/host/node.sh`는 측정한 뒤에 고쳤습니다.
- `kernel-check.py`는 측정 중과 측정 뒤에 고쳤습니다. 그래서 어느 서버의 기록인지에 따라 스크립트의 버전이 다릅니다.
  - **A, B, C의 EC2 서버와 첫 번째 EKS 교체의 노드**(`ab-*`, `c1-*`, `c2-*`, `eks-1/`): 안내 문구를 다듬기 전의 출력입니다. 측정 중에는 문구만 바꿨고 판정 규칙은 그대로였습니다.
  - **두 번째와 세 번째 EKS 교체의 노드**(`eks-2/`, `eks-3/`): 안내 문구를 다듬은 뒤의 출력입니다.
  - **측정이 끝난 뒤 따로 켠 EC2 서버 한 대**(`server-check.txt`): 시작 AMI는 라이브 패치가 있는 2023.12.20261029입니다. A, B, C를 잰 서버가 아닙니다. 아래의 보완 두 가지를 여기서 확인했습니다.
    - "수정됨"일 때 다음 부팅의 커널도 확인해 알립니다.
    - 라이브 패치는 메모리에 걸린 모듈과 디스크의 파일이 같은 빌드일 때만 "수정됨"으로 답하고, 확인하지 못하면 "판단 불가"로 답합니다.
  - **서버가 아닌 컨테이너**(`container-check.txt`): 위 서버에서 확인한 뒤에 고친 것을 실제 패키지를 넣어 확인했습니다. 커널 공지에 함께 적힌 빈 라이브 패치 패키지를 수정으로 세지 않습니다. "판단 불가"가 나온 실행은 없습니다.
  - **원자료에 실행 출력이 없는 것**: 아래 안내는 `tests/test_kernel_check.py`의 가짜 명령으로 시험했습니다.
    - 공지를 찾지 못했을 때의 안내. 측정이 끝난 뒤에 더했습니다. `dnf` 캐시가 오래됐을 수 있다는 한 줄은 2026년 12월 25일에 더해서 `container-check.txt`를 만든 스크립트에는 없습니다.
    - 라이브 패치를 확인하지 못했을 때 재부팅을 권하는 안내.
  - "빈 패키지"라는 문구는 나중에 넣어서 `server-check.txt`에만 있습니다. `c1-*`에는 같은 패키지가 "설치됨, 그러나 이 CVE를 고친다는 공지는 없음"으로 나옵니다.
- 긴 출력은 끝의 60줄만 저장했습니다. 공지가 많은 이전 AMI(`c2`)는 `updateinfo_latest`가 잘려 있어 `summary.json`에 `null`로 적었습니다.
- `eks-*/state-*.txt`의 AMI ID는 AWS가 공개한 EKS AMI라서 가리지 않았습니다.

## 원자료

| 파일 | 내용 |
|---|---|
| `measured/summary.json` | 본문의 숫자. `summarize.py`가 아래 원자료로 계산 |
| `measured/ab-1.jsonl` ~ `ab-5.jsonl` | A와 B. 단계마다 실행한 명령과 출력, 판정 결과 |
| `measured/c1-*.jsonl`, `c2-*.jsonl` | 라이브 패치. `c1`은 같은 시작 AMI, `c2`는 이전 AMI와 **다른 CVE**(CVE-2026-98432) |
| `measured/*-probe.jsonl` | 탐침 서버의 기록. 같은 결과가 이어진 구간이 한 줄. 끝부분의 실패는 실험이 끝나 서버를 지운 뒤의 것 |
| `measured/advisory-only.txt` | `--advisory`로 커널만 올린 서버의 도구별 답(1대) |
| `measured/livepatch-feed.txt` | 라이브 패치 저장소 조회 결과와 시각 |
| `measured/eks-*/` | 교체 한 번마다의 노드와 Pod의 상태(`state-*`), 노드 안의 판정(`node-*`), 3초 간격 상태(`watch.jsonl`), 부하(`load.jsonl`), 사건 시각(`events.jsonl`) |
| `measured/check-in-*.txt` | 컨테이너 안에서 실행한 판정 스크립트 |
| `measured/eks-node-dnf.txt` | EKS 노드에서 저장소 버전을 지정해도 커널이 올라가지 않는지 확인(설치하지 않는 모의 실행) |
| `measured/eks-ami-recommended.txt` | GitHub의 Latest 표시와 서울 리전 SSM의 EKS AMI 권장값, 조회 시각 |
| `measured/server-check.txt` | 보완한 판정 스크립트를 서버 한 대의 여섯 상태에서 실행한 결과 |
| `measured/container-check.txt` | 처음 공개한 판정 스크립트를 컨테이너에서 실행한 결과. 패키지와 공지는 실제이고 `uname`과 `/sys`는 흉내 낸 것 |
| `measured/repo-packages.txt` | 공개 저장소에서 조회한 빈 라이브 패치 패키지의 설명과 파일 목록, 라이브 패치 패키지의 설치 스크립트, 6.18 계열 변경 기록의 수정 여부, 변경 기록에 CVE 번호가 없다는 확인, 저장소에 닿지 못할 때 `dnf`의 답(설치하지 않고 조회만) |
| `measured/teardown.txt` | 삭제와 조회 결과 |

그림은 `python3 scripts/render.py measured/summary.json <출력 폴더>`로 다시 만듭니다. `tests/test_kernel_check.py`는 가짜 명령으로 판정 스크립트를, `tests/test_kernelpatch_teardown.py`는 삭제 스크립트를 시험합니다.
