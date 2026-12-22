# ConfigMap 변경 후에도 남아 있는 이전 설정값: 측정 자료

[본문](/configmap-stale-value/)의 숫자와 출력을 만든 스크립트, 매니페스트, 원본 결과입니다. 2026년 12월 22일에 로컬 kind(v1.37.0)와 서울 리전(ap-northeast-2) EKS 1.37(노드 v1.37.4)에서 같은 스크립트로 쟀습니다. 계정 ID는 `<ACCOUNT_ID>`, 노드 이름은 `<NODE_HOSTNAME>`, 사설 IP는 `<PRIVATE_IP>`, Pod UID는 `<POD_UID>`, kind 노드의 도커 볼륨 경로는 `<KIND_NODE_VOLUME>`으로 바꿨습니다. inode와 `..data` 디렉터리 이름은 그대로 두었습니다.

| 폴더 | 내용 |
|---|---|
| `scripts/pod/` | Pod 안에서 돈 프로그램. `app.py`(읽기 방식 A~E), `watch.py`(파일 감시 다섯 가지), `driver.py`(ConfigMap 변경, 지연·스냅숏·재시작 측정), `web.py`·`load.py`(부하 실험), `common.py`(공통 함수) |
| `scripts/` | `run.sh`(두 환경에서 똑같이 돌린 진입점), `kind-sync10s.sh`(kubelet 동기화 주기를 10초로, 기다리는 시간을 2~17초로 바꾼 확인 실험), `eks-up.sh`·`eks-tunnel.sh`·`teardown.sh`(사설 전용 EKS 생성, SSM 터널, 삭제와 not found 확인), `summarize.py`(통계), `phase_check.py`(표본 방식의 영향), `render_flow.py`·`render_latency.py`(그림), `sanitize.py`(민감 값 가리기) |
| `manifests/` | kind 클러스터, 권한과 ConfigMap(`base.yaml`), 읽기 방식별 컨테이너를 모은 Pod(`readers.tmpl.yaml`), 부하 대상(`web.tmpl.yaml`) |
| `kind/`, `eks/`, `kind-sync10s/` | 환경별 원본 결과와 `summary.json`. 세 폴더의 값은 서로 섞지 않았습니다 |

## 원본 결과 파일

| 파일 | 내용 |
|---|---|
| `latency.jsonl` | 한 줄이 변경 1회. `gap_s`(앞 회차 뒤 기다린 무작위 시간), `t_request`·`t_api_done`(PATCH 전후), `t_visible`(새 파일이 보인 시각), `delay_s`(`t_visible - t_api_done`), `t_sighup`(리로드 신호) |
| `app.jsonl` | 각 읽기 방식의 답이 바뀐 시각. 30회가 모두 끝날 때까지 `env`·`keepfd`·`subpath`는 줄이 더 늘지 않습니다 |
| `watch.jsonl`, `events.jsonl` | 감시 방법별로 새 값을 읽은 시각과 inotify 이벤트 원문 |
| `snapshot.jsonl` | `INFO`→`DEBUG` 한 번의 전후. `..data` 대상, inode, `/proc/<pid>/fd`, `mountinfo` |
| `annotate.jsonl` | ConfigMap 변경 직후 Pod annotation을 바꾼 10회 |
| `restart.jsonl` | 컨테이너만 종료한 6회. `when`이 `wait`면 새 파일이 보인 뒤, `now`면 변경 직후 종료 |
| `load.jsonl` | 부하 실험. 실패한 요청 하나하나(`failures`)와 초당 응답 수(`per_second`: 초, Pod, 값, 건수) |
| `kubelet-configz.json`, `nodes.json`, `version.json` | kubelet 실제 설정과 버전 |

`mono`와 `t_`로 시작하는 값은 모두 노드의 `CLOCK_MONOTONIC`(초)입니다. 한 Pod 안에서만 비교하세요. P95는 작은 값부터 세어 `ceil(0.95 × n)`번째입니다. 30회면 29번째 값입니다.

각 회차는 앞 회차의 새 파일이 보인 직후부터 5~95초의 무작위 시간(`gap_s`)을 기다린 뒤 값을 바꿉니다. 시작점이 동기화 직후라서 변경 시점이 동기화 주기 안에 완전히 고르게 퍼지지는 않습니다. `scripts/phase_check.py`는 그 영향을 계산합니다. 두 환경은 난수 시드가 같아 `gap_s`의 순서도 같습니다.

## 다시 돌려 볼 때

```bash
kind create cluster --config manifests/kind.yaml
OUT=./out bash scripts/run.sh setup nodeinfo snapshot latency annotate restart load
python3 scripts/summarize.py ./out
```

- 전체를 차례로 돌리면 약 80분 걸립니다. `N=5 REPS=1`을 앞에 붙이면 짧게 확인할 수 있습니다. 이번 측정에서는 `load`를 별도 네임스페이스(`NS=cmstale-load`)에서 `latency`와 동시에 돌렸습니다. EKS에서는 `restart`의 일부도 `latency`와 겹쳤고, `kind-sync10s.sh`는 kind의 `latency`가 `cmstale-worker`에서 도는 동안 `cmstale-worker2`에서 돌렸습니다.
- 부하 생성기는 출발지 포트를 순서대로 씁니다. 처음에는 임의 포트로 돌렸는데, 한 Pod가 초당 200개씩 연결을 새로 만들자 포트가 120초 안에 재사용됐습니다. 이때는 교체와 상관없는 시점에도 타임아웃이 났고, 노드의 conntrack에는 응답을 받지 못한 `SYN_SENT` 항목이 196개 있었습니다. 사라진 Pod로 가는 옛 항목을 다시 쓴 것으로 보입니다. 포트를 순서대로 쓰자 실패가 교체 순간에만 남았습니다. 첫 결과는 버리고 다시 쟀습니다.
- `watch.py`는 전용 볼륨(`config-watch`)을 감시합니다. 같은 볼륨의 옛 파일을 다른 컨테이너가 열고 있으면 `IN_IGNORED`가 늦어지므로, `file-rearm`의 30/30은 이 조건에서 나온 결과입니다.
- `watch.py` 컨테이너만 UID 10001로 돌립니다. kind에서 root로 돌리면 inotify 인스턴스를 만들지 못했고, UID를 바꾸니 됐습니다. `fs.inotify.max_user_instances`는 사용자별 한도이고 시험 PC의 값은 128입니다.
- EKS는 `EXPECTED_ACCOUNT=<계정> VPC_NAME=<기존 VPC> SUBNET_NAMES="<사설 서브넷> <사설 서브넷>" bash scripts/eks-up.sh`로 만들고, 다 쓴 뒤 `EXPECTED_ACCOUNT=<계정> bash scripts/teardown.sh`로 지웁니다. VPC를 찾지 못하면 새로 만들지 않고 멈춥니다. 정리 기록은 `eks/teardown.txt`에 있습니다.
