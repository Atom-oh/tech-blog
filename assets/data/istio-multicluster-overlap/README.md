# VPC CIDR이 겹치는 private EKS 클러스터의 Istio multi-cluster 연결: 실행 샘플

글: [posts/istio-multicluster-overlap.md](../../../posts/istio-multicluster-overlap.md)

**시험용입니다.** 시간당 요금이 드는 자원(EKS 2개, NAT gateway, NLB 2개, resource endpoint 4개, instance)을 만듭니다. 끝나면 바로 정리하세요.

## 조건

- CIDR이 같은 **기존 VPC 두 개**. script는 Name tag로 조회하며 VPC를 만들지 않습니다.
- VPC 1: NAT egress가 있는 private subnet 두 개(다른 AZ). VPC 2: IGW가 있고 NAT를 둘 public subnet 하나, 쓰지 않는 CIDR 두 개.
- 두 VPC 모두 `enableDnsSupport`와 `enableDnsHostnames`가 켜져 있어야 합니다(resource endpoint의 private DNS).
- resource endpoint와 resource gateway의 AZ가 겹쳐야 합니다. `C2_SUBNET_AZS`(기본값 a, b)를 VPC 1 subnet의 AZ에 맞춰 지정하세요.
- 작업 host: AWS CLI v2, Session Manager plugin, `ssh`, `python3`. VPC 1의 private API에 route가 없어도 됩니다.

## `kind` 재현 (AWS 비용 없음)

Pod CIDR과 Service CIDR이 같은 클러스터 두 개입니다. VPC 경로, NLB, resource endpoint는 재현하지 않습니다.

```bash
export ISTIO_DIR=/path/to/istio-1.32.2
./kind/kind-overlap.sh up && ./kind/kind-overlap.sh check
./kind/variants.sh meshnetworks
./kind/variants.sh same-network
./kind/kind-overlap.sh down
```

## EKS

```bash
export C1_VPC_NAME=<vpc-1> C2_VPC_NAME=<vpc-2>
export C1_SUBNET_NAMES="<private-a> <private-b>" C2_NAT_SUBNET_NAME=<public-subnet-of-vpc-2>
# 선택: C2_SUBNET_CIDRS="10.0.3.0/24 10.0.4.0/24", C2_SUBNET_AZS="ap-northeast-2a ap-northeast-2b", OPERATOR_CIDR=<host의 /32만 허용, VPC 1 API 접근용>
cd scripts
./00-preflight.sh          # 읽기 전용. DNS 속성, AZ 겹침, subnet, CIDR 겹침, 이름 충돌을 검사하고 어긋나면 exit 1
./10-iam.sh && ./20-network.sh && ./30-clusters.sh && ./40-ops-instance.sh
./45-gateway-sg.sh && ./50-api-endpoint.sh && ./55-push-ops.sh
./ssh-ops.sh run 'cd lab && ./00-tools.sh && ./10-lbc.sh && ./20-istio.sh && ./30-remote-secrets.sh && ./40-apps.sh && ./50-check.sh'
                           # 여기의 50-check.sh는 timeout이 정상 (gateway 연결 전)
./70-gateway-endpoint.sh
./ssh-ops.sh run 'cd lab && ./50-check.sh && ./60-verify.sh'
./ssh-ops.sh run 'cd lab && ./70-failure.sh && ./75-failover-connect-timeout.sh'
./ssh-ops.sh run 'cd lab && ./80-idle.sh && ./85-idle-data-plane.sh && ./90-measure.sh'
./ssh-ops.sh pull results ./results
./90-audit.sh              # 30-clusters.sh부터 각 단계 뒤에도 실행(그 전에는 클러스터가 없어 실패)
./99-teardown.sh           # 마지막에 98-verify-gone.sh 실행. 모든 줄이 비어야 state 파일을 치움
```

state에는 만든 account, region, prefix(`LAB_*`)도 기록합니다. 만드는 script와 `99-teardown.sh`, `98-verify-gone.sh`는 현재 값이 다르면 아무것도 바꾸지 않고 멈춥니다. `LAB_*`가 없는 이전 state는 세 줄을 직접 넣어야 합니다. state에 없는 값은 같은 이름의 환경 변수가 있어도 쓰지 않습니다.

만드는 script는 state 파일(`~/.istio-mc/state.env`)에 그 단계의 ID가 있으면 멈춥니다. **중간에 실패하면 같은 script를 다시 실행하지 말고 `99-teardown.sh`를 먼저 실행하세요.**

`99-teardown.sh`는 **자기 state에 기록이 있는 것만** 지웁니다.

- IAM role, instance profile, policy와 EKS 클러스터(node group, NLB, controller의 target group, SG 포함)는 `10-iam.sh`, `30-clusters.sh`가 만들기에 성공하면 남기는 `MADE_*` 표시가 있어야 지웁니다. 이름이 같은 다른 lab의 것은 지우지 않습니다. 클러스터 삭제를 확인하면 표시를 지우므로, 그 뒤에도 남은 controller의 target group과 SG는 `98-verify-gone.sh` 결과를 보고 직접 지우세요.
- NAT gateway, EIP, VPC endpoint, SG, subnet, route table은 state의 ID를 지우고, `$P-cluster-role` 표시가 있을 때만 tag와 정확한 이름으로 찾은 것도 지웁니다.
- state 파일을 잃었으면 `99-teardown.sh`는 아무것도 지우지 않습니다. `98-verify-gone.sh`의 결과를 보고 자기 것인지 확인한 뒤 직접 지우세요.
- `$P-cluster-role`은 다른 자원이 모두 없어진 뒤에 지웁니다. 남은 것이 있으면 다시 실행하세요.

**마지막으로 AWS에서 실행한 것은 commit `2c33e33`의 script입니다(2026-12-31, 수정 없음).** 생성, gateway 연결 전과 후의 10회 요청(전부 timeout, 전부 `200`), `60-verify.sh`, `90-audit.sh`, `99-teardown.sh`, 빈 state에서의 재실행(지운 것 없음)입니다. 이번의 연결 전 timeout은 sidecar의 endpoint가 NLB 주소가 아니라 상대 Pod IP인 상태에서 확인했습니다. `70-failure.sh`부터 `90-measure.sh`까지와 생성 script 재실행은 이때 실행하지 않았고, 아래 `7b8cea3` 실행에서 확인했습니다. 다른 account, region, prefix의 state나 export한 환경 변수를 거부하는 분기와 다른 `PREFIX`의 lab이 함께 있는 경우는 mock test로만 확인했습니다.

- 첫 번째 `99-teardown.sh`는 자원을 지운 뒤 마지막 확인에서 IAM `ListRoles`가 `Throttling`으로 거부되어 exit 1로 끝나고 state를 남겼습니다. 다시 실행해 성공했습니다. `Throttling`의 원인은 확인하지 않았습니다.

그 전에 **생성과 삭제 script는 첫 시험 뒤에 고쳤고, 고친 script(commit `7b8cea3`)를 2026-12-31에 AWS에서 수정 없이 생성부터 삭제까지 실행했습니다.** 빈 state에서 `99-teardown.sh`를 다시 실행하면 아무것도 지우지 않았습니다. 중간 실패 뒤의 삭제 같은 분기는 `tests/test_istio_overlap_scripts.py`의 mock `aws` CLI로만 확인했고, `variants.sh`의 `kind` 재현은 다시 실행하지 않았습니다. 그 실행에서 위 순서대로만 해서는 안 됐던 것은 다음과 같습니다.

- `40-apps.sh` 직후의 `50-check.sh`는 sidecar의 endpoint가 상대 Pod IP였습니다. istiod가 새 NLB 이름을 해석한 뒤(약 3분) `50-check.sh`를 다시 실행했습니다.
- `90-measure.sh`는 두 번 exit 1이었습니다. `fortio` warmup 요청의 `i/o timeout`이었고 script는 stderr를 버려 메시지가 없습니다. `kubectl -n sample rollout restart deploy/fortio-client`를 cluster 두 곳에서 실행한 뒤 다시 실행해 성공했습니다. script는 고치지 않았습니다.

`60-verify.sh`부터 `90-measure.sh`까지는 앞 단계가 만든 app을 씁니다. `20-istio.sh`가 만드는 root CA key는 작업 instance의 `~/certs`에만 있고 instance를 지우면 함께 없어집니다.

## `yaml/`

글의 `DestinationRule` 두 개입니다. 시험 script 안의 설정과 같은 값입니다.

## `measured/`

2026-12-30 서울 리전의 출력과 값입니다. IP, endpoint 이름, NLB 이름, hash는 예시 값으로 바꿨습니다. `latency.txt`는 `fortio` JSON에서 뽑았습니다. `idle-data-round3.log`의 첫 "warm requests"가 글의 2회차입니다(직전 요청 약 9분 뒤).

공개 script의 출력과 다른 파일이 있습니다.

- `baseline-before-gateway-endpoints.log`: `30-remote-secrets.sh`, `40-apps.sh`, `50-check.sh`의 출력과 따로 실행한 `nslookup`, istiod log를 이어 붙였습니다.
- `after-gateway-endpoints.log`: `50-check.sh` 출력에 따로 실행한 `nslookup`을 붙였습니다.
- `api-endpoint-check.log`, `eks-api-eni.log`, `istiod-after-eni.log`: 수동 명령의 출력과 기록입니다.
- `kind-same-network.log`: 앞 version 또는 수동 명령의 출력이라 `variants.sh same-network`의 `=== both clusters on network1` 줄이 없고 Pod IP 목록이 있습니다.
- `idle-data-round1.log`: `85-idle-data-plane.sh`의 앞 version입니다.
- `rerun-latency.txt`, `rerun-idle-nlb900.log`: 2026-12-31 재실행의 값입니다. 뒤의 것은 공개 script에 없는 조사용 script(cluster마다 한 방향의 `curl`, `tcpdump` container, NLB idle timeout 900초)의 출력입니다.
- `failure.log`: 둘째 시험의 제목이 앞 version의 `outlierDetection (locality-aware failover)`입니다. 정상일 때 v1 35, v2 25여서 locality 우선 동작을 보여 주지 않으므로 지금 script는 `outlierDetection only`로 출력합니다.
