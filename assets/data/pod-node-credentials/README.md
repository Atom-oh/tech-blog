# 파드가 닿는 노드의 자격 증명: 스크립트와 원자료

[본문](/pod-node-credentials/)의 숫자와 출력을 만든 스크립트와 원자료입니다. 2026년 12월 26일 서울 리전(ap-northeast-2)의 시험용 EKS 1.37 클러스터에서 쟀습니다. 버킷에는 가짜 데이터만 넣었습니다. **자격 증명 값은 어디에도 적지 않았습니다.** 탐침은 역할 이름, 발급과 만료 시각, 성공 여부만 출력합니다.

## 내 클러스터 점검하기

읽기만 합니다. AWS CLI v2와 Python 3.9 이상이 필요합니다.

```bash
cd scripts
python3 check-imds.py <클러스터 이름>              # 노드와 시작 템플릿의 메타데이터 설정
python3 check-imds.py <클러스터 이름> --kubectl    # hostNetwork 파드와 네트워크 정책 기능까지
```

## 다시 측정하기

약 5달러가 듭니다. 이미 있는 VPC의 사설 서브넷 두 개(NAT 경로 필요)가 있어야 합니다. VPC, 공인 IP, 로드 밸런서, 인터넷에 여는 인바운드 규칙은 만들지 않습니다. API 엔드포인트는 사설 전용이고, Session Manager로 통로를 엽니다. eksctl, kubectl, docker, Session Manager 플러그인이 필요합니다.

```bash
export VPC_NAME=<VPC 이름> SUBNET_NAMES="<서브넷 이름> <서브넷 이름>" WORKDIR=<이름과 결과를 둘 폴더>
./lab.sh up
./lab.sh tunnel          # 다른 셸에서 계속 켜 둔다
./lab.sh survey          # 만든 방법마다 다른 기본값
./lab.sh nodes 6
python3 measure.py apps
python3 measure.py matrix && python3 measure.py neighbor
python3 measure.py policy && python3 measure.py leaked && python3 measure.py gap
python3 measure.py cut 10 150 150           # 약 50분. 시험용 노드 역할의 세션을 열 번 끊었다 되돌린다
python3 measure.py cut 3 720 600 cut-long   # 약 70분. 12분씩 유지해 S3의 꼬리를 본다
kubectl delete daemonset --all -n shop; kubectl delete daemonset --all -n other
python3 measure.py impact 7.5 # 최대 7.5시간. own-image는 시험용 ECR 저장소에 re-28-pull:1 이미지를 먼저 넣어 둔다
python3 summarize.py $WORKDIR/raw > summary.json && python3 render.py summary.json <그림 폴더>
./lab.sh down            # Project=re-28 태그가 있는 것만 지우고, 없어졌는지 다시 조회한다
```

`cut`과 `impact`는 **노드 역할의 권한을 정말로 끊습니다.** 시험용이 아닌 클러스터에서 실행하지 마세요.

`tail.jsonl`은 `impact`가 정책을 붙이기 직전에 `measure.py`의 `watcher("tail", ..., .5, 3000)`를 손으로 불러 만들었습니다. 본문 명령의 확인(`article-commands.txt`)도 손으로 실행했습니다.

## 파일

큰 원자료(`cut*`, `tail`, `long`)는 `.jsonl.gz`로 압축했습니다. `summarize.py measured`가 그대로 읽습니다. 계정 ID, 인스턴스 ID, 내부 IP는 가렸고, 원자료의 `n1`~`n7`은 시험 노드의 별칭입니다.

| 파일 | 내용 |
|---|---|
| `plan.md` | 측정 전에 고정한 조건과 예상, 측정한 뒤에 적은 것 |
| `scripts/check-imds.py` | 점검 스크립트(테스트는 저장소의 `tests/test_check_imds.py`) |
| `scripts/lab.sh` | 시험용 클러스터를 만들고 지움 |
| `scripts/probe.py`, `scripts/measure.py` | 파드 안에서 도는 탐침과 실험 순서 |
| `scripts/revoke.sh`, `cloudtrail.py`, `sanitize.py` | 본문의 끊기 명령을 실행한 것, 노드 세션의 CloudTrail 집계, 공개용으로 가리기 |
| `scripts/k8s/` | 시험 파드와 네트워크 정책. `networkpolicy-too-wide.yaml`은 따라 하면 안 되는 예 |
| `measured/survey.jsonl` | 노드 그룹을 만든 방법별 메타데이터 설정 |
| `measured/matrix.jsonl`, `policy.jsonl` | hop limit과 네트워크 정책별 결과 |
| `measured/flips.jsonl`, `gap.jsonl`, `leaked.jsonl` | 정책이 걸리는 시간, 새 파드의 틈, 이미 받아 간 자격 증명 |
| `measured/cut-long.jsonl`, `tail.jsonl` | 세션 끊기를 12분 넘게 유지하고 본 것(본문의 숫자) |
| `measured/cut.jsonl`, `cut-60s.jsonl` | 150초, 60초씩 유지한 10회. 꼬리가 다 보이지 않아 본문에는 쓰지 않았다 |
| `measured/revoke.txt`, `restart-n3.txt` | 끊기 명령의 앞뒤, 시스템 파드를 다시 시작한 노드의 상태 |
| `measured/*-actions.jsonl` | 정책을 붙이고 뗀 시각, 조치한 시각 |
| `measured/impact.jsonl`, `long.jsonl` | 정책을 붙인 뒤 정상 노드의 피해와 회복 |
| `measured/cloudtrail-sessions.tsv` | 끊은 뒤 약 1시간 동안 n1~n4의 호출. 세션이 발급된 시각별 허용과 거부 |
| `measured/observed.txt` | 터미널 출력에서 옮겨 적은 오류 문구, 애드온 버전, GuardDuty 결과 수 |
| `measured/article-commands.txt` | 본문 명령의 출력 |
| `measured/check-hop2.txt` | hop limit이 2인 시험 클러스터에서 점검 스크립트를 `--kubectl`로 돌린 출력 |
| `measured/whoami.txt` | 시험 파드에서 부른 `GetCallerIdentity`의 출력. 파드가 노드 역할로 보인다 |
| `measured/survey-templates.txt` | 노드 그룹을 만든 방법별 AMI 종류와 버전, 시작 템플릿의 메타데이터 설정 |
| `measured/teardown.txt` | 자원을 지우고 확인한 출력 |
| `measured/summary.json` | 본문과 그림이 쓰는 집계. `held.last_ok_by_client`의 `s3 new` 40초·62초는 새 자격 증명으로 바뀌어 기록이 멈춘 관찰이며, 그때 끊겼다는 뜻이 아니다 |
